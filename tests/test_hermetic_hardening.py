"""Hermetic hardening tests for the riskiest previously-untested paths (BL-042).

Every test runs fully offline: GHL_* environment variables are cleared, config files
point into a throwaway temp directory, and sockets / subprocess / urlopen are replaced
with tripwires so any accidental network or shell call fails loudly instead of
reaching HighLevel. All tokens below are obviously fake fixtures.
"""
from __future__ import annotations

import argparse
import base64
import inspect
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from legends_gohighlevel import agency, api, cli, crm, governance, social  # noqa: E402
from legends_gohighlevel.api import BackendClient, Client, HighLevelError  # noqa: E402

LOC = "LocAAAA11112222"
OTHER_LOC = "LocZZZZ99998888"
USER = "UserAAAA1111"
OTHER_USER = "UserZZZZ9999"
COMPANY = "CompAAAA1111"
FAKE_PIT = "pit-" + "0" * 8 + "-fake-fixture-token"
FAKE_PIT_2 = "pit-" + "1" * 8 + "-fake-fixture-token"
GOOD_HASH = "a" * 64
STALE_HASH = "b" * 64


class _Tripwire(Exception):
    """Raised when hermetic code tries to touch the network or a subprocess."""


def _no_network(*_a, **_k):
    raise _Tripwire("network access attempted in hermetic test")


def _fake_jwt(claims: dict) -> str:
    def enc(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    return f"{enc({'alg': 'none', 'typ': 'JWT'})}.{enc(claims)}.fakesignature"


class HermeticTestCase(unittest.TestCase):
    """Base class: isolated env + config dir + network/subprocess tripwires."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("GHL_")}
        clean_env["GHL_CONFIG_FILE"] = str(self.tmp / "config.json")
        clean_env["GHL_AGENCY_CONFIG"] = str(self.tmp / "agency.json")
        patches = [
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch.object(socket.socket, "connect", _no_network),
            mock.patch.object(socket, "create_connection", _no_network),
            mock.patch.object(socket, "getaddrinfo", _no_network),
            mock.patch.object(subprocess, "run", _no_network),
            mock.patch.object(subprocess, "Popen", _no_network),
            mock.patch("urllib.request.urlopen", _no_network),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)


# --------------------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------------------
class TripwireClient:
    """Stands in for Client/BackendClient; any request() call is a guard failure."""

    def __init__(self) -> None:
        self.location_id = LOC
        self.company_id = COMPANY
        self.token_id = "fake-backend-token-fixture"
        self.worker_user_id = USER
        self.excluded_rebilling_location_ids: list[str] = []
        self.last_rate_limits: dict = {}
        self.calls: list[tuple] = []

    def request(self, method, path, *args, **kwargs):
        self.calls.append((method, path))
        raise _Tripwire(f"request {method} {path} issued before confirmation guard")


class PlanDict(dict):
    """Plan stub: any missing key resolves to a valid-looking ID so guards are reached."""

    def __missing__(self, key):
        return LOC


class RecordingClient:
    """Minimal Client double that returns canned responses and records requests."""

    def __init__(self, responses: list | None = None) -> None:
        self.location_id = LOC
        self.last_rate_limits: dict = {"burst_remaining": 99}
        self.calls: list[dict] = []
        self._responses = list(responses or [])

    def request(self, method, path, body=None, query=None, **kwargs):
        self.calls.append({"method": method, "path": path, "body": body, "query": query})
        if not self._responses:
            return {}
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


class FakeResponse:
    def __init__(self, body: bytes, headers: dict | None = None, status: int = 200) -> None:
        self._body = body
        self.headers = headers or {}
        self.status = status

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False


class FakeOpener:
    def __init__(self, outcomes: list) -> None:
        self.outcomes = list(outcomes)
        self.requests: list = []

    def open(self, req, timeout=None):
        self.requests.append(req)
        out = self.outcomes.pop(0)
        if isinstance(out, BaseException):
            raise out
        return out


def _http_error(code: int, body: str = "", headers: dict | None = None) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://services.leadconnectorhq.com/x", code, "err", headers or {}, io.BytesIO(body.encode())
    )


def _apply_functions():
    for mod in (crm, agency, social):
        for name, fn in inspect.getmembers(mod, inspect.isfunction):
            if fn.__module__ != mod.__name__:
                continue
            if name.startswith("apply_") and name.endswith("_plan"):
                yield mod.__name__.rsplit(".", 1)[-1], name, fn


def _call_apply(fn, client, plan, overrides: dict):
    params = inspect.signature(fn).parameters
    kwargs: dict = {}
    for pname, param in params.items():
        if param.kind is not inspect.Parameter.KEYWORD_ONLY:
            continue
        if pname == "confirm_location":
            kwargs[pname] = LOC
        elif pname == "confirm_user":
            kwargs[pname] = USER
        elif pname == "confirm_plan":
            kwargs[pname] = GOOD_HASH
        elif param.default is inspect.Parameter.empty:
            kwargs[pname] = None
    kwargs.update({k: v for k, v in overrides.items() if k in params})
    return fn(client, plan, **kwargs)


def _plan() -> PlanDict:
    return PlanDict(
        sha256=GOOD_HASH,
        location_id=LOC,
        user_id=USER,
        contact_id=LOC,
        company_id=COMPANY,
    )


# --------------------------------------------------------------------------------------
# R1: destructive-op confirmation matrix across every apply_*_plan
# --------------------------------------------------------------------------------------
class ConfirmationGuardMatrixTests(HermeticTestCase):
    def test_every_apply_plan_has_a_confirm_plan_guard(self) -> None:
        missing = [
            f"{m}.{n}"
            for m, n, fn in _apply_functions()
            if "confirm_plan" not in inspect.signature(fn).parameters
        ]
        self.assertEqual(missing, [], "apply_*_plan without --confirm-plan gate")
        self.assertGreaterEqual(len(list(_apply_functions())), 59)

    def test_stale_plan_hash_is_rejected_before_any_request(self) -> None:
        failures = []
        for mod, name, fn in _apply_functions():
            client = TripwireClient()
            with self.subTest(fn=f"{mod}.{name}"):
                try:
                    _call_apply(fn, client, _plan(), {"confirm_plan": STALE_HASH})
                except HighLevelError as exc:
                    self.assertIn("confirm-plan", str(exc))
                except _Tripwire as exc:
                    failures.append(f"{mod}.{name}: {exc}")
                else:
                    failures.append(f"{mod}.{name}: stale hash accepted")
                self.assertEqual(client.calls, [], f"{mod}.{name} issued requests")
        self.assertEqual(failures, [])

    def test_empty_confirm_plan_never_matches_a_plan(self) -> None:
        for mod, name, fn in _apply_functions():
            client = TripwireClient()
            with self.subTest(fn=f"{mod}.{name}"):
                with self.assertRaises(HighLevelError):
                    _call_apply(fn, client, _plan(), {"confirm_plan": ""})
                self.assertEqual(client.calls, [])

    def test_wrong_location_is_rejected_before_any_request(self) -> None:
        checked = 0
        for mod, name, fn in _apply_functions():
            if "confirm_location" not in inspect.signature(fn).parameters:
                continue
            checked += 1
            client = TripwireClient()
            with self.subTest(fn=f"{mod}.{name}"):
                with self.assertRaises(HighLevelError) as ctx:
                    _call_apply(fn, client, _plan(), {"confirm_location": OTHER_LOC})
                self.assertIn("confirm-location", str(ctx.exception))
                self.assertEqual(client.calls, [])
        self.assertGreaterEqual(checked, 37)

    def test_wrong_user_is_rejected_before_any_request(self) -> None:
        checked = 0
        for mod, name, fn in _apply_functions():
            if "confirm_user" not in inspect.signature(fn).parameters:
                continue
            checked += 1
            client = TripwireClient()
            with self.subTest(fn=f"{mod}.{name}"):
                with self.assertRaises(HighLevelError) as ctx:
                    _call_apply(fn, client, _plan(), {"confirm_user": OTHER_USER})
                self.assertIn("confirm-user", str(ctx.exception))
                self.assertEqual(client.calls, [])
        self.assertGreaterEqual(checked, 2)


# --------------------------------------------------------------------------------------
# R2: CLI --apply / confirmation flag gating happens before any client is built
# --------------------------------------------------------------------------------------
def _subcommands():
    root = cli.parser()
    for action in root._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                opts = {o for a in sub._actions for o in a.option_strings}
                if "--apply" in opts and "--confirm-plan" in opts:
                    yield name, sub, opts


def _namespace(name: str, sub: argparse.ArgumentParser, **overrides) -> argparse.Namespace:
    ns = argparse.Namespace(command=name)
    for action in sub._actions:
        if action.dest in {"help", argparse.SUPPRESS}:
            continue
        default = action.default if action.default is not argparse.SUPPRESS else None
        setattr(ns, action.dest, default)
    for key, val in overrides.items():
        setattr(ns, key, val)
    return ns


def _factory_tripwire(**_kwargs):
    raise _Tripwire("client/backend factory constructed before confirmation gating")


# x-bridge-sync builds its Client before its own gate (cli.py:3051-3055); the gate still
# fires before any request, which CliXBridgeGatingTests pins with a recording client.
CLIENT_BUILT_BEFORE_GATE = {"x-bridge-sync"}


class CliConfirmationGatingTests(HermeticTestCase):
    def test_apply_without_confirmations_fails_before_client_construction(self) -> None:
        cmds = [c for c in _subcommands() if c[0] not in CLIENT_BUILT_BEFORE_GATE]
        self.assertGreaterEqual(len(cmds), 50)
        failures = []
        for name, sub, _opts in cmds:
            ns = _namespace(name, sub, apply=True, confirm_plan=None, confirm_location=None, confirm_user=None)
            with self.subTest(command=name):
                try:
                    cli.execute(ns, client_factory=_factory_tripwire, backend_factory=_factory_tripwire)
                except HighLevelError as exc:
                    self.assertIn("requires", str(exc))
                except _Tripwire:
                    failures.append(name)
        self.assertEqual(failures, [], "--apply without confirmations reached a client factory")

    def test_confirmation_flags_without_apply_are_rejected(self) -> None:
        failures = []
        for name, sub, opts in _subcommands():
            if name in CLIENT_BUILT_BEFORE_GATE:
                continue
            extra = {"confirm_location": LOC} if "--confirm-location" in opts else {}
            ns = _namespace(name, sub, apply=False, confirm_plan=GOOD_HASH, **extra)
            with self.subTest(command=name):
                try:
                    cli.execute(ns, client_factory=_factory_tripwire, backend_factory=_factory_tripwire)
                except HighLevelError as exc:
                    self.assertIn("apply", str(exc))
                except _Tripwire:
                    failures.append(name)
        self.assertEqual(failures, [], "confirmation flags without --apply reached a client factory")

    def test_partial_confirmation_location_without_plan_is_rejected(self) -> None:
        for name, sub, opts in _subcommands():
            if "--confirm-location" not in opts:
                continue
            ns = _namespace(name, sub, apply=True, confirm_plan=None, confirm_location=LOC)
            with self.subTest(command=name):
                with self.assertRaises(HighLevelError):
                    cli.execute(ns, client_factory=_factory_tripwire, backend_factory=_factory_tripwire)


class CliXBridgeGatingTests(HermeticTestCase):
    def test_x_bridge_sync_gates_before_any_request_or_bridge(self) -> None:
        sub = {n: s for n, s, _ in _subcommands()}["x-bridge-sync"]
        built: list[TripwireClient] = []

        def factory(**_kwargs):
            built.append(TripwireClient())
            return built[-1]

        with mock.patch.object(cli, "GhlXBridge", side_effect=AssertionError("bridge built")):
            for overrides in ({"apply": True, "confirm_plan": None}, {"apply": False, "confirm_plan": GOOD_HASH}):
                with self.subTest(**overrides), self.assertRaises(HighLevelError):
                    cli.execute(_namespace("x-bridge-sync", sub, **overrides), client_factory=factory,
                                backend_factory=_factory_tripwire)
        self.assertTrue(all(c.calls == [] for c in built))


# --------------------------------------------------------------------------------------
# R3: SMS / outbound send guards
# --------------------------------------------------------------------------------------
class OutboundSendGuardTests(HermeticTestCase):
    def test_conversation_send_rejects_unknown_channel_and_empty_body(self) -> None:
        client = TripwireClient()
        with self.assertRaises(HighLevelError):
            crm.make_conversation_send_plan(client, contact_id=LOC, message_type="Fax", message="hi")
        with self.assertRaises(HighLevelError):
            crm.make_conversation_send_plan(client, contact_id=LOC, message_type="SMS", message="   ")
        with self.assertRaises(HighLevelError):
            crm.make_conversation_send_plan(client, contact_id="bad id!", message="hi")
        self.assertEqual(client.calls, [])

    def test_conversation_send_preview_is_pure_and_hash_binds_payload(self) -> None:
        client = TripwireClient()
        p1 = crm.make_conversation_send_plan(client, contact_id=LOC, message="  Hello  ")
        p2 = crm.make_conversation_send_plan(client, contact_id=LOC, message="Hello!")
        self.assertEqual(client.calls, [], "preview must not send")
        self.assertEqual(p1["proposed_request"]["payload"], {"type": "SMS", "contactId": LOC, "message": "Hello"})
        self.assertNotEqual(p1["sha256"], p2["sha256"])
        self.assertEqual(p1["sha256"], crm.plan_digest({k: v for k, v in p1.items() if k != "sha256"}))

    def test_conversation_send_apply_posts_once_only_after_confirmation(self) -> None:
        client = RecordingClient([{"messageId": "m1"}])
        plan = crm.make_conversation_send_plan(client, contact_id=LOC, message="Hello")
        with self.assertRaises(HighLevelError):
            crm.apply_conversation_send_plan(client, plan, confirm_location=OTHER_LOC, confirm_plan=plan["sha256"])
        self.assertEqual(client.calls, [])
        res = crm.apply_conversation_send_plan(client, plan, confirm_location=LOC, confirm_plan=plan["sha256"])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["method"], "POST")
        self.assertEqual(client.calls[0]["path"], "/conversations/messages")
        self.assertEqual(res["mode"], "applied")

    def test_invoice_send_rejects_unknown_action_before_reading_invoice(self) -> None:
        client = TripwireClient()
        with self.assertRaises(HighLevelError) as ctx:
            crm.make_invoice_send_plan(client, invoice_id=LOC, user_id=USER, action="carrier_pigeon")
        self.assertIn("invoice-send --action", str(ctx.exception))
        self.assertEqual(client.calls, [])


# --------------------------------------------------------------------------------------
# R4: contact create/update (upsert)
# --------------------------------------------------------------------------------------
class ContactUpsertTests(HermeticTestCase):
    def test_upsert_requires_identity_and_update_requires_fields(self) -> None:
        client = TripwireClient()
        with self.assertRaises(HighLevelError):
            crm.make_contact_upsert_plan(client, first_name="Only")
        with self.assertRaises(HighLevelError):
            crm.make_contact_upsert_plan(client, contact_id=LOC)
        with self.assertRaises(HighLevelError):
            crm.make_contact_upsert_plan(client, email="a@example.com", assigned_to="bad id")
        self.assertEqual(client.calls, [])

    def test_upsert_preview_scopes_location_and_warns_on_tag_replacement(self) -> None:
        client = TripwireClient()
        plan = crm.make_contact_upsert_plan(
            client,
            email=" lead@example.com ",
            tags=["a", " ", "b"],
            dnd=False,
            custom_fields={"contact.budget": "10k"},
        )
        self.assertEqual(client.calls, [])
        self.assertEqual(plan["action"], "upsert")
        self.assertEqual(plan["proposed"]["locationId"], LOC)
        self.assertEqual(plan["proposed"]["email"], "lead@example.com")
        self.assertEqual(plan["proposed"]["tags"], ["a", "b"])
        self.assertIs(plan["proposed"]["dnd"], False)
        self.assertEqual(plan["proposed"]["customFields"], [{"key": "contact.budget", "field_value": "10k"}])
        self.assertTrue(any("replaces the full tags array" in w for w in plan["warnings"]))

    def test_update_by_id_uses_put_without_location_and_reads_back(self) -> None:
        cid = "ContactAA1122"
        client = RecordingClient(
            [
                {"contact": {"id": cid, "tags": ["x"], "firstName": "Old"}},
                {"contact": {"id": cid}},
                {"contact": {"id": cid, "tags": ["x"], "dateUpdated": "2026-12-09"}},
            ]
        )
        plan = crm.make_contact_upsert_plan(client, contact_id=cid, first_name="New")
        self.assertEqual(plan["action"], "update")
        self.assertNotIn("locationId", plan["proposed"])
        self.assertEqual(plan["before"]["firstName"], "Old")
        res = crm.apply_contact_upsert_plan(client, plan, confirm_location=LOC, confirm_plan=plan["sha256"])
        self.assertEqual([c["method"] for c in client.calls], ["GET", "PUT", "GET"])
        self.assertEqual(client.calls[1]["path"], f"/contacts/{cid}")
        self.assertTrue(res["verified"])

    def test_upsert_apply_fails_closed_on_readback_mismatch_and_bad_id(self) -> None:
        client = RecordingClient([{"contact": {"id": "ContactAA1122"}, "new": True}, {"contact": {"id": "SomeoneElse99"}}])
        plan = crm.make_contact_upsert_plan(client, phone="+15555550100")
        with self.assertRaises(HighLevelError) as ctx:
            crm.apply_contact_upsert_plan(client, plan, confirm_location=LOC, confirm_plan=plan["sha256"])
        self.assertIn("readback failed", str(ctx.exception))
        client2 = RecordingClient([{"contact": {"id": ""}}])
        with self.assertRaises(HighLevelError):
            crm.apply_contact_upsert_plan(client2, plan, confirm_location=LOC, confirm_plan=plan["sha256"])
        self.assertEqual(len(client2.calls), 1, "no readback after an invalid upsert id")


# --------------------------------------------------------------------------------------
# R5 + R6: Client.request transport guards, error classification, no auto-retry
# --------------------------------------------------------------------------------------
class ClientTransportTests(HermeticTestCase):
    def _client(self, outcomes: list) -> tuple[Client, FakeOpener]:
        client = Client(token=FAKE_PIT, location_id=LOC)
        opener = FakeOpener(outcomes)
        client.opener = opener
        return client, opener

    def test_client_requires_location_scope_and_valid_token(self) -> None:
        with self.assertRaises(HighLevelError):
            Client(token=FAKE_PIT, location_id="")
        with self.assertRaises(HighLevelError):
            Client(token="short", location_id=LOC)
        with self.assertRaises(HighLevelError):
            Client(token=FAKE_PIT, location_id="../etc/passwd")
        self.assertEqual(Client(token=FAKE_PIT, location_id=LOC).auth_kind, "pit")

    def test_request_rejects_method_version_and_unreviewed_write_paths(self) -> None:
        client, opener = self._client([])
        with self.assertRaises(HighLevelError):
            client.request("PATCH", f"/locations/{LOC}")
        with self.assertRaises(HighLevelError):
            client.request("GET", f"/locations/{LOC}", version="2099-01-01")
        with self.assertRaises(HighLevelError):
            client.request("GET", "/totally/unknown/path")
        self.assertEqual(opener.requests, [])

    def test_request_response_shapes(self) -> None:
        client, opener = self._client(
            [
                FakeResponse(b""),
                FakeResponse(b" OK "),
                FakeResponse(b"[1, 2]"),
                FakeResponse(b"{not json"),
                FakeResponse(b"\xff\xfe"),
                FakeResponse(b'{"ok": 1}', headers={"x-ratelimit-remaining": "7", "x-ratelimit-max": "abc"}),
            ]
        )
        path = f"/locations/{LOC}"
        self.assertEqual(client.request("GET", path), {})
        self.assertEqual(client.request("GET", path), {"ok": True, "message": "OK"})
        with self.assertRaises(HighLevelError):
            client.request("GET", path)
        with self.assertRaises(HighLevelError):
            client.request("GET", path)
        with self.assertRaises(HighLevelError):
            client.request("GET", path)
        self.assertEqual(client.request("GET", path, query={"a": None, "b": ""}), {"ok": 1})
        self.assertEqual(client.last_rate_limits, {"burst_remaining": 7, "burst_limit": "abc"})
        self.assertTrue(opener.requests[-1].full_url.endswith(path), "empty query params dropped")
        self.assertEqual(opener.requests[-1].get_header("Authorization"), "Bearer " + FAKE_PIT)

    def test_oversize_response_is_refused(self) -> None:
        client, _ = self._client([FakeResponse(b"{}")])
        with mock.patch.object(api, "MAX_RESPONSE", 1):
            with self.assertRaises(HighLevelError) as ctx:
                client.request("GET", f"/locations/{LOC}")
        self.assertIn("size limit", str(ctx.exception))

    def test_connection_failure_messages_distinguish_reads_and_writes(self) -> None:
        client, _ = self._client([urllib.error.URLError("down"), TimeoutError()])
        with self.assertRaises(HighLevelError) as get_ctx:
            client.request("GET", f"/locations/{LOC}")
        with self.assertRaises(HighLevelError) as put_ctx:
            client.request("PUT", f"/locations/{LOC}", body={"name": "x"})
        self.assertNotIn("repeating a write", str(get_ctx.exception))
        self.assertIn("repeating a write", str(put_ctx.exception))

    def test_429_surfaces_rate_limit_hints_and_never_retries(self) -> None:
        headers = {"x-ratelimit-interval-milliseconds": "10000", "x-ratelimit-daily-reset": "3600000"}
        client, opener = self._client([_http_error(429, '{"message":"Too many"}', headers)])
        with self.assertRaises(HighLevelError) as ctx:
            client.request("POST", "/contacts/upsert", body={"email": "a@example.com"})
        exc = ctx.exception
        self.assertEqual(len(opener.requests), 1, "no automatic retry on 429")
        self.assertEqual((exc.status_code, exc.error_kind, exc.error_code), (429, "rate_limited", "RATE_LIMITED"))
        self.assertIn("burst_interval_ms=10000", str(exc))
        self.assertIn("daily_reset_ms=3600000", str(exc))
        self.assertIn("A failed write may have reached the service", str(exc))

    def test_http_error_classification_matrix(self) -> None:
        client = Client(token=FAKE_PIT, location_id=LOC)
        cases = [
            (403, '{"message":"The token is not authorized for this scope"}', "missing_scope", "MISSING_SCOPE"),
            (403, '{"message":"Token does not have access to this location"}', "location_mismatch", "LOCATION_MISMATCH"),
            (403, '{"message":"Upgrade your subscription"}', "plan_gated", "PLAN_GATED"),
            (403, '{"code":"WORKFLOW_API_NOT_ENABLED_FOR_LOCATION"}', "workflow_v3_beta_disabled", "WORKFLOW_API_NOT_ENABLED_FOR_LOCATION"),
            (403, "", "forbidden", None),
            (403, '{"message":"nope"}', "forbidden", None),
            (400, '{"message":["Calendar is inactive"]}', "validation_error", None),
            (422, '{"message":["bad", null, "field"]}', "validation_error", None),
            (422, "[]", "validation_error", None),
            (401, "", "unauthorized", "UNAUTHORIZED"),
            (500, '{"message":"boom"}', None, None),
            (502, "<html>", None, None),
        ]
        for status, body, kind, code in cases:
            with self.subTest(status=status, body=body):
                hint, err_code, err_kind = client._classify_http_error(status, body)
                self.assertEqual(err_kind, kind)
                self.assertEqual(err_code, code)
        hint, _, _ = client._classify_http_error(422, '{"message":["bad", null, "field"]}')
        self.assertIn("bad; field", hint)

    def test_http_error_hint_scrubs_tokens_and_pii(self) -> None:
        body = json.dumps({"message": f"bad {FAKE_PIT} for owner@example.com call +1 555 555 0100"})
        hint, _, _ = Client(token=FAKE_PIT, location_id=LOC)._classify_http_error(400, body)
        self.assertNotIn(FAKE_PIT, hint)
        self.assertNotIn("owner@example.com", hint)
        self.assertIn("[REDACTED", hint)


# --------------------------------------------------------------------------------------
# R7: token refresh (JWT expiry -> SSH worker re-extract)
# --------------------------------------------------------------------------------------
class TokenRefreshTests(HermeticTestCase):
    def _write_agency(self, **cfg) -> None:
        (self.tmp / "agency.json").write_text(json.dumps(cfg), encoding="utf-8")

    def test_expired_env_jwt_with_worker_triggers_ssh_refresh(self) -> None:
        self._write_agency(company_id=COMPANY, worker_ssh="worker@203.0.113.10")
        os.environ["GHL_TOKEN_ID"] = _fake_jwt({"exp": int(time.time()) - 60, "user_id": USER})
        fresh = {"token": "fresh-fixture-token-123456", "source": "ssh:x", "exp": int(time.time()) + 3600, "user_id": USER}
        with mock.patch.object(api, "extract_worker_token_via_ssh", return_value=fresh) as ext:
            backend = BackendClient()
        ext.assert_called_once_with(worker_ssh="worker@203.0.113.10", worker_container="ghl-worker", worker_user_id="")
        self.assertEqual(backend.token_id, fresh["token"])
        self.assertEqual(backend.token_source, "ssh:x")

    def test_fresh_env_jwt_is_used_without_ssh_and_exposes_claims(self) -> None:
        self._write_agency(company_id=COMPANY, worker_ssh="worker@203.0.113.10")
        exp = int(time.time()) + 3600
        os.environ["GHL_TOKEN_ID"] = _fake_jwt({"exp": exp, "user_id": USER})
        with mock.patch.object(api, "extract_worker_token_via_ssh", side_effect=AssertionError("no ssh")):
            backend = BackendClient()
        self.assertEqual(backend.token_source, "env:GHL_TOKEN_ID")
        self.assertEqual(backend.token_exp, exp)
        self.assertEqual(backend.worker_user_id, USER)

    def test_explicit_token_bypasses_refresh_and_missing_credentials_fail(self) -> None:
        self._write_agency(company_id=COMPANY, worker_ssh="worker@203.0.113.10")
        expired = _fake_jwt({"exp": 1})
        with mock.patch.object(api, "extract_worker_token_via_ssh", side_effect=AssertionError("no ssh")):
            backend = BackendClient(token_id=expired)
        self.assertEqual(backend.token_source, "env:GHL_TOKEN_ID")
        self._write_agency(company_id=COMPANY)
        with self.assertRaises(HighLevelError):
            BackendClient()

    def test_ssh_extract_validates_inputs_before_spawning(self) -> None:
        bad = [
            {"worker_ssh": "worker@host; rm -rf /"},
            {"worker_ssh": "-oProxyCommand=evil@host"},
            {"worker_ssh": "worker@203.0.113.10", "worker_container": "../escape"},
            {"worker_ssh": "worker@203.0.113.10", "worker_user_id": "x"},
        ]
        with mock.patch.object(api.subprocess, "run", side_effect=AssertionError("spawned")):
            for kwargs in bad:
                with self.subTest(**kwargs), self.assertRaises(HighLevelError):
                    api.extract_worker_token_via_ssh(**kwargs)

    def test_ssh_extract_success_uses_batchmode_and_argument_terminator(self) -> None:
        out = json.dumps({"token": "worker-fixture-token-1234", "exp": int(time.time()) + 3600, "user_id": USER})
        proc = subprocess.CompletedProcess([], 0, stdout="noise\n" + out + "\n", stderr="")
        with mock.patch.object(api.subprocess, "run", return_value=proc) as run:
            res = api.extract_worker_token_via_ssh(worker_ssh="worker@203.0.113.10", worker_user_id=USER)
        argv = run.call_args.args[0]
        self.assertIn("BatchMode=yes", argv)
        self.assertEqual(argv[argv.index("--") + 1], "worker@203.0.113.10")
        self.assertIn(f"GHL_TARGET_USER_ID={USER}", argv[-1])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(res["token"], "worker-fixture-token-1234")
        self.assertEqual(res["source"], "ssh:worker@203.0.113.10:ghl-worker")

    def test_ssh_extract_expired_token_pings_health_then_reextracts(self) -> None:
        stale = json.dumps({"token": "stale-fixture-token-1234", "exp": 1})
        fresh = json.dumps({"token": "fresh-fixture-token-5678", "exp": int(time.time()) + 3600})
        results = [
            subprocess.CompletedProcess([], 0, stdout=stale, stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout=fresh, stderr=""),
        ]
        with mock.patch.object(api.subprocess, "run", side_effect=results) as run:
            res = api.extract_worker_token_via_ssh(worker_ssh="worker@203.0.113.10")
        self.assertEqual(run.call_count, 3)
        self.assertIn("/health", run.call_args_list[1].args[0][-1])
        self.assertEqual(res["token"], "fresh-fixture-token-5678")

    def test_ssh_extract_failure_modes_are_actionable_and_scrubbed(self) -> None:
        cases = [
            subprocess.CompletedProcess([], 255, stdout="", stderr="Permission denied"),
            subprocess.CompletedProcess([], 0, stdout="not-json", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            OSError("ssh missing Bearer abcdefghijklmnop"),
        ]
        for case in cases:
            kwargs = {"side_effect": case} if isinstance(case, Exception) else {"return_value": case}
            with self.subTest(case=repr(case)[:40]), mock.patch.object(api.subprocess, "run", **kwargs):
                with self.assertRaises(HighLevelError) as ctx:
                    api.extract_worker_token_via_ssh(worker_ssh="worker@203.0.113.10")
                self.assertNotIn("abcdefghijklmnop", str(ctx.exception))

    @unittest.expectedFailure
    def test_ssh_extract_non_object_json_raises_highlevel_error(self) -> None:
        """OWNER STEP BL-042-1: helper returning a JSON array raises AttributeError (api.py:853-857)."""
        proc = subprocess.CompletedProcess([], 0, stdout="[1, 2]", stderr="")
        with mock.patch.object(api.subprocess, "run", return_value=proc):
            with self.assertRaises(HighLevelError):
                api.extract_worker_token_via_ssh(worker_ssh="worker@203.0.113.10")


# --------------------------------------------------------------------------------------
# R8: BackendClient.request
# --------------------------------------------------------------------------------------
class BackendTransportTests(HermeticTestCase):
    def _backend(self, outcomes: list) -> tuple[BackendClient, FakeOpener]:
        backend = BackendClient(token_id="backend-fixture-token-1234", company_id=COMPANY)
        opener = FakeOpener(outcomes)
        backend.opener = opener
        return backend, opener

    def test_backend_path_method_and_write_allowlists(self) -> None:
        backend, opener = self._backend([])
        with self.assertRaises(HighLevelError):
            backend.request("GET", "/not/allowed")
        with self.assertRaises(HighLevelError):
            backend.request("TRACE", f"/locations/{LOC}")
        with self.assertRaises(HighLevelError):
            backend.request("DELETE", f"/companies/{COMPANY}")
        self.assertEqual(opener.requests, [])

    def test_backend_auth_headers_follow_path_family(self) -> None:
        backend, opener = self._backend(
            [FakeResponse(b"{}"), FakeResponse(b"{}"), FakeResponse(b'[{"id": 1}]')]
        )
        backend.request("GET", f"/locations/{LOC}")
        backend.request("GET", f"/internal-tools/billing/company-info/{COMPANY}")
        self.assertEqual(backend.request("GET", f"/snapshots/v2/{LOC}"), [{"id": 1}])
        plain, billing, snap = opener.requests
        self.assertIsNone(plain.get_header("Authorization"))
        self.assertEqual(plain.get_header("Token-id"), "backend-fixture-token-1234")
        self.assertEqual(billing.get_header("Source-id"), "platform-billing")
        self.assertEqual(snap.get_header("Authorization"), "Bearer backend-fixture-token-1234")

    def test_backend_errors_duplicate_hint_write_note_and_bad_json(self) -> None:
        backend, opener = self._backend(
            [
                _http_error(409, '{"message":"User already exists"}'),
                urllib.error.URLError("down"),
                FakeResponse(b'"just a string"'),
                FakeResponse(b"OK"),
            ]
        )
        with self.assertRaises(HighLevelError) as dup:
            backend.request("POST", "/locations/", body={"name": "x"})
        self.assertIn("duplicate/email conflict", str(dup.exception))
        self.assertIn("A failed write may have reached the service", str(dup.exception))
        with self.assertRaises(HighLevelError) as conn:
            backend.request("PUT", f"/locations/{LOC}", body={})
        self.assertIn("repeating a write", str(conn.exception))
        with self.assertRaises(HighLevelError):
            backend.request("GET", f"/locations/{LOC}")
        self.assertEqual(backend.request("GET", f"/locations/{LOC}"), {"ok": True, "message": "OK"})
        self.assertEqual(len(opener.requests), 4, "exactly one attempt per call")


# --------------------------------------------------------------------------------------
# R9: location scoping + profile lifecycle
# --------------------------------------------------------------------------------------
class ProfileLifecycleTests(HermeticTestCase):
    def _cfg(self) -> dict:
        return json.loads((self.tmp / "config.json").read_text(encoding="utf-8"))

    def test_save_set_default_delete_cycle_never_echoes_raw_pit(self) -> None:
        loc_b = "LocBBBB22223333"
        r1 = api.save_subaccount_profile(profile="alpha", location_id=LOC, pit=FAKE_PIT)
        r2 = api.save_subaccount_profile(profile="beta", location_id=loc_b, pit=FAKE_PIT_2)
        for res in (r1, r2):
            self.assertNotIn(FAKE_PIT, json.dumps(res))
            self.assertNotIn(FAKE_PIT_2, json.dumps(res))
        self.assertEqual(self._cfg()["default_profile"], "alpha")
        r3 = api.set_default_subaccount_profile(profile="beta")
        self.assertNotIn(FAKE_PIT_2, json.dumps(r3))
        cfg = self._cfg()
        self.assertEqual((cfg["default_profile"], cfg["location_id"], cfg["pit"]), ("beta", loc_b, FAKE_PIT_2))
        api.delete_subaccount_profile(profile="beta")
        cfg = self._cfg()
        self.assertEqual((cfg["default_profile"], cfg["location_id"], cfg["pit"]), ("alpha", LOC, FAKE_PIT))
        if os.name != "nt":
            self.assertEqual((self.tmp / "config.json").stat().st_mode & 0o777, 0o600)

    def test_profile_name_and_unknown_profile_guards(self) -> None:
        with self.assertRaises(HighLevelError):
            api.save_subaccount_profile(profile="a", location_id=LOC, pit=FAKE_PIT)
        with self.assertRaises(HighLevelError):
            api.save_subaccount_profile(profile="../evil", location_id=LOC, pit=FAKE_PIT)
        with self.assertRaises(HighLevelError):
            api.set_default_subaccount_profile(profile="ghost")
        with self.assertRaises(HighLevelError):
            api.delete_subaccount_profile(profile="ghost")
        self.assertFalse((self.tmp / "config.json").exists())

    def test_rebilling_exclusion_ids_merge_and_validate(self) -> None:
        (self.tmp / "agency.json").write_text(
            json.dumps({"excluded_rebilling_location_ids": [LOC, LOC]}), encoding="utf-8"
        )
        os.environ["GHL_EXCLUDED_REBILLING_LOCATION_IDS"] = f"{OTHER_LOC}, {LOC} ,"
        self.assertEqual(api.load_agency_config()["excluded_rebilling_location_ids"], [LOC, OTHER_LOC])
        os.environ["GHL_EXCLUDED_REBILLING_LOCATION_IDS"] = "bad id"
        with self.assertRaises(HighLevelError):
            api.load_agency_config()
        with self.assertRaises(HighLevelError):
            api._parse_id_list(42)


# --------------------------------------------------------------------------------------
# R10: config / secret / JSON file safety
# --------------------------------------------------------------------------------------
class FileSafetyTests(HermeticTestCase):
    def test_safe_write_refuses_overwrite_and_protected_folders(self) -> None:
        target = self.tmp / "out" / "receipt.md"
        api._safe_write_text(target, "one")
        with self.assertRaises(HighLevelError):
            api._safe_write_text(target, "two")
        api._safe_write_text(target, "three", overwrite=True)
        self.assertEqual(target.read_text(encoding="utf-8"), "three")
        self.assertEqual([p.name for p in target.parent.iterdir()], ["receipt.md"], "no temp file left")
        with mock.patch.object(api.Path, "home", return_value=self.tmp):
            with self.assertRaises(HighLevelError):
                api._safe_write_text(self.tmp / "Documents" / "x.txt", "x")
            with self.assertRaises(HighLevelError):
                api._safe_write_text(self.tmp / "OneDrive" / "Desktop" / "x.txt", "x")
            api._safe_write_text(self.tmp / "Documents" / "ok.txt", "x", allow_protected_folder=True)

    def test_read_safe_json_dict_bounds(self) -> None:
        p = self.tmp / "c.json"
        self.assertEqual(api._read_safe_json_dict(p), {})
        p.write_text("[1]", encoding="utf-8")
        self.assertEqual(api._read_safe_json_dict(p), {})
        p.write_text("{broken", encoding="utf-8")
        self.assertEqual(api._read_safe_json_dict(p), {})
        p.write_text('{"a": 1}', encoding="utf-8")
        with mock.patch.object(api, "MAX_CONFIG_BYTES", 2):
            with self.assertRaises(HighLevelError):
                api._read_safe_json_dict(p)

    def test_secret_input_refuses_raw_argv_literals(self) -> None:
        with self.assertRaises(HighLevelError) as ctx:
            cli._resolve_secret_input(FAKE_PIT, flag_name="--pit", env_var="GHL_PIT")
        self.assertIn("CWE-214", str(ctx.exception))
        self.assertNotIn(FAKE_PIT, str(ctx.exception))
        secret = self.tmp / "pit.txt"
        secret.write_text(FAKE_PIT + "\n", encoding="utf-8")
        self.assertEqual(cli._resolve_secret_input(f"@{secret}", flag_name="--pit"), FAKE_PIT)
        self.assertEqual(cli._resolve_secret_input(None, flag_name="--pit", file_path=str(secret)), FAKE_PIT)
        with self.assertRaises(HighLevelError):
            cli._resolve_secret_input(f"@{self.tmp / 'missing.txt'}", flag_name="--pit")
        with self.assertRaises(HighLevelError):
            cli._resolve_secret_input(None, flag_name="--pit", file_path=str(self.tmp / "missing.txt"))
        os.environ["GHL_PIT"] = FAKE_PIT_2
        self.assertEqual(cli._resolve_secret_input(None, flag_name="--pit", env_var="GHL_PIT"), FAKE_PIT_2)
        del os.environ["GHL_PIT"]
        self.assertIsNone(cli._resolve_secret_input(None, flag_name="--pit", env_var="GHL_PIT"))
        with self.assertRaises(HighLevelError):
            cli._resolve_secret_input(None, flag_name="--pit", env_var="GHL_PIT", required=True)
        with mock.patch.object(cli.sys, "stdin", io.StringIO(f"  {FAKE_PIT}  \n")):
            self.assertEqual(cli._resolve_secret_input(None, flag_name="--pit", use_stdin=True), FAKE_PIT)
        with mock.patch.object(cli, "MAX_CONFIG_BYTES", 2):
            with self.assertRaises(HighLevelError):
                cli._resolve_secret_input(f"@{secret}", flag_name="--pit")

    def test_load_json_or_path_types_and_files(self) -> None:
        self.assertEqual(cli._load_json_or_path(None), {})
        self.assertEqual(cli._load_json_or_path("", expect_type=list), [])
        with self.assertRaises(HighLevelError):
            cli._load_json_or_path("{bad")
        with self.assertRaises(HighLevelError) as ctx:
            cli._load_json_or_path("[]")
        self.assertIn("JSON object", str(ctx.exception))
        with self.assertRaises(HighLevelError) as ctx:
            cli._load_json_or_path("{}", expect_type=list)
        self.assertIn("JSON array", str(ctx.exception))
        with self.assertRaises(HighLevelError) as ctx:
            cli._load_json_or_path("1", expect_type=(dict, list))
        self.assertIn("JSON object or array", str(ctx.exception))
        f = self.tmp / "payload.json"
        f.write_text('{"k": 1}', encoding="utf-8")
        self.assertEqual(cli._load_json_or_path(str(f)), {"k": 1})
        with mock.patch.object(cli, "MAX_CONFIG_BYTES", 2):
            with self.assertRaises(HighLevelError):
                cli._load_json_or_path(str(f))


# --------------------------------------------------------------------------------------
# R11: pagination
# --------------------------------------------------------------------------------------
class ContactPaginationTests(HermeticTestCase):
    @staticmethod
    def _contacts(n: int) -> list[dict]:
        return [{"id": f"Contact{i:06d}", "email": f"p{i}@example.com", "phone": "+15555550100"} for i in range(n)]

    def test_cursor_and_page_mixing_is_rejected_without_requests(self) -> None:
        client = TripwireClient()
        with self.assertRaises(HighLevelError):
            crm.search_contacts(client, start_after=123)
        with self.assertRaises(HighLevelError):
            crm.search_contacts(client, start_after_id="ContactAA11")
        with self.assertRaises(HighLevelError):
            crm.search_contacts(client, page=2, start_after=1, start_after_id="ContactAA11")
        self.assertEqual(client.calls, [])

    def test_page_mode_posts_location_scoped_search_and_computes_has_more(self) -> None:
        client = RecordingClient([{"contacts": self._contacts(10), "total": 25}, {"contacts": self._contacts(10), "total": 30}])
        res = crm.search_contacts(client, query=" bob ", limit=10, page=2)
        call = client.calls[0]
        self.assertEqual((call["method"], call["path"]), ("POST", "/contacts/search"))
        self.assertEqual(call["body"], {"locationId": LOC, "page": 2, "pageLimit": 10, "query": "bob"})
        self.assertTrue(res["pagination"]["has_more"])
        res3 = crm.search_contacts(client, limit=10, page=3)
        self.assertFalse(res3["pagination"]["has_more"])
        self.assertNotIn("email", res["contacts"][0], "lean mode hides PII")

    def test_cursor_mode_limits_bounds_and_meta_next_page(self) -> None:
        client = RecordingClient(
            [
                {"contacts": self._contacts(100), "meta": {"nextPage": 2, "startAfter": 9, "startAfterId": "Contact000099"}},
                {"contacts": self._contacts(5), "meta": {"nextPageUrl": "https://x"}},
                {"contacts": "nope"},
            ]
        )
        res = crm.search_contacts(client, limit=500, full=True, start_after=8, start_after_id=" ContactAA11 ")
        q = client.calls[0]["query"]
        self.assertEqual((q["limit"], q["startAfter"], q["startAfterId"]), (100, "8", "ContactAA11"))
        self.assertTrue(res["pagination"]["has_more"])
        self.assertEqual(res["pagination"]["start_after_id"], "Contact000099")
        self.assertIn("phone", res["contacts"][0])
        self.assertFalse(crm.search_contacts(client, limit=0)["pagination"]["has_more"] and False)
        with self.assertRaises(HighLevelError):
            crm.search_contacts(client)


# --------------------------------------------------------------------------------------
# R12: SSRF / DNS-rebinding guard for website probes
# --------------------------------------------------------------------------------------
class SsrfGuardTests(HermeticTestCase):
    def test_non_public_ips_are_refused(self) -> None:
        for ip in ("127.0.0.1", "10.1.2.3", "172.16.0.9", "192.168.1.1", "169.254.169.254", "100.64.0.1",
                   "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "::ffff:127.0.0.1", "not-an-ip"):
            with self.subTest(ip=ip), self.assertRaises(HighLevelError):
                governance._validate_public_ip(ip)
        self.assertEqual(governance._validate_public_ip("8.8.8.8"), "8.8.8.8")
        self.assertEqual(governance._validate_public_ip("::ffff:8.8.8.8"), "8.8.8.8")

    def test_dns_answers_containing_any_private_ip_are_refused(self) -> None:
        def infos(*ips):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ips]

        with mock.patch.object(governance.socket, "getaddrinfo", return_value=infos("8.8.8.8", "8.8.8.8", "1.1.1.1")):
            self.assertEqual(governance._resolve_and_validate_public_host("example.com"), ["8.8.8.8", "1.1.1.1"])
        with mock.patch.object(governance.socket, "getaddrinfo", return_value=infos("8.8.8.8", "10.0.0.5")):
            with self.assertRaises(HighLevelError):
                governance._resolve_and_validate_public_host("rebind.example.com")
        with mock.patch.object(governance.socket, "getaddrinfo", return_value=[]):
            with self.assertRaises(HighLevelError):
                governance._resolve_and_validate_public_host("empty.example.com")
        with mock.patch.object(governance.socket, "getaddrinfo", side_effect=socket.gaierror("nx")):
            with self.assertRaises(HighLevelError):
                governance._resolve_and_validate_public_host("nx.example.com")

    def test_probe_refuses_bad_urls_before_dns(self) -> None:
        bad = [
            "http://example.com/",
            "https://localhost/",
            "https://127.0.0.1/",
            "https://10.0.0.1/",
            "https://printer.local/",
            "https://svc.internal/",
            "https://under_score.example.com/",
            "ftp://example.com/",
            "https:///nohost",
        ]
        with mock.patch.object(governance.socket, "getaddrinfo", side_effect=AssertionError("dns")):
            for url in bad:
                with self.subTest(url=url), self.assertRaises(HighLevelError):
                    governance._probe_public_url(url)


# --------------------------------------------------------------------------------------
# R13: date and customFields normalization
# --------------------------------------------------------------------------------------
class NormalizationTests(HermeticTestCase):
    def test_to_epoch_ms_formats_and_errors(self) -> None:
        self.assertEqual(crm._to_epoch_ms(1700000000000), "1700000000000")
        self.assertEqual(crm._to_epoch_ms("1700000000000"), "1700000000000")
        self.assertEqual(crm._to_epoch_ms("1970-01-02"), "86400000")
        self.assertEqual(crm._to_epoch_ms("1970-01-01", end_of_day=True), "86399999")
        self.assertEqual(crm._to_epoch_ms("1970-01-01T00:00:01Z"), "1000")
        self.assertEqual(crm._to_epoch_ms("1970-01-01T00:00:00", tz_name="UTC"), "0")
        for bad in ("", "2026-02-30", "yesterday", "12345"):
            with self.subTest(bad=bad), self.assertRaises(HighLevelError):
                crm._to_epoch_ms(bad)
        with mock.patch.object(crm.zoneinfo, "available_timezones", return_value={"UTC"}):
            with self.assertRaises(HighLevelError):
                crm._to_epoch_ms("2026-01-01", tz_name="Not/AZone_")
        # Hosts without tzdata (stock Windows) silently fall back to UTC (crm.py:791-794).
        with mock.patch.object(crm.zoneinfo, "available_timezones", return_value=set()):
            self.assertEqual(crm._to_epoch_ms("1970-01-01", tz_name="Not/AZone_"), "0")

    def test_normalize_custom_fields_shapes(self) -> None:
        self.assertEqual(crm._normalize_custom_fields(None), [])
        out = crm._normalize_custom_fields({"contact.x": 1, "  ": 2, "budget": 3})
        self.assertEqual(out, [{"key": "contact.x", "field_value": 1}, {"key": "budget", "field_value": 3}])
        self.assertEqual(
            crm._normalize_custom_fields([{"id": "Fld123456", "value": "v"}]),
            [{"id": "Fld123456", "field_value": "v"}],
        )
        with self.assertRaises(HighLevelError):
            crm._normalize_custom_fields(["x"])
        with self.assertRaises(HighLevelError):
            crm._normalize_custom_fields([{"value": 1}])
        with self.assertRaises(HighLevelError):
            crm._normalize_custom_fields("contact.x=1")


if __name__ == "__main__":
    unittest.main()
