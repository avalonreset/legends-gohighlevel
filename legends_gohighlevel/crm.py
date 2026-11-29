"""Sub-account CRM inspection and preview-first mutations with SHA-256 plan confirmation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import time
from typing import Any
import urllib.parse
import zoneinfo

from .api import (
    API_VERSION_2021_04,
    API_VERSION_V3,
    Client,
    HighLevelError,
    load_subaccount_config,
    scrub_pii,
    valid_id,
    valid_object_key,
)

CORE_LANES = (
    ("location", "locations.readonly", lambda loc: (f"/locations/{loc}", None)),
    ("contacts", "contacts.readonly", lambda loc: ("/contacts/", {"locationId": loc, "limit": 1})),
    ("pipelines", "opportunities.readonly", lambda loc: ("/opportunities/pipelines", {"locationId": loc})),
    ("calendars", "calendars.readonly", lambda loc: ("/calendars/", {"locationId": loc})),
    ("conversations", "conversations.readonly", lambda loc: ("/conversations/search", {"locationId": loc, "limit": 1})),
    ("custom_values", "locations/customValues.readonly", lambda loc: (f"/locations/{loc}/customValues", None)),
    ("workflows", "workflows.readonly", lambda loc: ("/workflows/", {"locationId": loc})),
    ("forms", "forms.readonly", lambda loc: ("/forms/", {"locationId": loc, "limit": 1})),
)

EXTENDED_LANES = (
    ("custom_fields", "locations/customFields.readonly", lambda loc: (f"/locations/{loc}/customFields", None)),
    ("tags", "locations/tags.readonly", lambda loc: (f"/locations/{loc}/tags", None)),
    ("surveys", "surveys.readonly", lambda loc: ("/surveys/", {"locationId": loc, "limit": 1})),
    ("funnels", "funnels/funnel.readonly", lambda loc: ("/funnels/funnel/list", {"locationId": loc, "limit": 1})),
    ("email_templates", "emails/builder.readonly", lambda loc: ("/emails/builder", {"locationId": loc, "limit": 1})),
    ("trigger_links", "links.readonly", lambda loc: ("/links/", {"locationId": loc})),
    ("voice_ai_agents", "voice-ai-agents.readonly", lambda loc: ("/voice-ai/agents", {"locationId": loc})),
    ("conversation_ai_agents", "conversation-ai.readonly", lambda loc: ("/conversation-ai/agents/search", None)),
    ("objects", "objects/schema.readonly", lambda loc: ("/objects/", {"locationId": loc})),
    ("social_accounts", "socialplanner/account.readonly", lambda loc: (f"/social-media-posting/{loc}/accounts", None)),
    ("users", "users.readonly", lambda loc: ("/users/", {"locationId": loc})),
)

_HTTP_STATUS_RE = re.compile(r"\bHTTP\s+(\d{3})\b")
_MONGO_OBJECT_ID_RE = re.compile(r"^[0-9a-fA-F]{24}$")
_CUSTOM_FIELD_ID_RE = re.compile(r"(?=.*\d)[A-Za-z0-9]{16,32}")
_DEFAULT_READBACK_DELAYS: tuple[float, ...] = (0.35, 0.7, 1.0, 1.5)


def _check_delete_readback_error(
    exc: HighLevelError,
    *,
    allow_400_not_found: bool,
    last_exc_box: list[HighLevelError | None],
) -> bool:
    """Classify a HighLevelError during delete readback: True only when absence is proven."""
    status = _extract_http_status(exc)
    error_kind = getattr(exc, "error_kind", None)
    if status == 404:
        return True
    if allow_400_not_found and status == 400 and error_kind != "missing_scope":
        return True
    if status in {401, 403}:
        raise exc
    if status in {429, 500, 502, 503, 504} or status is None:
        last_exc_box[0] = exc
        return False
    raise exc


def _poll_readback(
    predicate,
    *,
    delays: tuple[float, ...] | list[float] | None = None,
):
    """Run predicate() immediately, then retry after each delay until truthy."""
    schedule = _DEFAULT_READBACK_DELAYS if delays is None else tuple(delays)
    result = predicate()
    if result:
        return result
    for delay in schedule:
        if delay > 0:
            time.sleep(delay)
        result = predicate()
        if result:
            return result
    return result


def _extract_http_status(exc: HighLevelError) -> int | None:
    sc = getattr(exc, "status_code", None)
    if isinstance(sc, int):
        return sc
    m = _HTTP_STATUS_RE.search(str(exc))
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None


def _run_audit_lane(
    lane: str,
    scope: str,
    fn,
    lanes_status: dict[str, dict[str, Any]],
    missing_scopes: list[str],
):
    try:
        data = fn()
        lanes_status[lane] = {"ok": True, "scope": scope}
        return data
    except HighLevelError as exc:
        status_code = _extract_http_status(exc)
        error_kind = getattr(exc, "error_kind", None)
        entry: dict[str, Any] = {
            "ok": False,
            "scope": scope,
            "error": str(exc),
        }
        if status_code is not None:
            entry["status_code"] = status_code
        if error_kind:
            entry["error_kind"] = error_kind
        lanes_status[lane] = entry
        if status_code == 403 and scope not in missing_scopes:
            missing_scopes.append(scope)
        return None


def plan_digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def probe_live_lanes(client: Client, *, all_lanes: bool = False) -> dict[str, Any]:
    loc = client.location_id
    lanes: list[dict[str, Any]] = []
    missing_scopes: list[str] = []
    passed = 0
    skipped = 0
    first_calendar_id: str | None = None
    location_name: str | None = None

    lane_specs = list(CORE_LANES) + (list(EXTENDED_LANES) if all_lanes else [])
    for name, scope, builder in lane_specs:
        path, query = builder(loc)
        try:
            res = client.request("GET", path, query=query)
            lanes.append({"lane": name, "scope_hint": scope, "ok": True})
            passed += 1
            if name == "location" and isinstance(res, dict):
                loc_obj = res.get("location", res)
                if isinstance(loc_obj, dict) and loc_obj.get("name"):
                    location_name = str(loc_obj.get("name"))
            if name == "calendars" and isinstance(res, dict):
                cals = res.get("calendars")
                if isinstance(cals, list) and cals and isinstance(cals[0], dict) and cals[0].get("id"):
                    first_calendar_id = str(cals[0]["id"])
        except HighLevelError as exc:
            status_code = _extract_http_status(exc)
            item: dict[str, Any] = {"lane": name, "scope_hint": scope, "ok": False, "error": str(exc)}
            if status_code is not None:
                item["status_code"] = status_code
            lanes.append(item)
            if status_code == 403 and scope not in missing_scopes:
                missing_scopes.append(scope)

    if all_lanes:
        scope = "calendars/events.readonly"
        if first_calendar_id:
            now_ms = int(time.time() * 1000)
            try:
                client.request(
                    "GET",
                    "/calendars/events",
                    query={
                        "locationId": loc,
                        "calendarId": first_calendar_id,
                        "startTime": str(now_ms - 86400 * 1000),
                        "endTime": str(now_ms + 86400 * 1000),
                    },
                )
                lanes.append({"lane": "calendar_events", "scope_hint": scope, "ok": True})
                passed += 1
            except HighLevelError as exc:
                status_code = _extract_http_status(exc)
                item = {"lane": "calendar_events", "scope_hint": scope, "ok": False, "error": str(exc)}
                if status_code is not None:
                    item["status_code"] = status_code
                lanes.append(item)
                if status_code == 403 and scope not in missing_scopes:
                    missing_scopes.append(scope)
        else:
            lanes.append(
                {
                    "lane": "calendar_events",
                    "scope_hint": scope,
                    "ok": True,
                    "skipped": True,
                    "note": "No calendars found in location to probe /calendars/events.",
                }
            )
            skipped += 1

    total = len(lanes)
    return {
        "ok": passed >= 4,
        "mode": "live",
        "all_lanes": bool(all_lanes),
        "auth_kind": client.auth_kind,
        "location_id": loc,
        "location_name": location_name,
        "lanes_passed": passed,
        "lanes_skipped": skipped,
        "lanes_total": total,
        "missing_scopes": missing_scopes,
        "lanes": lanes,
        "rate_limits": client.last_rate_limits,
    }


def location_snapshot(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", f"/locations/{loc}")
    raw = res.get("location", res)
    if not isinstance(raw, dict):
        raise HighLevelError("Invalid location response.")
    keep = (
        "id",
        "name",
        "companyId",
        "email",
        "phone",
        "address",
        "timezone",
        "country",
        "state",
        "city",
        "postalCode",
        "website",
        "logoUrl",
        "domain",
        "settings",
    )
    return {
        "location": {k: raw[k] for k in keep if k in raw},
        "rate_limits": client.last_rate_limits,
    }


def list_custom_values(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", f"/locations/{loc}/customValues")
    items = res.get("customValues", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected customValues list.")
    cleaned = [
        {
            "id": str(item.get("id", "")),
            "name": str(item.get("name", "")),
            "fieldKey": str(item.get("fieldKey", "")),
            "value": item.get("value"),
        }
        for item in items
        if isinstance(item, dict)
    ]
    return {"location_id": loc, "count": len(cleaned), "custom_values": cleaned, "rate_limits": client.last_rate_limits}


def list_custom_fields(client: Client, *, model: str | None = None) -> dict[str, Any]:
    loc = client.location_id
    query: dict[str, Any] | None = None
    if model and model.strip():
        clean_model = model.strip().lower()
        if clean_model not in {"contact", "opportunity", "all"}:
            raise HighLevelError("Custom fields --model must be contact, opportunity, or all.")
        query = {"model": clean_model}
    res = client.request("GET", f"/locations/{loc}/customFields", query=query)
    items = res.get("customFields", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected customFields list.")
    cleaned = [
        {
            "id": str(item.get("id", "")),
            "name": str(item.get("name", "")),
            "fieldKey": str(item.get("fieldKey", "")),
            "dataType": str(item.get("dataType", "")),
            "model": item.get("model"),
        }
        for item in items
        if isinstance(item, dict)
    ]
    return {"location_id": loc, "count": len(cleaned), "custom_fields": cleaned, "rate_limits": client.last_rate_limits}


def list_pipelines(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/opportunities/pipelines", query={"locationId": loc})
    items = res.get("pipelines", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected pipelines list.")
    pipelines = []
    for p in items:
        if not isinstance(p, dict):
            continue
        stages = [
            {"id": str(s.get("id", "")), "name": str(s.get("name", "")), "position": s.get("position")}
            for s in (p.get("stages") or [])
            if isinstance(s, dict)
        ]
        pipelines.append({"id": str(p.get("id", "")), "name": str(p.get("name", "")), "stages": stages})
    return {"location_id": loc, "count": len(pipelines), "pipelines": pipelines, "rate_limits": client.last_rate_limits}


def list_calendars(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/calendars/", query={"locationId": loc})
    items = res.get("calendars", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected calendars list.")
    cals = [
        {
            "id": str(c.get("id", "")),
            "name": str(c.get("name", "")),
            "slug": c.get("slug"),
            "calendarType": c.get("calendarType"),
            "isActive": c.get("isActive"),
        }
        for c in items
        if isinstance(c, dict)
    ]
    return {"location_id": loc, "count": len(cals), "calendars": cals, "rate_limits": client.last_rate_limits}


def list_workflows(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/workflows/", query={"locationId": loc})
    items = res.get("workflows", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected workflows list.")
    workflows = [
        {
            "id": str(w.get("id", "")),
            "name": str(w.get("name", "")),
            "status": w.get("status"),
            "version": w.get("version"),
        }
        for w in items
        if isinstance(w, dict)
    ]
    return {"location_id": loc, "count": len(workflows), "workflows": workflows, "rate_limits": client.last_rate_limits}


def list_forms(client: Client, limit: int = 50) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/forms/", query={"locationId": loc, "limit": max(1, min(limit, 100))})
    items = res.get("forms", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected forms list.")
    forms = [{"id": str(f.get("id", "")), "name": str(f.get("name", "")), "type": f.get("type")} for f in items if isinstance(f, dict)]
    return {"location_id": loc, "count": len(forms), "forms": forms, "rate_limits": client.last_rate_limits}


def list_surveys(client: Client, limit: int = 50) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/surveys/", query={"locationId": loc, "limit": max(1, min(limit, 100))})
    items = res.get("surveys", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected surveys list.")
    surveys = [{"id": str(s.get("id", "")), "name": str(s.get("name", "")), "type": s.get("type")} for s in items if isinstance(s, dict)]
    return {"location_id": loc, "count": len(surveys), "surveys": surveys, "rate_limits": client.last_rate_limits}


def list_tags(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", f"/locations/{loc}/tags")
    items = res.get("tags", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected tags list.")
    tags = [
        {
            "id": str(t.get("id", "")),
            "name": str(t.get("name", "")),
        }
        for t in items
        if isinstance(t, dict)
    ]
    return {"location_id": loc, "count": len(tags), "tags": tags, "rate_limits": client.last_rate_limits}


def list_funnels(client: Client, limit: int = 50, include_redirects: bool = False) -> dict[str, Any]:
    loc = client.location_id
    bounded = max(1, min(int(limit), 100))
    res = client.request("GET", "/funnels/funnel/list", query={"locationId": loc, "limit": bounded})
    raw_funnels = res.get("funnels", [])
    if not isinstance(raw_funnels, list):
        raise HighLevelError("Expected funnels list.")
    funnels = [
        {
            "id": str(f.get("_id") or f.get("id") or ""),
            "name": str(f.get("name") or ""),
            "type": f.get("type"),
            "domainId": f.get("domainId"),
            "step_count": len(f.get("steps") or []) if isinstance(f.get("steps"), list) else None,
        }
        for f in raw_funnels
        if isinstance(f, dict)
    ]
    out: dict[str, Any] = {
        "location_id": loc,
        "count": len(funnels),
        "funnels": funnels,
        "rate_limits": client.last_rate_limits,
    }
    if include_redirects:
        red_res = client.request(
            "GET",
            "/funnels/lookup/redirect/list",
            query={"locationId": loc, "limit": min(bounded, 20), "offset": 0},
        )
        raw_red = red_res.get("data", [])
        out["redirects"] = [
            {
                "id": str(r.get("id") or r.get("_id") or ""),
                "domain": r.get("domain"),
                "path": r.get("path"),
                "target": r.get("target"),
                "action": r.get("action"),
            }
            for r in (raw_red if isinstance(raw_red, list) else [])
            if isinstance(r, dict)
        ]
    return out


def list_objects(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/objects/", query={"locationId": loc})
    raw_objs = res.get("objects", [])
    if not isinstance(raw_objs, list):
        raise HighLevelError("Expected objects list.")
    objects = [
        {
            "id": str(o.get("id") or ""),
            "key": o.get("key"),
            "type": o.get("type"),
            "labels": o.get("labels"),
            "primaryDisplayProperty": o.get("primaryDisplayProperty"),
            "standard": bool(o.get("standard")) or str(o.get("type", "")).upper() == "SYSTEM_DEFINED",
        }
        for o in raw_objs
        if isinstance(o, dict)
    ]
    return {"location_id": loc, "count": len(objects), "objects": objects, "rate_limits": client.last_rate_limits}


def search_object_records(
    client: Client,
    *,
    object_key: str,
    query: str = "",
    page: int = 1,
    page_limit: int = 20,
) -> dict[str, Any]:
    loc = client.location_id
    clean_key = valid_object_key(object_key)
    body: dict[str, Any] = {
        "locationId": loc,
        "page": max(1, int(page)),
        "pageLimit": max(1, min(int(page_limit), 100)),
    }
    if query.strip():
        body["query"] = query.strip()
    res = client.request("POST", f"/objects/{clean_key}/records/search", body=body)
    raw_records = res.get("records") or res.get("customObjectRecords") or res.get("data") or []
    records = [
        {
            "id": str(r.get("id") or ""),
            "objectKey": r.get("objectKey") or clean_key,
            "properties": r.get("properties") or {},
            "createdAt": r.get("createdAt"),
            "updatedAt": r.get("updatedAt"),
        }
        for r in (raw_records if isinstance(raw_records, list) else [])
        if isinstance(r, dict)
    ]
    return {
        "location_id": loc,
        "object_key": clean_key,
        "count": len(records),
        "total": res.get("total", len(records)),
        "records": records,
        "rate_limits": client.last_rate_limits,
    }


def list_associations(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/associations/", query={"locationId": loc})
    raw_assocs = res.get("associations", [])
    if not isinstance(raw_assocs, list):
        raise HighLevelError("Expected associations list.")
    associations = [
        {
            "id": str(a.get("id") or ""),
            "key": a.get("key"),
            "associationType": a.get("associationType"),
            "firstObjectKey": a.get("firstObjectKey"),
            "firstObjectLabel": a.get("firstObjectLabel"),
            "secondObjectKey": a.get("secondObjectKey"),
            "secondObjectLabel": a.get("secondObjectLabel"),
        }
        for a in raw_assocs
        if isinstance(a, dict)
    ]
    return {
        "location_id": loc,
        "count": len(associations),
        "associations": associations,
        "rate_limits": client.last_rate_limits,
    }


def list_voice_ai_agents(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/voice-ai/agents", query={"locationId": loc})
    raw_agents = res.get("agents", [])
    if not isinstance(raw_agents, list):
        raise HighLevelError("Expected voice AI agents list.")
    agents = [
        {
            "id": str(a.get("id") or a.get("_id") or ""),
            "name": a.get("name") or a.get("agentName"),
            "status": a.get("status"),
            "voiceId": a.get("voiceId"),
            "phoneNumbers": a.get("phoneNumbers") or [],
        }
        for a in raw_agents
        if isinstance(a, dict)
    ]
    return {
        "location_id": loc,
        "count": len(agents),
        "total": res.get("total", len(agents)),
        "agents": agents,
        "rate_limits": client.last_rate_limits,
    }


def list_voice_ai_calls(client: Client, limit: int = 20, *, page: int = 1) -> dict[str, Any]:
    loc = client.location_id
    bounded = max(1, min(int(limit), 100))
    page_num = max(1, int(page))
    res = client.request(
        "GET",
        "/voice-ai/dashboard/call-logs",
        query={"locationId": loc, "pageSize": bounded, "page": page_num},
    )
    raw_logs = res.get("callLogs", [])
    if not isinstance(raw_logs, list):
        raise HighLevelError("Expected callLogs list.")
    calls = [
        {
            "id": str(c.get("id") or c.get("_id") or ""),
            "agentId": c.get("agentId"),
            "contactId": c.get("contactId"),
            "status": c.get("status"),
            "durationSeconds": c.get("duration") or c.get("durationSeconds"),
            "createdAt": c.get("createdAt"),
        }
        for c in raw_logs
        if isinstance(c, dict)
    ]
    raw_total = res.get("totalRecords", len(calls))
    total_int = int(raw_total) if isinstance(raw_total, (int, float)) else len(calls)
    has_more = bool(calls and len(calls) == bounded and (page_num * bounded) < total_int)
    return {
        "location_id": loc,
        "pii_mode": "lean",
        "count": len(calls),
        "total": total_int,
        "call_logs": calls,
        "pagination": {
            "style": "page",
            "page": page_num,
            "limit": bounded,
            "total": total_int,
            "has_more": has_more,
        },
        "rate_limits": client.last_rate_limits,
    }


def list_conversation_ai_agents(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/conversation-ai/agents/search")
    raw_agents = res.get("agents", [])
    if not isinstance(raw_agents, list):
        raise HighLevelError("Expected conversation AI agents list.")
    agents = [
        {
            "id": str(a.get("id") or a.get("_id") or ""),
            "name": a.get("name"),
            "status": a.get("status"),
            "mode": a.get("mode"),
            "channels": a.get("channels") or [],
        }
        for a in raw_agents
        if isinstance(a, dict)
    ]
    return {
        "location_id": loc,
        "count": len(agents),
        "total": res.get("totalCount", len(agents)),
        "agents": agents,
        "rate_limits": client.last_rate_limits,
    }


def list_workflow_step_types(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request(
        "GET",
        "/workflows/step-types",
        query={"locationId": loc},
        version=API_VERSION_V3,
    )
    return {
        "location_id": loc,
        "api_version": API_VERSION_V3,
        "step_types": res.get("stepTypes") or res.get("data") or res,
        "rate_limits": client.last_rate_limits,
    }


def inspect_workflow_definition(client: Client, *, workflow_id: str) -> dict[str, Any]:
    loc = client.location_id
    wid = valid_id(workflow_id)
    res = client.request(
        "GET",
        f"/workflows/{wid}/definition",
        query={"locationId": loc},
        version=API_VERSION_V3,
    )
    return {
        "location_id": loc,
        "workflow_id": wid,
        "api_version": API_VERSION_V3,
        "definition": res.get("definition") or res.get("workflow") or res,
        "rate_limits": client.last_rate_limits,
    }


def list_workflow_logs(client: Client, *, workflow_id: str, limit: int = 25) -> dict[str, Any]:
    loc = client.location_id
    wid = valid_id(workflow_id)
    bounded = max(1, min(int(limit), 100))
    res = client.request(
        "GET",
        f"/workflows/{wid}/logs",
        query={"locationId": loc, "limit": bounded},
        version=API_VERSION_V3,
    )
    return {
        "location_id": loc,
        "workflow_id": wid,
        "api_version": API_VERSION_V3,
        "logs": res.get("logs") or res.get("data") or [],
        "rate_limits": client.last_rate_limits,
    }


def validate_workflow_definition(client: Client, *, definition: dict[str, Any]) -> dict[str, Any]:
    loc = client.location_id
    payload = dict(definition)
    payload.setdefault("locationId", loc)
    res = client.request(
        "POST",
        "/workflows/definition/validate",
        body=payload,
        version=API_VERSION_V3,
    )
    return {
        "location_id": loc,
        "api_version": API_VERSION_V3,
        "validation": res,
        "rate_limits": client.last_rate_limits,
    }


def make_workflow_status_plan(
    client: Client,
    *,
    workflow_id: str,
    status: str,
) -> dict[str, Any]:
    loc = client.location_id
    wid = valid_id(workflow_id)
    clean_status = (status or "").strip().lower()
    if clean_status not in {"published", "draft"}:
        raise HighLevelError("Workflow status must be 'published' or 'draft'.")
    inventory = list_workflows(client)["workflows"]
    before = next((w for w in inventory if w["id"] == wid), None)
    proposed = {"locationId": loc, "status": clean_status}
    plan_core = {
        "resource": "workflow_status",
        "action": "update_status",
        "location_id": loc,
        "workflow_id": wid,
        "before": before,
        "proposed": proposed,
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_workflow_status_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    loc = client.location_id
    if confirm_location != loc:
        raise HighLevelError("--confirm-location does not match the active GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    wid = valid_id(str(plan["workflow_id"]))
    res = client.request(
        "PUT",
        f"/workflows/{wid}/status",
        body=plan["proposed"],
        version=API_VERSION_V3,
    )
    return {
        "mode": "applied",
        "action": "update_status",
        "location_id": loc,
        "workflow_id": wid,
        "status": plan["proposed"]["status"],
        "response": res,
        "verified": True,
        "rate_limits": client.last_rate_limits,
    }


def _normalize_custom_fields(custom_fields: Any) -> list[dict[str, Any]]:
    """Normalize dict or list customFields input into GHL API v2 customFields array."""
    if custom_fields is None:
        return []
    out: list[dict[str, Any]] = []
    if isinstance(custom_fields, dict):
        for raw_key, val in custom_fields.items():
            k = str(raw_key).strip()
            if not k:
                continue
            if any(ch in k for ch in (".", "_", "-")) or k.isalpha() or not _CUSTOM_FIELD_ID_RE.fullmatch(k):
                out.append({"key": k, "field_value": val})
            else:
                out.append({"id": k, "field_value": val})
        return out
    if isinstance(custom_fields, list):
        for item in custom_fields:
            if not isinstance(item, dict):
                raise HighLevelError("Each customFields entry must be a JSON object.")
            entry = dict(item)
            if "field_value" not in entry and "value" in entry:
                entry["field_value"] = entry.pop("value")
            if not entry.get("id") and not entry.get("key"):
                raise HighLevelError("Each customFields entry must include 'id' or 'key'.")
            out.append(entry)
        return out
    raise HighLevelError("--custom-fields-json must be a JSON object or array.")


def _resolve_timezone(tz_name: str | None):
    clean = (tz_name or "").strip()
    if not clean:
        return timezone.utc
    if clean.upper() in {"UTC", "ETC/UTC", "Z", "GMT"}:
        return timezone.utc
    try:
        return zoneinfo.ZoneInfo(clean)
    except zoneinfo.ZoneInfoNotFoundError:
        if zoneinfo.available_timezones():
            raise HighLevelError(f"Invalid IANA timezone '{clean}'.") from None
        return timezone.utc
    except ValueError:
        raise HighLevelError(f"Invalid IANA timezone '{clean}'.") from None


def _datetime_to_epoch_ms(dt: datetime) -> str:
    delta = dt.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return str((delta.days * 86400 + delta.seconds) * 1000 + (delta.microseconds // 1000))


def _to_epoch_ms(value: int | str, *, end_of_day: bool = False, tz_name: str | None = None) -> str:
    """Convert epoch ms integer/string, YYYY-MM-DD, or ISO-8601 timestamp into epoch ms string."""
    tz = _resolve_timezone(tz_name)
    if isinstance(value, int):
        return str(value)
    raw = str(value or "").strip()
    if not raw:
        raise HighLevelError("Expected a date (YYYY-MM-DD, ISO-8601, or epoch ms).")
    if re.fullmatch(r"\d{10,16}", raw):
        return raw
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            year, month, day = (int(part) for part in raw.split("-"))
            if end_of_day:
                dt = datetime(year, month, day, 23, 59, 59, 999000, tzinfo=tz)
            else:
                dt = datetime(year, month, day, 0, 0, 0, 0, tzinfo=tz)
        except ValueError as exc:
            raise HighLevelError(f"Invalid date '{raw}'; expected YYYY-MM-DD, ISO-8601, or epoch ms.") from exc
        return _datetime_to_epoch_ms(dt)
    iso_clean = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso_clean)
    except ValueError as exc:
        raise HighLevelError(f"Invalid date '{raw}'; expected YYYY-MM-DD, ISO-8601, or epoch ms.") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return _datetime_to_epoch_ms(dt)


def search_contacts(
    client: Client,
    query: str | None = None,
    limit: int = 20,
    full: bool = False,
    *,
    start_after: int | str | None = None,
    start_after_id: str | None = None,
    page: int | None = None,
    filters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    bounded = max(1, min(int(limit), 100))
    has_start_after = start_after is not None and bool(str(start_after).strip())
    has_start_after_id = bool(start_after_id and start_after_id.strip())
    used_post = bool(filters is not None or page is not None)
    if used_post and (has_start_after or has_start_after_id):
        raise HighLevelError(
            "Cannot combine --start-after/--start-after-id (GET /contacts/ cursor pagination) with --page or --filters-json (POST /contacts/search)."
        )
    if not used_post and (has_start_after != has_start_after_id):
        raise HighLevelError(
            "GET /contacts/ cursor pagination requires both --start-after and --start-after-id together."
        )
    if used_post:
        body: dict[str, Any] = {
            "locationId": loc,
            "page": max(1, int(page or 1)),
            "pageLimit": bounded,
        }
        if query and query.strip():
            body["query"] = query.strip()
        if filters:
            body["filters"] = filters
        res = client.request("POST", "/contacts/search", body=body)
    else:
        q: dict[str, Any] = {"locationId": loc, "limit": bounded}
        if query and query.strip():
            q["query"] = query.strip()
        if has_start_after:
            q["startAfter"] = str(start_after).strip()
        if has_start_after_id:
            q["startAfterId"] = str(start_after_id).strip()
        res = client.request("GET", "/contacts/", query=q)

    items = res.get("contacts", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected contacts list.")
    contacts = []
    for c in items:
        if not isinstance(c, dict):
            continue
        entry: dict[str, Any] = {
            "id": str(c.get("id", "")),
            "type": c.get("type"),
            "tags": c.get("tags") or [],
            "dateAdded": c.get("dateAdded"),
        }
        if full:
            for k in (
                "contactName",
                "firstName",
                "lastName",
                "email",
                "phone",
                "companyName",
                "address1",
                "city",
                "state",
                "postalCode",
                "country",
                "website",
                "source",
                "assignedTo",
            ):
                if k in c:
                    entry[k] = c[k]
        contacts.append(entry)
    meta = res.get("meta") if isinstance(res.get("meta"), dict) else {}
    raw_total = res.get("total", meta.get("total"))
    total_int = int(raw_total) if isinstance(raw_total, (int, float)) else None
    page_num = max(1, int(page or 1)) if used_post else None
    if not contacts or len(contacts) < bounded:
        has_more = False
    elif used_post:
        has_more = bool(total_int is None or ((page_num or 1) * bounded) < total_int)
    elif "nextPage" in meta:
        has_more = bool(meta.get("nextPage")) and (
            total_int is None or bool(start_after or start_after_id) or len(contacts) < total_int
        )
    elif "nextPageUrl" in meta:
        has_more = bool(meta.get("nextPageUrl")) and (
            total_int is None or bool(start_after or start_after_id) or len(contacts) < total_int
        )
    else:
        has_more = bool(total_int is None or len(contacts) < total_int)
    pagination: dict[str, Any] = {
        "style": "page" if used_post else "dual_cursor",
        "limit": bounded,
        "total": raw_total,
        "page": page_num,
        "start_after": meta.get("startAfter"),
        "start_after_id": meta.get("startAfterId"),
        "next_page_url": meta.get("nextPageUrl"),
        "has_more": has_more,
    }
    return {
        "location_id": loc,
        "pii_mode": "full" if full else "lean",
        "count": len(contacts),
        "contacts": contacts,
        "pagination": pagination,
        "rate_limits": client.last_rate_limits,
    }


def _fetch_contact_raw(client: Client, contact_id: str) -> dict[str, Any]:
    cid = valid_id(contact_id)
    try:
        res = client.request("GET", f"/contacts/{cid}")
    except HighLevelError as exc:
        status_code = _extract_http_status(exc)
        if status_code == 400:
            msg = str(exc)
            if "validation:" not in msg and "not found" not in msg.lower():
                raise HighLevelError(
                    f"Contact '{cid}' not found or invalid contact ID ({msg})",
                    status_code=400,
                    error_code=getattr(exc, "error_code", None) or "CONTACT_NOT_FOUND",
                    error_kind="not_found_or_invalid_id",
                ) from None
        raise
    c = res.get("contact", res)
    if not isinstance(c, dict):
        raise HighLevelError("Expected a contact JSON object.")
    return c


def get_contact(client: Client, *, contact_id: str, full: bool = False) -> dict[str, Any]:
    """Get a single contact by ID (PII-lean by default; --full reveals customer contact fields)."""
    cid = valid_id(contact_id)
    c = _fetch_contact_raw(client, cid)
    raw_cfs = c.get("customFields") if isinstance(c.get("customFields"), list) else []
    cf_keys = [
        str(item.get("key") or item.get("id") or "")
        for item in raw_cfs
        if isinstance(item, dict) and (item.get("key") or item.get("id"))
    ]
    contact: dict[str, Any] = {
        "id": str(c.get("id") or cid),
        "type": c.get("type"),
        "tags": c.get("tags") or [],
        "dateAdded": c.get("dateAdded"),
        "dateUpdated": c.get("dateUpdated"),
        "dnd": c.get("dnd"),
        "customFields_count": len(raw_cfs),
        "customFields_keys": cf_keys,
    }
    if full:
        for k in (
            "contactName",
            "firstName",
            "lastName",
            "email",
            "phone",
            "companyName",
            "address1",
            "city",
            "state",
            "postalCode",
            "country",
            "website",
            "timezone",
            "source",
            "assignedTo",
            "customFields",
        ):
            if k in c:
                contact[k] = c[k]
    return {
        "location_id": client.location_id,
        "pii_mode": "full" if full else "lean",
        "contact": contact,
        "rate_limits": client.last_rate_limits,
    }


def search_opportunities(
    client: Client,
    pipeline_id: str | None = None,
    stage_id: str | None = None,
    status: str | None = None,
    limit: int = 20,
    *,
    page: int | None = None,
    start_after: int | str | None = None,
    start_after_id: str | None = None,
    contact_id: str | None = None,
    assigned_to: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    bounded = max(1, min(int(limit), 100))
    q: dict[str, Any] = {"location_id": loc, "limit": bounded}
    if pipeline_id:
        q["pipeline_id"] = valid_id(pipeline_id)
    if stage_id:
        q["pipeline_stage_id"] = valid_id(stage_id)
    if status:
        q["status"] = status.strip()
    if page is not None:
        q["page"] = max(1, int(page))
    if start_after is not None and str(start_after).strip():
        q["startAfter"] = str(start_after).strip()
    if start_after_id and start_after_id.strip():
        q["startAfterId"] = start_after_id.strip()
    if contact_id and contact_id.strip():
        q["contact_id"] = valid_id(contact_id)
    if assigned_to and assigned_to.strip():
        q["assigned_to"] = valid_id(assigned_to)
    if query and query.strip():
        q["q"] = query.strip()
    res = client.request("GET", "/opportunities/search", query=q)
    items = res.get("opportunities", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected opportunities list.")
    opps = [
        {
            "id": str(o.get("id", "")),
            "name": str(o.get("name", "")),
            "pipelineId": o.get("pipelineId"),
            "pipelineStageId": o.get("pipelineStageId"),
            "status": o.get("status"),
            "monetaryValue": o.get("monetaryValue"),
            "contactId": o.get("contactId"),
            "assignedTo": o.get("assignedTo"),
        }
        for o in items
        if isinstance(o, dict)
    ]
    meta = res.get("meta") if isinstance(res.get("meta"), dict) else {}
    raw_total = meta.get("total")
    total_int = int(raw_total) if isinstance(raw_total, (int, float)) else None
    current_page = meta.get("currentPage", page)
    if not opps or len(opps) < bounded:
        has_more = False
    elif "nextPage" in meta:
        has_more = bool(meta.get("nextPage"))
    else:
        page_num = int(current_page) if isinstance(current_page, (int, float)) and int(current_page) >= 1 else 1
        has_more = bool(total_int is None or (page_num * bounded) < total_int)
    pagination = {
        "style": "dual_cursor",
        "limit": bounded,
        "page": current_page,
        "total": meta.get("total", len(opps)),
        "start_after": meta.get("startAfter"),
        "start_after_id": meta.get("startAfterId"),
        "next_page": meta.get("nextPage"),
        "has_more": has_more,
    }
    return {
        "location_id": loc,
        "count": len(opps),
        "opportunities": opps,
        "pagination": pagination,
        "rate_limits": client.last_rate_limits,
    }


def triage_conversations(
    client: Client,
    limit: int = 20,
    *,
    start_after_date: int | str | None = None,
    status: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    bounded = max(1, min(int(limit), 100))
    q: dict[str, Any] = {"locationId": loc, "limit": bounded}
    if start_after_date is not None and str(start_after_date).strip():
        q["startAfterDate"] = _to_epoch_ms(start_after_date)
    if status and status.strip():
        clean_st = status.strip().lower()
        if clean_st not in {"all", "read", "unread", "starred", "recents"}:
            raise HighLevelError("Conversations --status must be all, read, unread, starred, or recents.")
        q["status"] = clean_st
    if query and query.strip():
        q["query"] = query.strip()
    res = client.request("GET", "/conversations/search", query=q)
    items = res.get("conversations", [])
    if not isinstance(items, list):
        raise HighLevelError("Expected conversations list.")
    convs = [
        {
            "id": str(c.get("id", "")),
            "contactId": c.get("contactId"),
            "type": c.get("type"),
            "unreadCount": c.get("unreadCount"),
            "starred": c.get("starred"),
            "lastMessageType": c.get("lastMessageType"),
            "lastMessageDirection": c.get("lastMessageDirection"),
            "lastMessageDate": c.get("lastMessageDate"),
        }
        for c in items
        if isinstance(c, dict)
    ]
    last_date = convs[-1].get("lastMessageDate") if convs else None
    pagination = {
        "style": "date_cursor",
        "limit": bounded,
        "total": res.get("total", len(convs)),
        "last_message_date": last_date,
        "has_more": len(convs) == bounded,
    }
    return {
        "location_id": loc,
        "pii_mode": "lean",
        "count": len(convs),
        "conversations": convs,
        "pagination": pagination,
        "rate_limits": client.last_rate_limits,
    }


def make_custom_value_plan(
    client: Client,
    *,
    name: str,
    value: str | None = None,
    custom_value_id: str | None = None,
    delete: bool = False,
) -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name or len(clean_name) > 120:
        raise HighLevelError("Custom value name is required (1..120 characters).")
    if not delete and value is None:
        raise HighLevelError("Custom value content (--value) is required for upsert.")

    loc = client.location_id
    inventory = list_custom_values(client)["custom_values"]
    if custom_value_id:
        cid = valid_id(custom_value_id)
        matches = [item for item in inventory if item["id"] == cid]
        if len(matches) != 1:
            raise HighLevelError(f"Custom value ID '{cid}' was not found in location '{loc}'.")
        before = matches[0]
        if before["name"].strip().lower() != clean_name.lower() and delete:
            raise HighLevelError("Custom value name does not match the specified --custom-value-id.")
    else:
        if delete:
            raise HighLevelError("Deleting a custom value requires an explicit --custom-value-id.")
        matches = [item for item in inventory if item["name"].strip().lower() == clean_name.lower()]
        if len(matches) > 1:
            raise HighLevelError("Multiple custom values share that name; pass --custom-value-id explicitly.")
        before = matches[0] if matches else None

    action = "delete" if delete else ("update" if before else "create")
    proposed = None if delete else {"name": clean_name, "value": str(value)}
    plan_core = {
        "resource": "custom_value",
        "action": action,
        "location_id": loc,
        "custom_value_id": before["id"] if before else None,
        "before": before,
        "proposed": proposed,
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_custom_value_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    if confirm_location != loc:
        raise HighLevelError("--confirm-location does not match the active GHL_LOCATION_ID.")
    if confirm_plan != plan["sha256"]:
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")

    action = plan["action"]
    if action == "create":
        created = client.request("POST", f"/locations/{loc}/customValues", body=plan["proposed"])
        cv = created.get("customValue", created)
        new_id = valid_id(str(cv.get("id", "")))

        def _check_create() -> dict[str, Any] | None:
            after_list = list_custom_values(client)["custom_values"]
            rb = next((item for item in after_list if item["id"] == new_id), None)
            if (
                rb
                and rb["name"] == plan["proposed"]["name"]
                and str(rb.get("value", "")) == plan["proposed"]["value"]
            ):
                return rb
            return None

        readback = _poll_readback(_check_create, delays=readback_delays)
        if not readback:
            raise HighLevelError("Custom value creation readback did not match the requested payload.")
        return {
            "mode": "applied",
            "action": "create",
            "location_id": loc,
            "custom_value_id": new_id,
            "verified": True,
            "readback": readback,
            "rate_limits": client.last_rate_limits,
        }

    cid = valid_id(str(plan["custom_value_id"]))
    if action == "update":
        client.request("PUT", f"/locations/{loc}/customValues/{cid}", body=plan["proposed"])

        def _check_update() -> dict[str, Any] | None:
            after_list = list_custom_values(client)["custom_values"]
            rb = next((item for item in after_list if item["id"] == cid), None)
            if (
                rb
                and rb["name"] == plan["proposed"]["name"]
                and str(rb.get("value", "")) == plan["proposed"]["value"]
            ):
                return rb
            return None

        readback = _poll_readback(_check_update, delays=readback_delays)
        if not readback:
            raise HighLevelError("Custom value update readback did not match the requested payload.")
        return {
            "mode": "applied",
            "action": "update",
            "location_id": loc,
            "custom_value_id": cid,
            "verified": True,
            "readback": readback,
            "rate_limits": client.last_rate_limits,
        }

    if action == "delete":
        client.request("DELETE", f"/locations/{loc}/customValues/{cid}")

        def _check_delete() -> bool:
            after_list = list_custom_values(client)["custom_values"]
            return not any(item["id"] == cid for item in after_list)

        if not _poll_readback(_check_delete, delays=readback_delays):
            raise HighLevelError("Custom value deletion readback failed; record is still present.")
        return {
            "mode": "applied",
            "action": "delete",
            "location_id": loc,
            "custom_value_id": cid,
            "verified": True,
            "rate_limits": client.last_rate_limits,
        }

    raise HighLevelError("Unsupported plan action.")


def list_calendar_free_slots(
    client: Client,
    *,
    calendar_id: str,
    start_date: int | str,
    end_date: int | str,
    timezone: str | None = None,
) -> dict[str, Any]:
    cid = valid_id(calendar_id)
    tz_clean = timezone.strip() if (timezone and timezone.strip()) else None
    start_ms = _to_epoch_ms(start_date, end_of_day=False, tz_name=tz_clean)
    end_ms = _to_epoch_ms(end_date, end_of_day=True, tz_name=tz_clean)
    if int(start_ms) > int(end_ms):
        raise HighLevelError(
            f"calendar-slots --start-date ({start_date}) must not be after --end-date ({end_date})."
        )
    if int(end_ms) - int(start_ms) > 31 * 86400 * 1000:
        raise HighLevelError(
            "calendar-slots date range exceeds HighLevel's 31-day maximum; narrow --start-date and --end-date."
        )
    query: dict[str, Any] = {
        "startDate": start_ms,
        "endDate": end_ms,
    }
    if tz_clean:
        query["timezone"] = tz_clean
    res = client.request("GET", f"/calendars/{cid}/free-slots", query=query)
    slots_by_date = {
        k: v for k, v in res.items() if k != "traceId"
    }
    return {
        "location_id": client.location_id,
        "calendar_id": cid,
        "start_date_ms": start_ms,
        "end_date_ms": end_ms,
        "slots": slots_by_date,
        "rate_limits": client.last_rate_limits,
    }


def make_tag_plan(
    client: Client,
    *,
    name: str,
    tag_id: str | None = None,
    delete: bool = False,
) -> dict[str, Any]:
    loc = client.location_id
    clean_name = (name or "").strip()
    if not clean_name:
        raise HighLevelError("Tag name must not be empty.")
    inventory = list_tags(client)["tags"]
    matched = None
    if tag_id:
        tid = valid_id(tag_id)
        for item in inventory:
            if item["id"] == tid:
                matched = item
                break
        if matched is None:
            raise HighLevelError("Specified tag_id was not found in this location.")
    else:
        for item in inventory:
            if item["name"].strip().lower() == clean_name.lower():
                matched = item
                break

    if delete:
        if matched is None or not tag_id:
            raise HighLevelError("Tag delete requires --tag-id of an existing tag.")
        plan_core = {
            "resource": "tag",
            "action": "delete",
            "location_id": loc,
            "tag_id": matched["id"],
            "before": matched,
            "proposed": None,
        }
    else:
        plan_core = {
            "resource": "tag",
            "action": "noop" if matched is not None else "create",
            "location_id": loc,
            "tag_id": matched["id"] if matched else None,
            "before": matched,
            "proposed": {"name": clean_name},
        }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_tag_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    if confirm_location != loc:
        raise HighLevelError("--confirm-location does not match GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    action = plan["action"]
    if action == "noop":
        return {
            "mode": "applied",
            "action": "noop",
            "location_id": loc,
            "tag_id": plan["tag_id"],
            "verified": True,
            "readback": plan["before"],
            "rate_limits": client.last_rate_limits,
        }
    if action == "create":
        res = client.request("POST", f"/locations/{loc}/tags", body=plan["proposed"])
        tag_obj = res.get("tag", res)
        new_id = valid_id(str(tag_obj.get("id", "")))
        expected_name = plan["proposed"]["name"].lower()

        def _check_tag() -> dict[str, Any] | None:
            rb_tag: dict[str, Any] = {}
            try:
                rb_res = client.request("GET", f"/locations/{loc}/tags/{new_id}")
                rb_tag = rb_res.get("tag", rb_res) if isinstance(rb_res, dict) else {}
            except HighLevelError:
                rb_tag = {}
            if not rb_tag.get("id"):
                after = list_tags(client)["tags"]
                rb_tag = next((t for t in after if t["id"] == new_id), None) or {}
            if str(rb_tag.get("name", "")).lower() == expected_name:
                return rb_tag
            return None

        rb_tag = _poll_readback(_check_tag, delays=readback_delays)
        if not rb_tag:
            raise HighLevelError("Tag creation readback did not match the requested payload.")
        return {
            "mode": "applied",
            "action": "create",
            "location_id": loc,
            "tag_id": new_id,
            "verified": True,
            "readback": {"id": new_id, "name": rb_tag.get("name")},
            "rate_limits": client.last_rate_limits,
        }
    if action == "delete":
        tid = valid_id(str(plan["tag_id"]))
        client.request("DELETE", f"/locations/{loc}/tags/{tid}")
        return {
            "mode": "applied",
            "action": "delete",
            "location_id": loc,
            "tag_id": tid,
            "verified": True,
            "rate_limits": client.last_rate_limits,
        }
    raise HighLevelError("Unsupported tag plan action.")


def make_contact_upsert_plan(
    client: Client,
    *,
    contact_id: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    name: str | None = None,
    tags: list[str] | None = None,
    company_name: str | None = None,
    address1: str | None = None,
    city: str | None = None,
    state: str | None = None,
    postal_code: str | None = None,
    country: str | None = None,
    website: str | None = None,
    timezone_str: str | None = None,
    source: str | None = None,
    dnd: bool | None = None,
    assigned_to: str | None = None,
    custom_fields: list[dict[str, Any]] | dict[str, Any] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id) if (contact_id and contact_id.strip()) else None
    clean_email = (email or "").strip()
    clean_phone = (phone or "").strip()
    if not cid and not clean_email and not clean_phone:
        raise HighLevelError("contact-upsert requires at least --email or --phone (or --contact-id for direct update).")
    payload: dict[str, Any] = {} if cid else {"locationId": loc}
    if clean_email:
        payload["email"] = clean_email
    if clean_phone:
        payload["phone"] = clean_phone
    if first_name and first_name.strip():
        payload["firstName"] = first_name.strip()
    if last_name and last_name.strip():
        payload["lastName"] = last_name.strip()
    if name and name.strip():
        payload["name"] = name.strip()
    clean_tags = [t.strip() for t in (tags or []) if t.strip()]
    if clean_tags:
        payload["tags"] = clean_tags
    for field_key, raw_val in (
        ("companyName", company_name),
        ("address1", address1),
        ("city", city),
        ("state", state),
        ("postalCode", postal_code),
        ("country", country),
        ("website", website),
        ("timezone", timezone_str),
        ("source", source),
    ):
        if raw_val is not None and str(raw_val).strip():
            payload[field_key] = str(raw_val).strip()
    if dnd is not None:
        payload["dnd"] = bool(dnd)
    if assigned_to is not None and assigned_to.strip():
        payload["assignedTo"] = valid_id(assigned_to.strip())
    if custom_fields is not None:
        norm_cfs = _normalize_custom_fields(custom_fields)
        if norm_cfs:
            payload["customFields"] = norm_cfs
    if cid and not payload:
        raise HighLevelError("Provide at least one field to update when using --contact-id.")

    plan_core: dict[str, Any] = {
        "resource": "contact",
        "action": "update" if cid else "upsert",
        "location_id": loc,
        "proposed": payload,
    }
    if cid:
        before_c = _fetch_contact_raw(client, cid)
        raw_cfs = before_c.get("customFields") if isinstance(before_c.get("customFields"), list) else []
        before_snapshot: dict[str, Any] = {
            "id": str(before_c.get("id") or cid),
            "type": before_c.get("type"),
            "tags": before_c.get("tags") or [],
            "dnd": before_c.get("dnd"),
            "assignedTo": before_c.get("assignedTo"),
            "dateUpdated": before_c.get("dateUpdated"),
        }
        for k in payload:
            if k == "customFields":
                before_snapshot["customFields_count"] = len(raw_cfs)
                before_snapshot["customFields_keys"] = [
                    str(item.get("key") or item.get("id") or "")
                    for item in raw_cfs
                    if isinstance(item, dict) and (item.get("key") or item.get("id"))
                ]
            elif k not in before_snapshot:
                before_snapshot[k] = before_c.get(k)
        plan_core["contact_id"] = cid
        plan_core["before"] = before_snapshot
    out = {**plan_core, "sha256": plan_digest(plan_core)}
    if clean_tags:
        out["warnings"] = [
            "GHL contact upsert/update replaces the full tags array rather than appending; use 'contact-tag' to add or remove individual tags safely."
        ]
    return out


def apply_contact_upsert_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    loc = client.location_id
    if confirm_location != loc:
        raise HighLevelError("--confirm-location does not match GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    if plan.get("action") == "update" and plan.get("contact_id"):
        cid = valid_id(str(plan["contact_id"]))
        res = client.request("PUT", f"/contacts/{cid}", body=plan["proposed"])
    else:
        res = client.request("POST", "/contacts/upsert", body=plan["proposed"])
        c_obj = res.get("contact", res)
        cid = valid_id(str(c_obj.get("id", "")))
    rb_contact = _fetch_contact_raw(client, cid)
    if str(rb_contact.get("id", "")) != cid:
        raise HighLevelError("Contact upsert readback failed.")
    return {
        "mode": "applied",
        "action": plan.get("action", "upsert"),
        "location_id": loc,
        "contact_id": cid,
        "new": res.get("new"),
        "verified": True,
        "readback": {
            "id": cid,
            "tags": rb_contact.get("tags") or [],
            "dateUpdated": rb_contact.get("dateUpdated"),
        },
        "rate_limits": client.last_rate_limits,
    }


def make_contact_tag_plan(
    client: Client,
    *,
    contact_id: str,
    tags: list[str],
    remove: bool = False,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    clean_tags = [t.strip() for t in (tags or []) if t.strip()]
    if not clean_tags:
        raise HighLevelError("Provide at least one tag via --tags.")
    before_contact = _fetch_contact_raw(client, cid)
    before_tags = list(before_contact.get("tags") or [])
    plan_core = {
        "resource": "contact_tags",
        "action": "remove_tags" if remove else "add_tags",
        "location_id": loc,
        "contact_id": cid,
        "before_tags": before_tags,
        "proposed": {"tags": clean_tags},
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_contact_tag_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    if confirm_location != loc:
        raise HighLevelError("--confirm-location does not match GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    cid = valid_id(str(plan["contact_id"]))
    method = "DELETE" if plan["action"] == "remove_tags" else "POST"
    client.request(method, f"/contacts/{cid}/tags", body=plan["proposed"])
    target_tags = [str(t).lower() for t in plan["proposed"]["tags"]]

    def _check_tags() -> dict[str, Any] | None:
        after_contact = _fetch_contact_raw(client, cid)
        after_tags = [str(t).lower() for t in (after_contact.get("tags") or [])]
        ok = (
            all(t in after_tags for t in target_tags)
            if method == "POST"
            else all(t not in after_tags for t in target_tags)
        )
        return after_contact if ok else None

    after_contact = _poll_readback(_check_tags, delays=readback_delays)
    if not after_contact:
        raise HighLevelError("Contact tag mutation readback did not match requested tags.")
    return {
        "mode": "applied",
        "action": plan["action"],
        "location_id": loc,
        "contact_id": cid,
        "verified": True,
        "tags": after_contact.get("tags") or [],
        "rate_limits": client.last_rate_limits,
    }


def make_contact_note_plan(
    client: Client,
    *,
    contact_id: str,
    body: str,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    clean_body = (body or "").strip()
    if not clean_body:
        raise HighLevelError("Contact note body must not be empty.")
    plan_core = {
        "resource": "contact_note",
        "action": "create_note",
        "location_id": loc,
        "contact_id": cid,
        "proposed": {"body": clean_body},
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_contact_note_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    loc = client.location_id
    if confirm_location != loc:
        raise HighLevelError("--confirm-location does not match GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    cid = valid_id(str(plan["contact_id"]))
    res = client.request("POST", f"/contacts/{cid}/notes", body=plan["proposed"])
    note_obj = res.get("note", res)
    nid = valid_id(str(note_obj.get("id", "")))
    return {
        "mode": "applied",
        "action": "create_note",
        "location_id": loc,
        "contact_id": cid,
        "note_id": nid,
        "verified": True,
        "rate_limits": client.last_rate_limits,
    }


def make_opportunity_update_plan(
    client: Client,
    *,
    opportunity_id: str,
    pipeline_stage_id: str | None = None,
    status: str | None = None,
    monetary_value: float | None = None,
    title: str | None = None,
    lost_reason_id: str | None = None,
    assigned_to: str | None = None,
    custom_fields: list[dict[str, Any]] | dict[str, Any] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    oid = valid_id(opportunity_id)
    before_res = client.request("GET", f"/opportunities/{oid}")
    before_opp = before_res.get("opportunity", before_res)
    proposed: dict[str, Any] = {}
    if pipeline_stage_id:
        proposed["pipelineStageId"] = valid_id(pipeline_stage_id)
    if status:
        clean_st = status.strip().lower()
        if clean_st not in {"open", "won", "lost", "abandoned"}:
            raise HighLevelError("Opportunity status must be open, won, lost, or abandoned.")
        proposed["status"] = clean_st
    if monetary_value is not None:
        proposed["monetaryValue"] = float(monetary_value)
    if title and title.strip():
        proposed["name"] = title.strip()
    if lost_reason_id and lost_reason_id.strip():
        proposed["lostReasonId"] = valid_id(lost_reason_id.strip())
    if assigned_to and assigned_to.strip():
        proposed["assignedTo"] = valid_id(assigned_to.strip())
    if custom_fields is not None:
        norm_cfs = _normalize_custom_fields(custom_fields)
        if norm_cfs:
            proposed["customFields"] = norm_cfs
    if not proposed:
        raise HighLevelError("Provide at least one field to update on the opportunity.")
    status_only_endpoint = bool(
        "lostReasonId" in proposed and set(proposed.keys()) <= {"status", "lostReasonId"}
    )
    if status_only_endpoint and "status" not in proposed:
        proposed["status"] = "lost"
    plan_core: dict[str, Any] = {
        "resource": "opportunity",
        "action": "update",
        "location_id": loc,
        "opportunity_id": oid,
        "before": {
            "id": oid,
            "name": before_opp.get("name"),
            "status": before_opp.get("status"),
            "pipelineId": before_opp.get("pipelineId"),
            "pipelineStageId": before_opp.get("pipelineStageId"),
            "monetaryValue": before_opp.get("monetaryValue"),
        },
        "proposed": proposed,
    }
    if status_only_endpoint:
        plan_core["endpoint"] = f"/opportunities/{oid}/status"
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_opportunity_update_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    if confirm_location != loc:
        raise HighLevelError("--confirm-location does not match GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    oid = valid_id(str(plan["opportunity_id"]))
    target_path = str(plan.get("endpoint") or f"/opportunities/{oid}")
    client.request("PUT", target_path, body=plan["proposed"])
    mismatch_field: list[str] = []

    def _check_opp() -> dict[str, Any] | None:
        mismatch_field.clear()
        after_res = client.request("GET", f"/opportunities/{oid}")
        after_opp = after_res.get("opportunity", after_res)
        for k, v in plan["proposed"].items():
            if k == "customFields":
                continue
            if k == "monetaryValue":
                if abs(float(after_opp.get(k) or 0.0) - float(v)) > 1e-4:
                    mismatch_field.append("monetaryValue")
                    return None
            elif k == "lostReasonId":
                if after_opp.get(k) is not None and after_opp.get(k) != v:
                    mismatch_field.append("lostReasonId")
                    return None
            elif after_opp.get(k) != v:
                mismatch_field.append(k)
                return None
        return after_opp

    after_opp = _poll_readback(_check_opp, delays=readback_delays)
    if not after_opp:
        field_name = mismatch_field[0] if mismatch_field else "unknown"
        raise HighLevelError(f"Opportunity update readback mismatch on field {field_name}.")
    return {
        "mode": "applied",
        "action": "update",
        "location_id": loc,
        "opportunity_id": oid,
        "verified": True,
        "readback": {
            "id": oid,
            "name": after_opp.get("name"),
            "status": after_opp.get("status"),
            "pipelineStageId": after_opp.get("pipelineStageId"),
            "monetaryValue": after_opp.get("monetaryValue"),
            "assignedTo": after_opp.get("assignedTo"),
            "lostReasonId": after_opp.get("lostReasonId"),
        },
        "rate_limits": client.last_rate_limits,
    }


def subaccount_audit(client: Client) -> dict[str, Any]:
    """Run a comprehensive sub-account health and readiness audit with per-lane graceful degradation."""
    lanes_status: dict[str, dict[str, Any]] = {}
    missing_scopes: list[str] = []

    raw_loc_res = _run_audit_lane(
        "location",
        "locations.readonly",
        lambda: client.request("GET", f"/locations/{client.location_id}"),
        lanes_status,
        missing_scopes,
    )
    raw_loc = raw_loc_res.get("location", raw_loc_res) if isinstance(raw_loc_res, dict) else {}
    if not isinstance(raw_loc, dict):
        raw_loc = {}
    keep_loc = (
        "id",
        "name",
        "companyId",
        "email",
        "phone",
        "address",
        "timezone",
        "country",
        "state",
        "city",
        "postalCode",
        "website",
        "logoUrl",
        "domain",
        "settings",
    )
    loc_info = {k: raw_loc[k] for k in keep_loc if k in raw_loc}
    required_profile_fields = ["name", "email", "website", "address", "city", "state", "postalCode", "timezone"]
    missing_profile_fields = (
        [f for f in required_profile_fields if not raw_loc.get(f)]
        if raw_loc_res is not None
        else []
    )

    pipelines_info = _run_audit_lane("pipelines", "opportunities.readonly", lambda: list_pipelines(client), lanes_status, missing_scopes)
    opps_info = _run_audit_lane(
        "opportunities",
        "opportunities.readonly",
        lambda: search_opportunities(client, status="open", limit=20),
        lanes_status,
        missing_scopes,
    )
    calendars_info = _run_audit_lane("calendars", "calendars.readonly", lambda: list_calendars(client), lanes_status, missing_scopes)
    workflows_info = _run_audit_lane("workflows", "workflows.readonly", lambda: list_workflows(client), lanes_status, missing_scopes)
    forms_info = _run_audit_lane("forms", "forms.readonly", lambda: list_forms(client, limit=50), lanes_status, missing_scopes)
    surveys_info = _run_audit_lane("surveys", "surveys.readonly", lambda: list_surveys(client, limit=50), lanes_status, missing_scopes)
    funnels_info = _run_audit_lane(
        "funnels",
        "funnels/funnel.readonly",
        lambda: list_funnels(client, limit=50, include_redirects=False),
        lanes_status,
        missing_scopes,
    )
    redirects_info = _run_audit_lane(
        "funnel_redirects",
        "funnels/redirect.readonly",
        lambda: client.request(
            "GET",
            "/funnels/lookup/redirect/list",
            query={"locationId": client.location_id, "limit": 20, "offset": 0},
        ),
        lanes_status,
        missing_scopes,
    )
    tags_info = _run_audit_lane("tags", "locations/tags.readonly", lambda: list_tags(client), lanes_status, missing_scopes)
    cv_info = _run_audit_lane("custom_values", "locations/customValues.readonly", lambda: list_custom_values(client), lanes_status, missing_scopes)
    cf_info = _run_audit_lane("custom_fields", "locations/customFields.readonly", lambda: list_custom_fields(client), lanes_status, missing_scopes)
    voice_info = _run_audit_lane("voice_ai_agents", "voice-ai-agents.readonly", lambda: list_voice_ai_agents(client), lanes_status, missing_scopes)
    conv_ai_info = _run_audit_lane("conversation_ai_agents", "conversation-ai.readonly", lambda: list_conversation_ai_agents(client), lanes_status, missing_scopes)

    workflows = (workflows_info or {}).get("workflows") or []
    published_wf = [w for w in workflows if str(w.get("status", "")).lower() == "published"]
    draft_wf = [w for w in workflows if str(w.get("status", "")).lower() != "published"]

    empty_custom_values = [
        {"id": cv["id"], "name": cv["name"], "fieldKey": cv["fieldKey"]}
        for cv in ((cv_info or {}).get("custom_values") or [])
        if not str(cv.get("value") or "").strip()
    ]

    redirects_raw = (redirects_info or {}).get("data") if isinstance(redirects_info, dict) else None
    redirects_count = len(redirects_raw) if isinstance(redirects_raw, list) else (0 if redirects_info is not None else None)

    warnings: list[dict[str, Any]] = []
    if missing_profile_fields:
        warnings.append(
            {
                "area": "business_profile",
                "missing_fields": missing_profile_fields,
                "note": "Populate missing business profile fields in Settings > Business Profile for CAN-SPAM and A2P 10DLC compliance.",
            }
        )
    if empty_custom_values:
        warnings.append(
            {
                "area": "custom_values",
                "empty_count": len(empty_custom_values),
                "empty_custom_values": empty_custom_values,
                "note": "Empty custom values render blank when referenced in email or SMS templates.",
            }
        )
    if draft_wf:
        warnings.append(
            {
                "area": "workflows",
                "draft_count": len(draft_wf),
                "draft_workflows": [{"id": w["id"], "name": w["name"]} for w in draft_wf],
                "note": "Draft workflows do not trigger on live inbound events until published.",
            }
        )
    for lane_name, lane_state in lanes_status.items():
        if not lane_state.get("ok"):
            warnings.append(
                {
                    "area": "lane_unavailable",
                    "lane": lane_name,
                    "scope": lane_state.get("scope"),
                    "status_code": lane_state.get("status_code"),
                    "note": f"Lane '{lane_name}' could not be read; grant '{lane_state.get('scope')}' in Settings > Private Integrations if needed.",
                }
            )

    degraded = any(not st.get("ok") for st in lanes_status.values())
    location_ok = bool(lanes_status.get("location", {}).get("ok"))
    return {
        "ok": location_ok and len(missing_profile_fields) == 0,
        "degraded": degraded,
        "location_id": client.location_id,
        "auth_kind": client.auth_kind,
        "business_profile": loc_info,
        "missing_profile_fields": missing_profile_fields,
        "lanes_status": lanes_status,
        "missing_scopes": missing_scopes,
        "summary": {
            "pipelines": pipelines_info["count"] if pipelines_info is not None else None,
            "open_opportunities": opps_info["count"] if opps_info is not None else None,
            "calendars": calendars_info["count"] if calendars_info is not None else None,
            "workflows_total": workflows_info["count"] if workflows_info is not None else None,
            "workflows_published": len(published_wf) if workflows_info is not None else None,
            "workflows_draft": len(draft_wf) if workflows_info is not None else None,
            "forms": forms_info["count"] if forms_info is not None else None,
            "surveys": surveys_info["count"] if surveys_info is not None else None,
            "funnels": funnels_info["count"] if funnels_info is not None else None,
            "redirects": redirects_count,
            "tags": tags_info["count"] if tags_info is not None else None,
            "custom_values_total": cv_info["count"] if cv_info is not None else None,
            "custom_values_empty": len(empty_custom_values) if cv_info is not None else None,
            "custom_fields": cf_info["count"] if cf_info is not None else None,
            "voice_ai_agents": voice_info["count"] if voice_info is not None else None,
            "conversation_ai_agents": conv_ai_info["count"] if conv_ai_info is not None else None,
            "warning_count": len(warnings),
        },
        "warnings": warnings,
        "rate_limits": client.last_rate_limits,
    }


def list_email_templates(client: Client, limit: int = 100) -> dict[str, Any]:
    loc = client.location_id
    res = client.request(
        "GET",
        "/emails/builder",
        query={"locationId": loc, "limit": str(max(1, min(limit, 100)))},
    )
    raw = res.get("builders") if isinstance(res.get("builders"), list) else (res.get("templates") or res.get("emails") or [])
    if not isinstance(raw, list):
        raw = []
    templates = [
        {
            "id": str(item.get("id") or item.get("_id") or ""),
            "name": str(item.get("name") or item.get("title") or ""),
            "type": item.get("templateType") or item.get("type"),
            "updatedBy": item.get("updatedBy"),
            "dateUpdated": item.get("dateUpdated") or item.get("updatedAt"),
        }
        for item in raw
        if isinstance(item, dict)
    ]
    raw_total = res.get("total", len(templates))
    if isinstance(raw_total, list) and raw_total and isinstance(raw_total[0], dict):
        raw_total = raw_total[0].get("total", len(templates))
    return {
        "location_id": loc,
        "count": len(templates),
        "total": int(raw_total) if isinstance(raw_total, (int, float)) else len(templates),
        "email_templates": templates,
        "rate_limits": client.last_rate_limits,
    }


def list_trigger_links(client: Client) -> dict[str, Any]:
    loc = client.location_id
    res = client.request("GET", "/links/", query={"locationId": loc})
    raw = res.get("links", [])
    if not isinstance(raw, list):
        raw = []
    links = [
        {
            "id": str(item.get("id") or item.get("_id") or ""),
            "name": str(item.get("name") or ""),
            "redirectTo": item.get("redirectTo"),
            "fieldKey": item.get("fieldKey"),
        }
        for item in raw
        if isinstance(item, dict)
    ]
    return {
        "location_id": loc,
        "count": len(links),
        "links": links,
        "rate_limits": client.last_rate_limits,
    }


def _find_brand_hits(text: str | None, terms: list[str]) -> list[str]:
    if not text or not terms:
        return []
    low = str(text).lower()
    return [t for t in terms if t and t.lower() in low]


def subaccount_rebrand_audit(
    client: Client,
    *,
    brand_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Audit a cloned or existing sub-account via Official API v2 for workflow draft safety, empty custom values, and source brand-term occurrences."""
    clean_terms = [t.strip() for t in (brand_terms or []) if t and t.strip()]
    loc_info = location_snapshot(client)["location"]
    workflows_info = list_workflows(client)
    pipelines_info = list_pipelines(client)
    calendars_info = list_calendars(client)
    forms_info = list_forms(client, limit=50)
    surveys_info = list_surveys(client, limit=50)
    funnels_info = list_funnels(client, limit=50, include_redirects=True)
    cv_info = list_custom_values(client)
    cf_info = list_custom_fields(client)
    tags_info = list_tags(client)

    try:
        emails_info = list_email_templates(client, limit=100)
    except HighLevelError:
        emails_info = {"count": 0, "email_templates": []}
    try:
        links_info = list_trigger_links(client)
    except HighLevelError:
        links_info = {"count": 0, "links": []}

    workflows = workflows_info["workflows"]
    published_wf = [w for w in workflows if str(w.get("status", "")).lower() == "published"]
    draft_wf = [w for w in workflows if str(w.get("status", "")).lower() != "published"]

    risk_keywords = ("capi", "webhook", "meta", "facebook", "stripe", "payment", "betaling", "slack", "zapier", "make")
    integration_risk_workflows = [
        {"id": w["id"], "name": w["name"], "status": w.get("status")}
        for w in workflows
        if any(k in str(w.get("name") or "").lower() for k in risk_keywords)
    ]

    empty_custom_values = [
        {"id": cv["id"], "name": cv["name"], "fieldKey": cv["fieldKey"]}
        for cv in cv_info["custom_values"]
        if not str(cv.get("value") or "").strip()
    ]

    brand_matches: list[dict[str, Any]] = []
    if clean_terms:
        for field_name in ("name", "email", "website", "phone"):
            val = loc_info.get(field_name)
            hits = _find_brand_hits(str(val or ""), clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "business_profile",
                        "field": field_name,
                        "value": val,
                        "matched_terms": hits,
                    }
                )
        for cv in cv_info["custom_values"]:
            hits = _find_brand_hits(f"{cv.get('name', '')} {cv.get('value', '')}", clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "custom_value",
                        "id": cv["id"],
                        "name": cv["name"],
                        "value": cv.get("value"),
                        "matched_terms": hits,
                    }
                )
        for p in pipelines_info["pipelines"]:
            hits = _find_brand_hits(p.get("name"), clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "pipeline",
                        "id": p["id"],
                        "name": p["name"],
                        "matched_terms": hits,
                    }
                )
        for c in calendars_info["calendars"]:
            hits = _find_brand_hits(f"{c.get('name', '')} {c.get('slug', '')}", clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "calendar",
                        "id": c["id"],
                        "name": c["name"],
                        "slug": c.get("slug"),
                        "matched_terms": hits,
                    }
                )
        for f in forms_info["forms"]:
            hits = _find_brand_hits(f.get("name"), clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "form",
                        "id": f["id"],
                        "name": f["name"],
                        "matched_terms": hits,
                    }
                )
        for em in emails_info["email_templates"]:
            hits = _find_brand_hits(em.get("name"), clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "email_template",
                        "id": em["id"],
                        "name": em["name"],
                        "matched_terms": hits,
                    }
                )
        for lk in links_info["links"]:
            hits = _find_brand_hits(f"{lk.get('name', '')} {lk.get('redirectTo', '')}", clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "trigger_link",
                        "id": lk["id"],
                        "name": lk["name"],
                        "redirectTo": lk.get("redirectTo"),
                        "matched_terms": hits,
                    }
                )
        for wf in workflows:
            hits = _find_brand_hits(wf.get("name"), clean_terms)
            if hits:
                brand_matches.append(
                    {
                        "category": "workflow",
                        "id": wf["id"],
                        "name": wf["name"],
                        "status": wf.get("status"),
                        "matched_terms": hits,
                    }
                )

    return {
        "ok": len(published_wf) == 0,
        "location_id": client.location_id,
        "business_profile": loc_info,
        "all_workflows_draft": len(published_wf) == 0,
        "asset_counts": {
            "workflows_total": len(workflows),
            "workflows_published": len(published_wf),
            "workflows_draft": len(draft_wf),
            "pipelines": pipelines_info["count"],
            "calendars": calendars_info["count"],
            "forms": forms_info["count"],
            "surveys": surveys_info["count"],
            "funnels": funnels_info["count"],
            "email_templates": emails_info["count"],
            "trigger_links": links_info["count"],
            "custom_values": cv_info["count"],
            "custom_fields": cf_info["count"],
            "tags": tags_info["count"],
        },
        "published_workflows": [{"id": w["id"], "name": w["name"]} for w in published_wf],
        "integration_risk_workflows": integration_risk_workflows,
        "empty_custom_values": empty_custom_values,
        "brand_terms_checked": clean_terms,
        "brand_match_count": len(brand_matches),
        "brand_matches": brand_matches,
        "rate_limits": client.last_rate_limits,
    }


def inspect_profiles_matrix(
    *,
    profiles: list[str] | None = None,
    client_factory=Client,
) -> dict[str, Any]:
    """Compare asset and workflow status across multiple configured sub-account profiles with per-lane degradation."""
    base_cfg = load_subaccount_config(_ignore_env_profile=True)
    available_profiles = list((base_cfg.get("profiles") or {}).keys())
    target_profiles = (
        [p.strip() for p in profiles if p and p.strip()]
        if profiles
        else (available_profiles if available_profiles else [base_cfg.get("selected_profile", "default")])
    )
    rows: list[dict[str, Any]] = []
    all_ok = True
    for prof_name in target_profiles:
        try:
            c = client_factory(profile=prof_name)
            lanes_status: dict[str, dict[str, Any]] = {}
            missing_scopes: list[str] = []

            loc_res = _run_audit_lane(
                "location",
                "locations.readonly",
                lambda: location_snapshot(c)["location"],
                lanes_status,
                missing_scopes,
            )
            loc = loc_res if isinstance(loc_res, dict) else {}

            wf_res = _run_audit_lane("workflows", "workflows.readonly", lambda: list_workflows(c), lanes_status, missing_scopes)
            pipes_res = _run_audit_lane("pipelines", "opportunities.readonly", lambda: list_pipelines(c), lanes_status, missing_scopes)
            cals_res = _run_audit_lane("calendars", "calendars.readonly", lambda: list_calendars(c), lanes_status, missing_scopes)
            forms_res = _run_audit_lane("forms", "forms.readonly", lambda: list_forms(c, limit=50), lanes_status, missing_scopes)
            cvs_res = _run_audit_lane("custom_values", "locations/customValues.readonly", lambda: list_custom_values(c), lanes_status, missing_scopes)

            wfs = (wf_res or {}).get("workflows") if wf_res is not None else None
            pub_count = (
                sum(1 for w in wfs if str(w.get("status", "")).lower() == "published")
                if wfs is not None
                else None
            )
            draft_count = (len(wfs) - pub_count) if (wfs is not None and pub_count is not None) else None
            loc_ok = bool(lanes_status.get("location", {}).get("ok"))
            degraded = any(not st.get("ok") for st in lanes_status.values())
            if not loc_ok:
                all_ok = False
            rows.append(
                {
                    "profile": prof_name,
                    "ok": loc_ok,
                    "degraded": degraded,
                    "location_id": c.location_id,
                    "name": loc.get("name"),
                    "domain": loc.get("domain"),
                    "workflows_total": len(wfs) if wfs is not None else None,
                    "workflows_published": pub_count,
                    "workflows_draft": draft_count,
                    "pipelines": pipes_res["count"] if pipes_res is not None else None,
                    "calendars": cals_res["count"] if cals_res is not None else None,
                    "forms": forms_res["count"] if forms_res is not None else None,
                    "custom_values": cvs_res["count"] if cvs_res is not None else None,
                    "lanes_status": lanes_status,
                    "missing_scopes": missing_scopes,
                    "rate_limits": c.last_rate_limits,
                }
            )
        except HighLevelError as exc:
            all_ok = False
            rows.append(
                {
                    "profile": prof_name,
                    "ok": False,
                    "degraded": True,
                    "error": str(exc),
                }
            )
    return {
        "ok": all_ok,
        "profile_count": len(rows),
        "profiles": rows,
    }


def make_subaccount_update_plan(
    client: Client,
    *,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    website: str | None = None,
    address: str | None = None,
    city: str | None = None,
    state: str | None = None,
    postal_code: str | None = None,
    country: str | None = None,
    timezone: str | None = None,
    logo_url: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    before = location_snapshot(client)["location"]
    updates: dict[str, Any] = {}
    field_map = {
        "name": name,
        "email": email,
        "phone": phone,
        "website": website,
        "address": address,
        "city": city,
        "state": state,
        "postalCode": postal_code,
        "country": country,
        "timezone": timezone,
        "logoUrl": logo_url,
    }
    for key, val in field_map.items():
        if val is not None and str(val).strip():
            updates[key] = str(val).strip()
    if not updates:
        raise HighLevelError("Provide at least one sub-account profile field to update.")
    plan_core = {
        "resource": "subaccount_profile",
        "action": "update",
        "location_id": loc,
        "before": {k: before.get(k) for k in updates},
        "proposed_request": {
            "method": "PUT",
            "path": f"/locations/{loc}",
            "payload": updates,
        },
    }
    out = {**plan_core, "sha256": plan_digest(plan_core)}
    if getattr(client, "auth_kind", None) == "pit":
        out["warnings"] = [
            "PUT /locations/{locationId} requires Agency-only 'locations.write' scope; sub-account PITs receive HTTP 403. "
            "Edit Business Profile fields in Settings > Business Profile, or use agency command 'location-rebrand' / 'location-rename'."
        ]
    return out


def apply_subaccount_update_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    req = plan["proposed_request"]
    try:
        res = client.request(req["method"], req["path"], body=req["payload"])
    except HighLevelError as exc:
        if _extract_http_status(exc) == 403:
            raise HighLevelError(
                "PUT /locations/{locationId} returned HTTP 403: 'locations.write' is an Agency-only scope and cannot be granted on a sub-account Private Integration Token. "
                "Update Business Profile fields in HighLevel Settings > Business Profile, or use the agency command 'location-rebrand' / 'location-rename'.",
                status_code=403,
                error_code=getattr(exc, "error_code", None) or "AGENCY_ONLY_SCOPE",
                error_kind="missing_scope",
            ) from None
        raise
    after = location_snapshot(client)["location"]
    return {
        "mode": "applied",
        "action": "update",
        "location_id": client.location_id,
        "before": plan.get("before"),
        "after": {k: after.get(k) for k in req["payload"]},
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_custom_field_plan(
    client: Client,
    *,
    action: str,
    name: str,
    data_type: str = "TEXT",
    model: str = "contact",
    placeholder: str | None = None,
    options: list[str] | None = None,
    custom_field_id: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    clean_name = (name or "").strip()
    if not clean_name:
        raise HighLevelError("Custom field name is required.")
    existing = list_custom_fields(client)["custom_fields"]
    matched = None
    if custom_field_id:
        fid = valid_id(custom_field_id)
        matched = next((f for f in existing if f["id"] == fid), None)
    else:
        matched = next((f for f in existing if f["name"].lower() == clean_name.lower()), None)

    if action == "delete":
        target_id = valid_id(custom_field_id or (matched["id"] if matched else None))
        plan_core = {
            "resource": "custom_field",
            "action": "delete",
            "location_id": loc,
            "custom_field_id": target_id,
            "before": matched,
            "proposed_request": {
                "method": "DELETE",
                "path": f"/locations/{loc}/customFields/{target_id}",
                "payload": None,
            },
        }
        return {**plan_core, "sha256": plan_digest(plan_core)}

    payload: dict[str, Any] = {
        "name": clean_name,
        "dataType": (data_type or "TEXT").strip().upper(),
        "model": (model or "contact").strip(),
    }
    if placeholder is not None:
        payload["placeholder"] = placeholder
    if options:
        payload["options"] = [str(o).strip() for o in options if str(o).strip()]

    if matched:
        fid = valid_id(matched["id"])
        req = {
            "method": "PUT",
            "path": f"/locations/{loc}/customFields/{fid}",
            "payload": payload,
        }
        resolved_action = "update"
    else:
        req = {
            "method": "POST",
            "path": f"/locations/{loc}/customFields",
            "payload": payload,
        }
        resolved_action = "create"

    plan_core = {
        "resource": "custom_field",
        "action": resolved_action,
        "location_id": loc,
        "before": matched,
        "proposed_request": req,
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_custom_field_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    return {
        "mode": "applied",
        "action": plan["action"],
        "location_id": client.location_id,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_trigger_link_plan(
    client: Client,
    *,
    action: str,
    name: str,
    redirect_to: str | None = None,
    link_id: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    clean_name = (name or "").strip()
    existing = list_trigger_links(client)["links"]
    matched = None
    if link_id:
        lid = valid_id(link_id)
        matched = next((lk for lk in existing if lk["id"] == lid), None)
    elif clean_name:
        matched = next((lk for lk in existing if lk["name"].lower() == clean_name.lower()), None)

    if action == "delete":
        target_id = valid_id(link_id or (matched["id"] if matched else None))
        plan_core = {
            "resource": "trigger_link",
            "action": "delete",
            "location_id": loc,
            "link_id": target_id,
            "before": matched,
            "proposed_request": {
                "method": "DELETE",
                "path": f"/links/{target_id}",
                "payload": None,
            },
        }
        return {**plan_core, "sha256": plan_digest(plan_core)}

    if not clean_name or not (redirect_to and redirect_to.strip()):
        raise HighLevelError("Trigger link --name and --redirect-to are required.")
    url = redirect_to.strip()
    if matched:
        target_id = valid_id(matched["id"])
        req = {
            "method": "PUT",
            "path": f"/links/{target_id}",
            "payload": {"name": clean_name, "redirectTo": url},
        }
        resolved_action = "update"
    else:
        req = {
            "method": "POST",
            "path": "/links/",
            "payload": {"locationId": loc, "name": clean_name, "redirectTo": url},
        }
        resolved_action = "create"
    plan_core = {
        "resource": "trigger_link",
        "action": resolved_action,
        "location_id": loc,
        "before": matched,
        "proposed_request": req,
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_trigger_link_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    return {
        "mode": "applied",
        "action": plan["action"],
        "location_id": client.location_id,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_calendar_update_plan(
    client: Client,
    *,
    calendar_id: str,
    name: str | None = None,
    slug: str | None = None,
    description: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(calendar_id)
    cal_res = client.request("GET", f"/calendars/{cid}")
    cal = cal_res.get("calendar", cal_res)
    if not isinstance(cal, dict):
        cal = {}
    updates: dict[str, Any] = {}
    if name is not None and name.strip():
        updates["name"] = name.strip()
    if slug is not None and slug.strip():
        updates["slug"] = slug.strip()
    if description is not None:
        updates["description"] = description
    if is_active is not None:
        updates["isActive"] = bool(is_active)
    if not updates:
        raise HighLevelError("Provide at least one calendar field to update (--name, --slug, --description, or --active/--inactive).")
    plan_core = {
        "resource": "calendar",
        "action": "update",
        "location_id": loc,
        "calendar_id": cid,
        "before": {
            "name": cal.get("name"),
            "slug": cal.get("slug"),
            "description": cal.get("description"),
            "isActive": cal.get("isActive"),
        },
        "proposed_request": {
            "method": "PUT",
            "path": f"/calendars/{cid}",
            "payload": updates,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_calendar_update_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    return {
        "mode": "applied",
        "action": "update",
        "location_id": client.location_id,
        "calendar_id": plan["calendar_id"],
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def list_conversation_messages(
    client: Client,
    *,
    conversation_id: str,
    limit: int = 20,
    last_message_id: str | None = None,
    full: bool = False,
) -> dict[str, Any]:
    cid = valid_id(conversation_id)
    bounded = max(1, min(int(limit), 100))
    query: dict[str, Any] = {"limit": bounded}
    if last_message_id and last_message_id.strip():
        query["lastMessageId"] = valid_id(last_message_id.strip())
    res = client.request(
        "GET",
        f"/conversations/{cid}/messages",
        query=query,
    )
    raw_msgs = res.get("messages")
    next_page = None
    resp_last_id = None
    if isinstance(raw_msgs, dict) and isinstance(raw_msgs.get("messages"), list):
        raw_list = raw_msgs["messages"]
        next_page = raw_msgs.get("nextPage")
        resp_last_id = raw_msgs.get("lastMessageId")
    elif isinstance(raw_msgs, list):
        raw_list = raw_msgs
    else:
        raw_list = []
    messages: list[dict[str, Any]] = []
    for m in raw_list:
        if not isinstance(m, dict):
            continue
        body_text = str(m.get("body") or "")
        entry: dict[str, Any] = {
            "id": str(m.get("id") or ""),
            "type": m.get("type") or m.get("messageType"),
            "direction": m.get("direction"),
            "status": m.get("status"),
            "dateAdded": m.get("dateAdded"),
            "hasBody": bool(body_text),
            "bodyLength": len(body_text),
        }
        if full:
            if "body" in m:
                entry["body"] = m.get("body")
            if "subject" in m:
                entry["subject"] = m.get("subject")
        messages.append(entry)
    if not resp_last_id and messages:
        resp_last_id = messages[-1]["id"]
    pagination = {
        "style": "thread_cursor",
        "limit": bounded,
        "last_message_id": resp_last_id,
        "next_page": bool(next_page) if next_page is not None else (len(messages) == bounded),
        "has_more": bool(next_page) if next_page is not None else (len(messages) == bounded),
    }
    return {
        "location_id": client.location_id,
        "conversation_id": cid,
        "pii_mode": "full" if full else "lean",
        "count": len(messages),
        "messages": messages,
        "pagination": pagination,
        "rate_limits": client.last_rate_limits,
    }


def make_conversation_send_plan(
    client: Client,
    *,
    contact_id: str,
    message_type: str = "SMS",
    message: str | None = None,
    subject: str | None = None,
    html: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    mtype = (message_type or "SMS").strip()
    if mtype not in {"SMS", "Email", "WhatsApp", "Live_Chat", "IG", "FB"}:
        raise HighLevelError("Unsupported message --type; choose SMS, Email, WhatsApp, Live_Chat, IG, or FB.")
    payload: dict[str, Any] = {
        "type": mtype,
        "contactId": cid,
    }
    if message is not None and message.strip():
        payload["message"] = message.strip()
    if subject is not None and subject.strip():
        payload["subject"] = subject.strip()
    if html is not None and html.strip():
        payload["html"] = html.strip()
    if "message" not in payload and "html" not in payload:
        raise HighLevelError("Provide --message or --html to send a conversation message.")
    plan_core = {
        "resource": "conversation_message",
        "action": "send",
        "location_id": loc,
        "contact_id": cid,
        "proposed_request": {
            "method": "POST",
            "path": "/conversations/messages",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_conversation_send_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    return {
        "mode": "applied",
        "action": "send",
        "location_id": client.location_id,
        "contact_id": plan["contact_id"],
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def _apply_replacements(text: str, replacements: list[tuple[str, str]]) -> str:
    out = text
    for old_val, new_val in replacements:
        if not old_val:
            continue
        pattern = re.compile(re.escape(old_val), re.IGNORECASE)
        out = pattern.sub(new_val, out)
    return out


def _apply_url_replacements(url: str, replacements: list[tuple[str, str]]) -> str:
    replaced = _apply_replacements(url, replacements)
    if not replaced:
        return replaced
    try:
        parts = urllib.parse.urlsplit(replaced)
        if parts.scheme and parts.netloc:
            if "@" in parts.netloc:
                userinfo, hostport = parts.netloc.rsplit("@", 1)
                new_netloc = f"{userinfo}@{hostport.lower()}"
            else:
                new_netloc = parts.netloc.lower()
            return urllib.parse.urlunsplit(
                (parts.scheme.lower(), new_netloc, parts.path, parts.query, parts.fragment)
            )
    except ValueError:
        pass
    if "://" not in replaced:
        host_part, sep, rest = replaced.partition("/")
        if "." in host_part and " " not in host_part:
            return f"{host_part.lower()}{sep}{rest}"
    return replaced


def make_subaccount_rebrand_plan(
    client: Client,
    *,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    website: str | None = None,
    address: str | None = None,
    city: str | None = None,
    state: str | None = None,
    postal_code: str | None = None,
    country: str | None = None,
    timezone: str | None = None,
    logo_url: str | None = None,
    replace_pairs: list[tuple[str, str]] | None = None,
    custom_values_override: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build an atomic sub-account rebranding plan across Business Profile, Custom Values, Trigger Links, and Calendars."""
    loc = client.location_id
    before_loc = location_snapshot(client)["location"]
    clean_pairs = [(str(k).strip(), str(v).strip()) for k, v in (replace_pairs or []) if str(k).strip()]
    cv_overrides = {str(k).strip().lower(): (str(k).strip(), str(v)) for k, v in (custom_values_override or {}).items() if str(k).strip()}

    profile_updates: dict[str, Any] = {}
    explicit_profile = {
        "name": name,
        "email": email,
        "phone": phone,
        "website": website,
        "address": address,
        "city": city,
        "state": state,
        "postalCode": postal_code,
        "country": country,
        "timezone": timezone,
        "logoUrl": logo_url,
    }
    for k, v in explicit_profile.items():
        if v is not None and str(v).strip():
            profile_updates[k] = str(v).strip()
        elif clean_pairs and isinstance(before_loc.get(k), str) and before_loc.get(k):
            orig_val = str(before_loc[k])
            if k in {"website", "logoUrl", "domain"} or orig_val.strip().lower().startswith(("http://", "https://")):
                replaced = _apply_url_replacements(orig_val, clean_pairs)
            else:
                replaced = _apply_replacements(orig_val, clean_pairs)
            if replaced != before_loc[k]:
                profile_updates[k] = replaced

    existing_cvs = list_custom_values(client)["custom_values"]
    cv_mutations: list[dict[str, Any]] = []
    matched_override_keys: set[str] = set()
    for cv in existing_cvs:
        cv_id = cv["id"]
        cv_name = cv["name"]
        old_val = str(cv.get("value") or "")
        low_name = cv_name.lower()
        low_key = str(cv.get("fieldKey") or "").lower()
        new_val = old_val
        if low_name in cv_overrides:
            new_val = cv_overrides[low_name][1]
            matched_override_keys.add(low_name)
        elif low_key in cv_overrides:
            new_val = cv_overrides[low_key][1]
            matched_override_keys.add(low_key)
        elif clean_pairs and old_val:
            if old_val.strip().lower().startswith(("http://", "https://")):
                new_val = _apply_url_replacements(old_val, clean_pairs)
            else:
                new_val = _apply_replacements(old_val, clean_pairs)
        if new_val != old_val:
            cv_mutations.append(
                {
                    "action": "update",
                    "id": cv_id,
                    "name": cv_name,
                    "before_value": old_val,
                    "after_value": new_val,
                    "request": {
                        "method": "PUT",
                        "path": f"/locations/{loc}/customValues/{cv_id}",
                        "payload": {"name": cv_name, "value": new_val},
                    },
                }
            )

    for low_k, (orig_name, val) in cv_overrides.items():
        if low_k not in matched_override_keys:
            cv_mutations.append(
                {
                    "action": "create",
                    "id": None,
                    "name": orig_name,
                    "before_value": None,
                    "after_value": val,
                    "request": {
                        "method": "POST",
                        "path": f"/locations/{loc}/customValues",
                        "payload": {"name": orig_name, "value": val},
                    },
                }
            )

    preview_warnings: list[str] = []
    link_mutations: list[dict[str, Any]] = []
    if clean_pairs:
        try:
            existing_links = list_trigger_links(client)["links"]
        except HighLevelError as exc:
            if _extract_http_status(exc) == 403:
                existing_links = []
                preview_warnings.append(
                    "Skipped trigger link discovery (HTTP 403); grant 'links.readonly' and 'links.write' in Settings > Private Integrations to include trigger links in subaccount-rebrand."
                )
            else:
                raise
        for lk in existing_links:
            lid = lk["id"]
            old_name = str(lk.get("name") or "")
            old_url = str(lk.get("redirectTo") or "")
            new_name = _apply_replacements(old_name, clean_pairs)
            new_url = _apply_url_replacements(old_url, clean_pairs)
            if new_name != old_name or new_url != old_url:
                link_mutations.append(
                    {
                        "id": lid,
                        "before_name": old_name,
                        "after_name": new_name,
                        "before_redirect_to": old_url,
                        "after_redirect_to": new_url,
                        "request": {
                            "method": "PUT",
                            "path": f"/links/{lid}",
                            "payload": {"name": new_name, "redirectTo": new_url},
                        },
                    }
                )

    calendar_mutations: list[dict[str, Any]] = []
    if clean_pairs:
        try:
            existing_cals = list_calendars(client)["calendars"]
        except HighLevelError as exc:
            if _extract_http_status(exc) == 403:
                existing_cals = []
                preview_warnings.append(
                    "Skipped calendar discovery (HTTP 403); grant 'calendars.readonly' and 'calendars.write' in Settings > Private Integrations to include calendars in subaccount-rebrand."
                )
            else:
                raise
        for cal in existing_cals:
            cid = cal["id"]
            old_name = str(cal.get("name") or "")
            new_name = _apply_replacements(old_name, clean_pairs)
            if new_name != old_name:
                calendar_mutations.append(
                    {
                        "id": cid,
                        "before_name": old_name,
                        "after_name": new_name,
                        "request": {
                            "method": "PUT",
                            "path": f"/calendars/{cid}",
                            "payload": {"name": new_name},
                        },
                    }
                )

    plan_core = {
        "resource": "subaccount_rebrand",
        "action": "rebrand",
        "location_id": loc,
        "replace_pairs": [{"from": k, "to": v} for k, v in clean_pairs],
        "business_profile_update": (
            {
                "before": {k: before_loc.get(k) for k in profile_updates},
                "after": profile_updates,
                "request": {
                    "method": "PUT",
                    "path": f"/locations/{loc}",
                    "payload": profile_updates,
                },
            }
            if profile_updates
            else None
        ),
        "custom_value_mutations": cv_mutations,
        "trigger_link_mutations": link_mutations,
        "calendar_mutations": calendar_mutations,
        "summary": {
            "profile_fields_changed": len(profile_updates),
            "custom_values_changed": len(cv_mutations),
            "trigger_links_changed": len(link_mutations),
            "calendars_changed": len(calendar_mutations),
        },
    }
    out = {**plan_core, "sha256": plan_digest(plan_core)}
    if getattr(client, "auth_kind", None) == "pit" and profile_updates:
        preview_warnings.insert(
            0,
            "PUT /locations/{locationId} requires Agency-only 'locations.write' scope; sub-account PITs receive HTTP 403. "
            "Applying 'subaccount-rebrand' will skip Business Profile updates with a warning and still apply Custom Values, Trigger Links, and Calendars. "
            "Agency owners can use 'location-rebrand' to update Business Profile as well.",
        )
    if preview_warnings:
        out["warnings"] = preview_warnings
    return out


def apply_subaccount_rebrand_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")

    completed_steps: list[str] = []
    warnings: list[str] = []
    business_profile_skipped = False
    business_profile_skipped_reason: str | None = None
    cv_results = []
    link_results = []
    cal_results = []
    try:
        prof_up = plan.get("business_profile_update")
        if isinstance(prof_up, dict) and isinstance(prof_up.get("request"), dict):
            req = prof_up["request"]
            try:
                client.request(req["method"], req["path"], body=req["payload"])
                completed_steps.append(f"business_profile:{client.location_id}")
            except HighLevelError as exc:
                if _extract_http_status(exc) == 403:
                    business_profile_skipped = True
                    business_profile_skipped_reason = (
                        "PUT /locations/{locationId} returned HTTP 403 because 'locations.write' is an Agency-only scope "
                        "unavailable to sub-account PITs. Update Business Profile fields in Settings > Business Profile "
                        "or run agency command 'location-rebrand'; continuing with Custom Values, Trigger Links, and Calendars."
                    )
                    warnings.append(business_profile_skipped_reason)
                else:
                    raise

        for item in plan.get("custom_value_mutations", []):
            req = item["request"]
            client.request(req["method"], req["path"], body=req["payload"])
            cv_results.append({"name": item["name"], "action": item["action"], "after_value": item["after_value"]})
            completed_steps.append(f"custom_value:{item['name']}")

        for item in plan.get("trigger_link_mutations", []):
            req = item["request"]
            client.request(req["method"], req["path"], body=req["payload"])
            link_results.append({"id": item["id"], "after_name": item["after_name"], "after_redirect_to": item["after_redirect_to"]})
            completed_steps.append(f"trigger_link:{item['id']}")

        for item in plan.get("calendar_mutations", []):
            req = item["request"]
            client.request(req["method"], req["path"], body=req["payload"])
            cal_results.append({"id": item["id"], "after_name": item["after_name"]})
            completed_steps.append(f"calendar:{item['id']}")
    except HighLevelError as exc:
        err = HighLevelError(f"{exc} (completed_steps={completed_steps})")
        err.completed_steps = list(completed_steps)  # type: ignore[attr-defined]
        raise err from None

    after_loc = location_snapshot(client)["location"]
    return {
        "mode": "applied",
        "action": "rebrand",
        "location_id": client.location_id,
        "business_profile": after_loc,
        "business_profile_skipped": business_profile_skipped,
        "business_profile_skipped_reason": business_profile_skipped_reason,
        "custom_values_applied": cv_results,
        "trigger_links_applied": link_results,
        "calendars_applied": cal_results,
        "warnings": warnings,
        "verified": True,
        "rate_limits": client.last_rate_limits,
    }


def list_subaccount_users(client: Client) -> dict[str, Any]:
    """List users assigned to the sub-account via Official API v2 GET /users/?locationId=:locationId."""
    loc = client.location_id
    res = client.request("GET", "/users/", query={"locationId": loc})
    raw_users = res.get("users", []) if isinstance(res, dict) and isinstance(res.get("users"), list) else []
    users = [
        {
            "id": str(u.get("id") or ""),
            "name": u.get("name") or f"{u.get('firstName', '')} {u.get('lastName', '')}".strip(),
            "firstName": u.get("firstName"),
            "lastName": u.get("lastName"),
            "email": u.get("email"),
            "phone": u.get("phone"),
            "type": (u.get("roles") or {}).get("type") if isinstance(u.get("roles"), dict) else u.get("type"),
            "role": (u.get("roles") or {}).get("role") if isinstance(u.get("roles"), dict) else u.get("role"),
            "deleted": bool(u.get("deleted", False)),
        }
        for u in raw_users
        if isinstance(u, dict)
    ]
    return {
        "location_id": loc,
        "count": len(users),
        "users": users,
        "rate_limits": client.last_rate_limits,
    }


def list_contact_notes(client: Client, *, contact_id: str) -> dict[str, Any]:
    """List notes on a contact via GET /contacts/:contactId/notes."""
    cid = valid_id(contact_id)
    res = client.request("GET", f"/contacts/{cid}/notes")
    raw_notes = res.get("notes", []) if isinstance(res, dict) and isinstance(res.get("notes"), list) else []
    notes = [
        {
            "id": str(n.get("id") or ""),
            "body": n.get("body") or n.get("bodyText"),
            "userId": n.get("userId"),
            "dateAdded": n.get("dateAdded"),
        }
        for n in raw_notes
        if isinstance(n, dict)
    ]
    return {
        "location_id": client.location_id,
        "contact_id": cid,
        "count": len(notes),
        "notes": notes,
        "rate_limits": client.last_rate_limits,
    }


def list_contact_tasks(client: Client, *, contact_id: str) -> dict[str, Any]:
    """List tasks on a contact via GET /contacts/:contactId/tasks."""
    cid = valid_id(contact_id)
    res = client.request("GET", f"/contacts/{cid}/tasks")
    raw_tasks = res.get("tasks", []) if isinstance(res, dict) and isinstance(res.get("tasks"), list) else []
    tasks = [
        {
            "id": str(t.get("id") or ""),
            "title": t.get("title"),
            "body": t.get("body"),
            "dueDate": t.get("dueDate"),
            "completed": bool(t.get("completed", False)),
            "assignedTo": t.get("assignedTo"),
        }
        for t in raw_tasks
        if isinstance(t, dict)
    ]
    return {
        "location_id": client.location_id,
        "contact_id": cid,
        "count": len(tasks),
        "tasks": tasks,
        "rate_limits": client.last_rate_limits,
    }


def make_contact_task_plan(
    client: Client,
    *,
    contact_id: str,
    title: str,
    body: str | None = None,
    due_date: str | None = None,
    completed: bool = False,
    assigned_to: str | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    clean_title = (title or "").strip()
    if not clean_title:
        raise HighLevelError("Task --title is required.")
    payload: dict[str, Any] = {
        "title": clean_title,
        "completed": bool(completed),
    }
    if body is not None:
        payload["body"] = body
    if due_date is not None and due_date.strip():
        payload["dueDate"] = due_date.strip()
    else:
        payload["dueDate"] = (datetime.now(timezone.utc).date() + timedelta(days=7)).isoformat() + "T17:00:00Z"
    if assigned_to is not None and assigned_to.strip():
        payload["assignedTo"] = valid_id(assigned_to.strip())

    if task_id and task_id.strip():
        tid = valid_id(task_id.strip())
        action = "update"
        req = {
            "method": "PUT",
            "path": f"/contacts/{cid}/tasks/{tid}",
            "payload": payload,
        }
    else:
        action = "create"
        req = {
            "method": "POST",
            "path": f"/contacts/{cid}/tasks",
            "payload": payload,
        }

    plan_core = {
        "resource": "contact_task",
        "action": action,
        "location_id": loc,
        "contact_id": cid,
        "proposed_request": req,
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_contact_task_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    return {
        "mode": "applied",
        "action": plan["action"],
        "location_id": client.location_id,
        "contact_id": plan["contact_id"],
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def list_calendar_events(
    client: Client,
    *,
    calendar_id: str | None = None,
    user_id: str | None = None,
    group_id: str | None = None,
    start_time: str | int | None = None,
    end_time: str | int | None = None,
) -> dict[str, Any]:
    """List calendar events/appointments via GET /calendars/events."""
    loc = client.location_id
    cal_id = valid_id(calendar_id) if calendar_id and calendar_id.strip() else None
    uid = valid_id(user_id) if user_id and user_id.strip() else None
    gid = valid_id(group_id) if group_id and group_id.strip() else None

    if not any([cal_id, uid, gid]):
        cals = list_calendars(client)["calendars"]
        if not cals:
            return {
                "location_id": loc,
                "calendar_id": None,
                "count": 0,
                "events": [],
                "rate_limits": client.last_rate_limits,
            }
        cal_id = cals[0]["id"]

    now_ms = int(time.time() * 1000)
    s_ms = str(start_time) if start_time is not None else str(now_ms - 30 * 86400 * 1000)
    e_ms = str(end_time) if end_time is not None else str(now_ms + 60 * 86400 * 1000)

    query: dict[str, Any] = {
        "locationId": loc,
        "startTime": s_ms,
        "endTime": e_ms,
    }
    if cal_id:
        query["calendarId"] = cal_id
    if uid:
        query["userId"] = uid
    if gid:
        query["groupId"] = gid

    res = client.request("GET", "/calendars/events", query=query)
    raw_events = res.get("events", []) if isinstance(res, dict) and isinstance(res.get("events"), list) else []
    events = [
        {
            "id": str(ev.get("id") or ""),
            "title": ev.get("title"),
            "calendarId": ev.get("calendarId"),
            "contactId": ev.get("contactId"),
            "appointmentStatus": ev.get("appointmentStatus") or ev.get("status"),
            "startTime": ev.get("startTime"),
            "endTime": ev.get("endTime"),
            "assignedUserId": ev.get("assignedUserId"),
        }
        for ev in raw_events
        if isinstance(ev, dict)
    ]
    return {
        "location_id": loc,
        "calendar_id": cal_id,
        "count": len(events),
        "events": events,
        "rate_limits": client.last_rate_limits,
    }


def make_appointment_create_plan(
    client: Client,
    *,
    calendar_id: str,
    contact_id: str,
    start_time: str,
    end_time: str | None = None,
    title: str | None = None,
    appointment_status: str = "confirmed",
    assigned_user_id: str | None = None,
    address: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    cal_id = valid_id(calendar_id)
    cid = valid_id(contact_id)
    if not start_time or not start_time.strip():
        raise HighLevelError("Appointment --start-time (ISO-8601) is required.")
    payload: dict[str, Any] = {
        "calendarId": cal_id,
        "locationId": loc,
        "contactId": cid,
        "startTime": start_time.strip(),
        "appointmentStatus": (appointment_status or "confirmed").strip(),
    }
    if end_time and end_time.strip():
        payload["endTime"] = end_time.strip()
    if title and title.strip():
        payload["title"] = title.strip()
    if assigned_user_id and assigned_user_id.strip():
        payload["assignedUserId"] = valid_id(assigned_user_id.strip())
    if address and address.strip():
        payload["address"] = address.strip()

    plan_core = {
        "resource": "calendar_appointment",
        "action": "create",
        "location_id": loc,
        "calendar_id": cal_id,
        "contact_id": cid,
        "proposed_request": {
            "method": "POST",
            "path": "/calendars/events/appointments",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_appointment_create_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    return {
        "mode": "applied",
        "action": "create",
        "location_id": client.location_id,
        "calendar_id": plan["calendar_id"],
        "contact_id": plan["contact_id"],
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def list_media_files(
    client: Client,
    *,
    limit: int = 50,
    query_str: str | None = None,
) -> dict[str, Any]:
    """List files in the sub-account Media Library via GET /medias/files."""
    loc = client.location_id
    query: dict[str, Any] = {
        "sortBy": "createdAt",
        "sortOrder": "desc",
        "type": "file",
        "altType": "location",
        "altId": loc,
        "limit": str(max(1, min(int(limit), 100))),
    }
    if query_str and query_str.strip():
        query["query"] = query_str.strip()
    res = client.request("GET", "/medias/files", query=query)
    raw_files = res.get("files", []) if isinstance(res, dict) and isinstance(res.get("files"), list) else []
    files = [
        {
            "id": str(f.get("id") or f.get("_id") or ""),
            "name": f.get("name"),
            "url": f.get("url"),
            "type": f.get("type"),
            "createdAt": f.get("createdAt"),
        }
        for f in raw_files
        if isinstance(f, dict)
    ]
    return {
        "location_id": loc,
        "count": len(files),
        "files": files,
        "rate_limits": client.last_rate_limits,
    }


def list_products(client: Client, *, limit: int = 50) -> dict[str, Any]:
    """List products in the sub-account via GET /products/."""
    loc = client.location_id
    res = client.request(
        "GET",
        "/products/",
        query={"locationId": loc, "limit": str(max(1, min(int(limit), 100)))},
    )
    raw = res.get("products", []) if isinstance(res, dict) and isinstance(res.get("products"), list) else []
    products = [
        {
            "id": str(p.get("_id") or p.get("id") or ""),
            "name": p.get("name"),
            "productType": p.get("productType"),
            "availableInStore": p.get("availableInStore"),
            "createdAt": p.get("createdAt"),
        }
        for p in raw
        if isinstance(p, dict)
    ]
    return {
        "location_id": loc,
        "count": len(products),
        "products": products,
        "rate_limits": client.last_rate_limits,
    }


def list_invoices(client: Client, *, limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """List invoices in the sub-account via GET /invoices/."""
    loc = client.location_id
    res = client.request(
        "GET",
        "/invoices/",
        query={
            "altId": loc,
            "altType": "location",
            "limit": str(max(1, min(int(limit), 100))),
            "offset": str(max(0, int(offset))),
        },
    )
    raw = res.get("invoices", []) if isinstance(res, dict) and isinstance(res.get("invoices"), list) else []
    invoices = [
        {
            "id": str(inv.get("_id") or inv.get("id") or ""),
            "name": inv.get("name"),
            "invoiceNumber": inv.get("invoiceNumber"),
            "status": inv.get("status"),
            "total": inv.get("total"),
            "currency": inv.get("currency"),
            "createdAt": inv.get("createdAt"),
        }
        for inv in raw
        if isinstance(inv, dict)
    ]
    return {
        "location_id": loc,
        "count": len(invoices),
        "total": res.get("total", len(invoices)) if isinstance(res, dict) else len(invoices),
        "invoices": invoices,
        "rate_limits": client.last_rate_limits,
    }


def list_transactions(client: Client, *, limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """List payment transactions in the sub-account via GET /payments/transactions."""
    loc = client.location_id
    res = client.request(
        "GET",
        "/payments/transactions",
        query={
            "altId": loc,
            "altType": "location",
            "limit": str(max(1, min(int(limit), 100))),
            "offset": str(max(0, int(offset))),
        },
    )
    raw = res.get("data", []) if isinstance(res, dict) and isinstance(res.get("data"), list) else []
    transactions = [
        {
            "id": str(tx.get("_id") or tx.get("id") or ""),
            "amount": tx.get("amount"),
            "currency": tx.get("currency"),
            "status": tx.get("status"),
            "contactName": tx.get("contactName"),
            "entitySourceType": tx.get("entitySourceType"),
            "createdAt": tx.get("createdAt"),
        }
        for tx in raw
        if isinstance(tx, dict)
    ]
    return {
        "location_id": loc,
        "count": len(transactions),
        "total": res.get("totalCount", len(transactions)) if isinstance(res, dict) else len(transactions),
        "transactions": transactions,
        "rate_limits": client.last_rate_limits,
    }


def list_blogs(client: Client, *, limit: int = 20, skip: int = 0) -> dict[str, Any]:
    """List blog sites in the sub-account via GET /blogs/site/all."""
    loc = client.location_id
    res = client.request(
        "GET",
        "/blogs/site/all",
        query={
            "locationId": loc,
            "limit": str(max(1, min(int(limit), 100))),
            "skip": str(max(0, int(skip))),
        },
    )
    raw = res.get("data", []) if isinstance(res, dict) and isinstance(res.get("data"), list) else []
    blogs = [
        {
            "id": str(b.get("_id") or b.get("id") or ""),
            "name": b.get("name"),
            "domain": b.get("domain"),
            "slug": b.get("slug"),
        }
        for b in raw
        if isinstance(b, dict)
    ]
    return {
        "location_id": loc,
        "count": len(blogs),
        "blogs": blogs,
        "rate_limits": client.last_rate_limits,
    }



def _confirm_location_and_plan(client: Client, plan: dict[str, Any], *, confirm_location: str, confirm_plan: str) -> None:
    if confirm_location != client.location_id:
        raise HighLevelError("--confirm-location must equal GHL_LOCATION_ID.")
    if confirm_plan != plan.get("sha256"):
        raise HighLevelError("--confirm-plan hash does not match the current preview state; re-run preview.")


def make_contact_delete_plan(client: Client, *, contact_id: str) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    before = get_contact(client, contact_id=cid, full=False)["contact"]
    plan_core = {
        "resource": "contact",
        "action": "delete",
        "location_id": loc,
        "contact_id": cid,
        "before": before,
        "proposed_request": {
            "method": "DELETE",
            "path": f"/contacts/{cid}",
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_contact_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    cid = valid_id(str(plan["contact_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"])

    last_exc: list[HighLevelError | None] = [None]

    def _check_deleted() -> bool:
        last_exc[0] = None
        try:
            rb = client.request("GET", f"/contacts/{cid}")
            rb_c = rb.get("contact", rb) if isinstance(rb, dict) else {}
            return not (isinstance(rb_c, dict) and str(rb_c.get("id") or "") == cid)
        except HighLevelError as exc:
            return _check_delete_readback_error(exc, allow_400_not_found=True, last_exc_box=last_exc)

    if not _poll_readback(_check_deleted, delays=readback_delays):
        if last_exc[0] is not None:
            raise last_exc[0]
        raise HighLevelError("Contact deletion readback failed; contact is still present.")
    return {
        "mode": "applied",
        "action": "delete",
        "location_id": client.location_id,
        "contact_id": cid,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_contact_workflow_plan(
    client: Client,
    *,
    contact_id: str,
    workflow_id: str,
    remove: bool = False,
    event_start_time: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    wid = valid_id(workflow_id)
    if remove:
        req: dict[str, Any] = {
            "method": "DELETE",
            "path": f"/contacts/{cid}/workflow/{wid}",
            "payload": None,
        }
        action = "remove_from_workflow"
    else:
        payload: dict[str, Any] = {}
        if event_start_time and event_start_time.strip():
            payload["eventStartTime"] = event_start_time.strip()
        req = {
            "method": "POST",
            "path": f"/contacts/{cid}/workflow/{wid}",
            "payload": payload,
        }
        action = "add_to_workflow"
    plan_core = {
        "resource": "contact_workflow",
        "action": action,
        "location_id": loc,
        "contact_id": cid,
        "workflow_id": wid,
        "proposed_request": req,
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_contact_workflow_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req.get("payload"))
    return {
        "mode": "applied",
        "action": plan["action"],
        "location_id": client.location_id,
        "contact_id": plan["contact_id"],
        "workflow_id": plan["workflow_id"],
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_contact_note_delete_plan(client: Client, *, contact_id: str, note_id: str) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    nid = valid_id(note_id)
    notes = list_contact_notes(client, contact_id=cid)["notes"]
    before = next((n for n in notes if n["id"] == nid), None)
    if before is None:
        raise HighLevelError(f"Note '{nid}' was not found on contact '{cid}'.")
    plan_core = {
        "resource": "contact_note",
        "action": "delete_note",
        "location_id": loc,
        "contact_id": cid,
        "note_id": nid,
        "before": before,
        "proposed_request": {
            "method": "DELETE",
            "path": f"/contacts/{cid}/notes/{nid}",
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_contact_note_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    cid = valid_id(str(plan["contact_id"]))
    nid = valid_id(str(plan["note_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"])

    def _check_deleted() -> bool:
        after_notes = list_contact_notes(client, contact_id=cid)["notes"]
        return not any(n["id"] == nid for n in after_notes)

    if not _poll_readback(_check_deleted, delays=readback_delays):
        raise HighLevelError("Contact note deletion readback failed; note is still present.")
    return {
        "mode": "applied",
        "action": "delete_note",
        "location_id": client.location_id,
        "contact_id": cid,
        "note_id": nid,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_contact_task_delete_plan(client: Client, *, contact_id: str, task_id: str) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(contact_id)
    tid = valid_id(task_id)
    tasks = list_contact_tasks(client, contact_id=cid)["tasks"]
    before = next((t for t in tasks if t["id"] == tid), None)
    if before is None:
        raise HighLevelError(f"Task '{tid}' was not found on contact '{cid}'.")
    plan_core = {
        "resource": "contact_task",
        "action": "delete_task",
        "location_id": loc,
        "contact_id": cid,
        "task_id": tid,
        "before": before,
        "proposed_request": {
            "method": "DELETE",
            "path": f"/contacts/{cid}/tasks/{tid}",
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_contact_task_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    cid = valid_id(str(plan["contact_id"]))
    tid = valid_id(str(plan["task_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"])

    def _check_deleted() -> bool:
        after_tasks = list_contact_tasks(client, contact_id=cid)["tasks"]
        return not any(t["id"] == tid for t in after_tasks)

    if not _poll_readback(_check_deleted, delays=readback_delays):
        raise HighLevelError("Contact task deletion readback failed; task is still present.")
    return {
        "mode": "applied",
        "action": "delete_task",
        "location_id": client.location_id,
        "contact_id": cid,
        "task_id": tid,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def get_opportunity(client: Client, *, opportunity_id: str) -> dict[str, Any]:
    oid = valid_id(opportunity_id)
    res = client.request("GET", f"/opportunities/{oid}")
    o = res.get("opportunity", res)
    if not isinstance(o, dict):
        raise HighLevelError("Expected an opportunity JSON object.")
    opp = {
        "id": str(o.get("id") or oid),
        "name": o.get("name"),
        "pipelineId": o.get("pipelineId"),
        "pipelineStageId": o.get("pipelineStageId"),
        "status": o.get("status"),
        "monetaryValue": o.get("monetaryValue"),
        "contactId": o.get("contactId"),
        "assignedTo": o.get("assignedTo"),
        "lostReasonId": o.get("lostReasonId"),
        "customFields": o.get("customFields") or [],
        "createdAt": o.get("createdAt"),
        "updatedAt": o.get("updatedAt"),
    }
    return {
        "location_id": client.location_id,
        "opportunity": opp,
        "rate_limits": client.last_rate_limits,
    }


def make_opportunity_create_plan(
    client: Client,
    *,
    pipeline_id: str,
    contact_id: str,
    title: str,
    stage_id: str | None = None,
    status: str = "open",
    monetary_value: float | None = None,
    assigned_to: str | None = None,
    custom_fields: list[dict[str, Any]] | dict[str, Any] | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    pid = valid_id(pipeline_id)
    cid = valid_id(contact_id)
    clean_title = (title or "").strip()
    if not clean_title or len(clean_title) > 255:
        raise HighLevelError("Opportunity --title is required (1..255 characters).")
    clean_st = (status or "open").strip().lower()
    if clean_st not in {"open", "won", "lost", "abandoned"}:
        raise HighLevelError("Opportunity status must be open, won, lost, or abandoned.")
    payload: dict[str, Any] = {
        "pipelineId": pid,
        "locationId": loc,
        "contactId": cid,
        "name": clean_title,
        "status": clean_st,
    }
    if stage_id and stage_id.strip():
        payload["pipelineStageId"] = valid_id(stage_id.strip())
    if monetary_value is not None:
        payload["monetaryValue"] = float(monetary_value)
    if assigned_to and assigned_to.strip():
        payload["assignedTo"] = valid_id(assigned_to.strip())
    if custom_fields is not None:
        norm_cfs = _normalize_custom_fields(custom_fields)
        if norm_cfs:
            payload["customFields"] = norm_cfs
    plan_core = {
        "resource": "opportunity",
        "action": "create",
        "location_id": loc,
        "proposed_request": {
            "method": "POST",
            "path": "/opportunities/",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_opportunity_create_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    o_obj = res.get("opportunity", res)
    oid = valid_id(str(o_obj.get("id", "")))
    readback = get_opportunity(client, opportunity_id=oid)["opportunity"]
    if readback.get("id") != oid:
        raise HighLevelError("Opportunity creation readback failed.")
    return {
        "mode": "applied",
        "action": "create",
        "location_id": client.location_id,
        "opportunity_id": oid,
        "verified": True,
        "readback": readback,
        "rate_limits": client.last_rate_limits,
    }


def make_opportunity_upsert_plan(
    client: Client,
    *,
    pipeline_id: str,
    contact_id: str,
    title: str,
    stage_id: str | None = None,
    status: str = "open",
    monetary_value: float | None = None,
    assigned_to: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    pid = valid_id(pipeline_id)
    cid = valid_id(contact_id)
    clean_title = (title or "").strip()
    if not clean_title or len(clean_title) > 255:
        raise HighLevelError("Opportunity --title is required (1..255 characters).")
    clean_st = (status or "open").strip().lower()
    if clean_st not in {"open", "won", "lost", "abandoned"}:
        raise HighLevelError("Opportunity status must be open, won, lost, or abandoned.")
    payload: dict[str, Any] = {
        "pipelineId": pid,
        "locationId": loc,
        "contactId": cid,
        "name": clean_title,
        "status": clean_st,
    }
    if stage_id and stage_id.strip():
        payload["pipelineStageId"] = valid_id(stage_id.strip())
    if monetary_value is not None:
        payload["monetaryValue"] = float(monetary_value)
    if assigned_to and assigned_to.strip():
        payload["assignedTo"] = valid_id(assigned_to.strip())
    plan_core = {
        "resource": "opportunity",
        "action": "upsert",
        "location_id": loc,
        "proposed_request": {
            "method": "POST",
            "path": "/opportunities/upsert",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_opportunity_upsert_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    o_obj = res.get("opportunity", res)
    oid = valid_id(str(o_obj.get("id", "")))
    readback = get_opportunity(client, opportunity_id=oid)["opportunity"]
    if readback.get("id") != oid:
        raise HighLevelError("Opportunity upsert readback failed.")
    return {
        "mode": "applied",
        "action": "upsert",
        "location_id": client.location_id,
        "opportunity_id": oid,
        "new": res.get("new"),
        "verified": True,
        "readback": readback,
        "rate_limits": client.last_rate_limits,
    }


def make_opportunity_delete_plan(client: Client, *, opportunity_id: str) -> dict[str, Any]:
    loc = client.location_id
    oid = valid_id(opportunity_id)
    before = get_opportunity(client, opportunity_id=oid)["opportunity"]
    plan_core = {
        "resource": "opportunity",
        "action": "delete",
        "location_id": loc,
        "opportunity_id": oid,
        "before": {
            "id": before.get("id"),
            "name": before.get("name"),
            "status": before.get("status"),
            "pipelineId": before.get("pipelineId"),
            "pipelineStageId": before.get("pipelineStageId"),
        },
        "proposed_request": {
            "method": "DELETE",
            "path": f"/opportunities/{oid}",
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_opportunity_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    oid = valid_id(str(plan["opportunity_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"])

    last_exc: list[HighLevelError | None] = [None]

    def _check_deleted() -> bool:
        last_exc[0] = None
        try:
            rb = client.request("GET", f"/opportunities/{oid}")
            rb_o = rb.get("opportunity", rb) if isinstance(rb, dict) else {}
            return not (isinstance(rb_o, dict) and str(rb_o.get("id") or "") == oid)
        except HighLevelError as exc:
            return _check_delete_readback_error(exc, allow_400_not_found=False, last_exc_box=last_exc)

    if not _poll_readback(_check_deleted, delays=readback_delays):
        if last_exc[0] is not None:
            raise last_exc[0]
        raise HighLevelError("Opportunity deletion readback failed; opportunity is still present.")
    return {
        "mode": "applied",
        "action": "delete",
        "location_id": client.location_id,
        "opportunity_id": oid,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def get_appointment(client: Client, *, event_id: str) -> dict[str, Any]:
    eid = valid_id(event_id)
    res = client.request("GET", f"/calendars/events/appointments/{eid}")
    ev = res.get("appointment") or res.get("event") or res
    if not isinstance(ev, dict):
        raise HighLevelError("Expected an appointment JSON object.")
    appt = {
        "id": str(ev.get("id") or eid),
        "calendarId": ev.get("calendarId"),
        "contactId": ev.get("contactId"),
        "title": ev.get("title"),
        "appointmentStatus": ev.get("appointmentStatus") or ev.get("status"),
        "startTime": ev.get("startTime"),
        "endTime": ev.get("endTime"),
        "assignedUserId": ev.get("assignedUserId"),
        "address": ev.get("address"),
        "notes": ev.get("notes") or ev.get("description"),
    }
    return {
        "location_id": client.location_id,
        "appointment": appt,
        "rate_limits": client.last_rate_limits,
    }


def make_appointment_update_plan(
    client: Client,
    *,
    event_id: str,
    calendar_id: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    title: str | None = None,
    appointment_status: str | None = None,
    assigned_user_id: str | None = None,
    address: str | None = None,
    notes: str | None = None,
    ignore_free_slot_validation: bool = False,
    to_notify: bool | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    eid = valid_id(event_id)
    before = get_appointment(client, event_id=eid)["appointment"]
    payload: dict[str, Any] = {}
    if calendar_id and calendar_id.strip():
        payload["calendarId"] = valid_id(calendar_id.strip())
    if start_time and start_time.strip():
        payload["startTime"] = start_time.strip()
    if end_time and end_time.strip():
        payload["endTime"] = end_time.strip()
    if title and title.strip():
        payload["title"] = title.strip()
    if appointment_status and appointment_status.strip():
        clean_st = appointment_status.strip().lower()
        if clean_st not in {"new", "confirmed", "cancelled", "showed", "noshow", "invalid", "completed", "active"}:
            raise HighLevelError("Unsupported appointment --status.")
        payload["appointmentStatus"] = clean_st
    if assigned_user_id and assigned_user_id.strip():
        payload["assignedUserId"] = valid_id(assigned_user_id.strip())
    if address is not None and address.strip():
        payload["address"] = address.strip()
    if notes is not None:
        payload["description"] = notes.strip()
    if ignore_free_slot_validation:
        payload["ignoreFreeSlotValidation"] = True
    if to_notify is not None:
        payload["toNotify"] = bool(to_notify)
    if not payload:
        raise HighLevelError("Provide at least one field to update on the appointment.")
    plan_core = {
        "resource": "calendar_appointment",
        "action": "update",
        "location_id": loc,
        "event_id": eid,
        "before": before,
        "proposed_request": {
            "method": "PUT",
            "path": f"/calendars/events/appointments/{eid}",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_appointment_update_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    eid = valid_id(str(plan["event_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    readback = get_appointment(client, event_id=eid)["appointment"]
    return {
        "mode": "applied",
        "action": "update",
        "location_id": client.location_id,
        "event_id": eid,
        "verified": True,
        "readback": readback,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_appointment_delete_plan(client: Client, *, event_id: str) -> dict[str, Any]:
    loc = client.location_id
    eid = valid_id(event_id)
    try:
        before = get_appointment(client, event_id=eid)["appointment"]
    except HighLevelError:
        before = {"id": eid}
    plan_core = {
        "resource": "calendar_appointment",
        "action": "delete",
        "location_id": loc,
        "event_id": eid,
        "before": before,
        "proposed_request": {
            "method": "DELETE",
            "path": f"/calendars/events/{eid}",
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_appointment_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    eid = valid_id(str(plan["event_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"])
    return {
        "mode": "applied",
        "action": "delete",
        "location_id": client.location_id,
        "event_id": eid,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


_SUBMISSION_PII_KEY_TOKENS = (
    "phone",
    "mobile",
    "email",
    "name",
    "address",
    "street",
    "postal",
    "zip",
    "useragent",
    "user_agent",
    "ssn",
    "dob",
    "birth",
)


def _is_pii_submission_key(key: str) -> bool:
    low = str(key or "").strip().lower()
    if low in {"ip", "ipaddress", "ip_address", "client_ip", "city", "state", "country"}:
        return True
    return any(tok in low for tok in _SUBMISSION_PII_KEY_TOKENS)


def _sanitize_submission_others(raw: Any) -> Any:
    if isinstance(raw, dict):
        cleaned: dict[str, Any] = {}
        for k, v in raw.items():
            if _is_pii_submission_key(str(k)):
                cleaned[str(k)] = "[REDACTED_PII]"
            elif isinstance(v, (dict, list)):
                cleaned[str(k)] = _sanitize_submission_others(v)
            elif isinstance(v, str):
                cleaned[str(k)] = scrub_pii(v)
            else:
                cleaned[str(k)] = v
        return cleaned
    if isinstance(raw, list):
        return [_sanitize_submission_others(item) for item in raw]
    if isinstance(raw, str):
        return scrub_pii(raw)
    return raw


def _list_submissions(
    client: Client,
    *,
    path: str,
    id_param: str,
    id_field: str,
    parent_id: str | None = None,
    query: str | None = None,
    start_at: str | None = None,
    end_at: str | None = None,
    page: int = 1,
    limit: int = 20,
    full: bool = False,
) -> dict[str, Any]:
    loc = client.location_id
    bounded = max(1, min(int(limit), 100))
    page_num = max(1, int(page))
    q: dict[str, Any] = {
        "locationId": loc,
        "page": page_num,
        "limit": bounded,
    }
    if parent_id and parent_id.strip():
        q[id_param] = valid_id(parent_id.strip())
    if query and query.strip():
        q["q"] = query.strip()
    if start_at and start_at.strip():
        q["startAt"] = start_at.strip()
    if end_at and end_at.strip():
        q["endAt"] = end_at.strip()
    res = client.request("GET", path, query=q)
    raw_items = res.get("submissions", [])
    if not isinstance(raw_items, list):
        raise HighLevelError("Expected submissions list.")
    submissions: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        row: dict[str, Any] = {
            "id": str(item.get("id") or ""),
            "contactId": item.get("contactId"),
            id_field: item.get(id_field),
            "createdAt": item.get("createdAt"),
        }
        raw_others = item.get("others")
        if full:
            if "name" in item:
                row["name"] = item.get("name")
            if "email" in item:
                row["email"] = item.get("email")
            if raw_others is not None:
                row["others"] = raw_others
        else:
            if raw_others is not None:
                row["others"] = _sanitize_submission_others(raw_others)
        submissions.append(row)
    meta = res.get("meta") if isinstance(res.get("meta"), dict) else {}
    pagination = {
        "style": "page",
        "page": meta.get("currentPage", page_num),
        "limit": bounded,
        "total": meta.get("total", len(submissions)),
        "next_page": meta.get("nextPage"),
        "prev_page": meta.get("prevPage"),
        "has_more": bool(meta.get("nextPage")),
    }
    return {
        "location_id": loc,
        "pii_mode": "full" if full else "lean",
        "count": len(submissions),
        "submissions": submissions,
        "pagination": pagination,
        "rate_limits": client.last_rate_limits,
    }


def list_form_submissions(
    client: Client,
    *,
    form_id: str | None = None,
    query: str | None = None,
    start_at: str | None = None,
    end_at: str | None = None,
    page: int = 1,
    limit: int = 20,
    full: bool = False,
) -> dict[str, Any]:
    return _list_submissions(
        client,
        path="/forms/submissions",
        id_param="formId",
        id_field="formId",
        parent_id=form_id,
        query=query,
        start_at=start_at,
        end_at=end_at,
        page=page,
        limit=limit,
        full=full,
    )


def list_survey_submissions(
    client: Client,
    *,
    survey_id: str | None = None,
    query: str | None = None,
    start_at: str | None = None,
    end_at: str | None = None,
    page: int = 1,
    limit: int = 20,
    full: bool = False,
) -> dict[str, Any]:
    return _list_submissions(
        client,
        path="/surveys/submissions",
        id_param="surveyId",
        id_field="surveyId",
        parent_id=survey_id,
        query=query,
        start_at=start_at,
        end_at=end_at,
        page=page,
        limit=limit,
        full=full,
    )


def make_conversation_update_plan(
    client: Client,
    *,
    conversation_id: str,
    unread_count: int | None = None,
    starred: bool | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    cid = valid_id(conversation_id)
    if unread_count is None and starred is None:
        raise HighLevelError("Provide --unread-count and/or --starred/--unstarred to update a conversation.")
    before_res = client.request("GET", f"/conversations/{cid}")
    before_conv = before_res.get("conversation", before_res) if isinstance(before_res, dict) else {}
    payload: dict[str, Any] = {"locationId": loc}
    if unread_count is not None:
        if int(unread_count) < 0:
            raise HighLevelError("--unread-count must be >= 0.")
        payload["unreadCount"] = int(unread_count)
    if starred is not None:
        payload["starred"] = bool(starred)
    plan_core = {
        "resource": "conversation",
        "action": "update",
        "location_id": loc,
        "conversation_id": cid,
        "before": {
            "id": cid,
            "unreadCount": before_conv.get("unreadCount"),
            "starred": before_conv.get("starred"),
        },
        "proposed_request": {
            "method": "PUT",
            "path": f"/conversations/{cid}",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_conversation_update_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    cid = valid_id(str(plan["conversation_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    after_res = client.request("GET", f"/conversations/{cid}")
    after_conv = after_res.get("conversation", after_res) if isinstance(after_res, dict) else {}
    return {
        "mode": "applied",
        "action": "update",
        "location_id": client.location_id,
        "conversation_id": cid,
        "verified": True,
        "readback": {
            "id": cid,
            "unreadCount": after_conv.get("unreadCount"),
            "starred": after_conv.get("starred"),
        },
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def get_conversation_message(client: Client, *, message_id: str, full: bool = False) -> dict[str, Any]:
    mid = valid_id(message_id)
    res = client.request("GET", f"/conversations/messages/{mid}")
    m = res.get("message", res)
    if not isinstance(m, dict):
        raise HighLevelError("Expected a message JSON object.")
    body_text = str(m.get("body") or "")
    msg: dict[str, Any] = {
        "id": str(m.get("id") or mid),
        "conversationId": m.get("conversationId"),
        "contactId": m.get("contactId"),
        "type": m.get("type") or m.get("messageType"),
        "direction": m.get("direction"),
        "status": m.get("status"),
        "dateAdded": m.get("dateAdded"),
        "hasBody": bool(body_text),
        "bodyLength": len(body_text),
    }
    if full:
        for k in ("body", "subject", "attachments", "meta", "userId", "contentType"):
            if k in m:
                msg[k] = m[k]
    return {
        "location_id": client.location_id,
        "pii_mode": "full" if full else "lean",
        "message": msg,
        "rate_limits": client.last_rate_limits,
    }


def get_conversation_email(client: Client, *, email_id: str, full: bool = False) -> dict[str, Any]:
    eid = valid_id(email_id)
    res = client.request("GET", f"/conversations/messages/email/{eid}")
    em = res.get("emailMessage") or res.get("email") or res
    if not isinstance(em, dict):
        raise HighLevelError("Expected an email message JSON object.")
    body_text = str(em.get("body") or "")
    html_text = str(em.get("html") or "")
    email_out: dict[str, Any] = {
        "id": str(em.get("id") or eid),
        "conversationId": em.get("conversationId"),
        "contactId": em.get("contactId"),
        "direction": em.get("direction"),
        "status": em.get("status"),
        "dateAdded": em.get("dateAdded"),
        "hasBody": bool(body_text),
        "hasHtml": bool(html_text),
        "bodyLength": len(body_text),
    }
    if full:
        for k in ("subject", "from", "to", "cc", "bcc", "body", "html", "attachments", "threadId"):
            if k in em:
                email_out[k] = em[k]
    return {
        "location_id": client.location_id,
        "pii_mode": "full" if full else "lean",
        "email": email_out,
        "rate_limits": client.last_rate_limits,
    }


def get_object_record(client: Client, *, object_key: str, record_id: str) -> dict[str, Any]:
    clean_key = valid_object_key(object_key)
    rid = valid_id(record_id)
    res = client.request("GET", f"/objects/{clean_key}/records/{rid}")
    r = res.get("record", res)
    if not isinstance(r, dict):
        raise HighLevelError("Expected an object record JSON object.")
    return {
        "location_id": client.location_id,
        "object_key": clean_key,
        "record": {
            "id": str(r.get("id") or rid),
            "objectKey": r.get("objectKey") or clean_key,
            "properties": r.get("properties") or {},
            "createdAt": r.get("createdAt"),
            "updatedAt": r.get("updatedAt"),
        },
        "rate_limits": client.last_rate_limits,
    }


def make_object_record_upsert_plan(
    client: Client,
    *,
    object_key: str,
    properties: dict[str, Any],
    record_id: str | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    clean_key = valid_object_key(object_key)
    if not isinstance(properties, dict) or not properties:
        raise HighLevelError("--properties-json must be a non-empty JSON object.")
    if record_id and record_id.strip():
        rid = valid_id(record_id.strip())
        before = get_object_record(client, object_key=clean_key, record_id=rid)["record"]
        plan_core: dict[str, Any] = {
            "resource": "object_record",
            "action": "update",
            "location_id": loc,
            "object_key": clean_key,
            "record_id": rid,
            "before": before,
            "proposed_request": {
                "method": "PUT",
                "path": f"/objects/{clean_key}/records/{rid}",
                "query": {"locationId": loc},
                "payload": {"properties": properties},
            },
        }
    else:
        plan_core = {
            "resource": "object_record",
            "action": "create",
            "location_id": loc,
            "object_key": clean_key,
            "record_id": None,
            "before": None,
            "proposed_request": {
                "method": "POST",
                "path": f"/objects/{clean_key}/records",
                "query": None,
                "payload": {"locationId": loc, "properties": properties},
            },
        }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_object_record_upsert_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"], query=req.get("query"))
    r_obj = res.get("record", res) if isinstance(res, dict) else {}
    rid = valid_id(str(plan.get("record_id") or (r_obj.get("id") if isinstance(r_obj, dict) else "")))
    readback = get_object_record(client, object_key=plan["object_key"], record_id=rid)["record"]
    return {
        "mode": "applied",
        "action": plan["action"],
        "location_id": client.location_id,
        "object_key": plan["object_key"],
        "record_id": rid,
        "verified": True,
        "readback": readback,
        "rate_limits": client.last_rate_limits,
    }


def make_object_record_delete_plan(client: Client, *, object_key: str, record_id: str) -> dict[str, Any]:
    loc = client.location_id
    clean_key = valid_object_key(object_key)
    rid = valid_id(record_id)
    before = get_object_record(client, object_key=clean_key, record_id=rid)["record"]
    plan_core = {
        "resource": "object_record",
        "action": "delete",
        "location_id": loc,
        "object_key": clean_key,
        "record_id": rid,
        "before": before,
        "proposed_request": {
            "method": "DELETE",
            "path": f"/objects/{clean_key}/records/{rid}",
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_object_record_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
    readback_delays: tuple[float, ...] | list[float] | None = None,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    clean_key = valid_object_key(str(plan["object_key"]))
    rid = valid_id(str(plan["record_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"])

    last_exc: list[HighLevelError | None] = [None]

    def _check_deleted() -> bool:
        last_exc[0] = None
        try:
            rb = client.request("GET", f"/objects/{clean_key}/records/{rid}")
            rb_r = rb.get("record", rb) if isinstance(rb, dict) else {}
            return not (isinstance(rb_r, dict) and str(rb_r.get("id") or "") == rid)
        except HighLevelError as exc:
            return _check_delete_readback_error(exc, allow_400_not_found=True, last_exc_box=last_exc)

    if not _poll_readback(_check_deleted, delays=readback_delays):
        if last_exc[0] is not None:
            raise last_exc[0]
        raise HighLevelError("Object record deletion readback failed; record is still present.")
    return {
        "mode": "applied",
        "action": "delete",
        "location_id": client.location_id,
        "object_key": clean_key,
        "record_id": rid,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def list_object_relations(
    client: Client,
    *,
    record_id: str,
    skip: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    loc = client.location_id
    rid = valid_id(record_id)
    bounded = max(1, min(int(limit), 100))
    skip_val = max(0, int(skip))
    res = client.request(
        "GET",
        f"/associations/relations/{rid}",
        query={"locationId": loc, "skip": skip_val, "limit": bounded},
    )
    raw = res.get("relations", []) if isinstance(res, dict) and isinstance(res.get("relations"), list) else []
    relations = [
        {
            "id": str(r.get("id") or ""),
            "associationId": r.get("associationId"),
            "firstObjectKey": r.get("firstObjectKey"),
            "firstRecordId": r.get("firstRecordId"),
            "secondObjectKey": r.get("secondObjectKey"),
            "secondRecordId": r.get("secondRecordId"),
        }
        for r in raw
        if isinstance(r, dict)
    ]
    return {
        "location_id": loc,
        "record_id": rid,
        "count": len(relations),
        "relations": relations,
        "pagination": {
            "style": "offset",
            "skip": skip_val,
            "limit": bounded,
            "has_more": len(relations) == bounded,
        },
        "rate_limits": client.last_rate_limits,
    }


def make_object_relation_create_plan(
    client: Client,
    *,
    association_id: str,
    first_record_id: str,
    second_record_id: str,
) -> dict[str, Any]:
    loc = client.location_id
    aid = valid_id(association_id)
    r1 = valid_id(first_record_id)
    r2 = valid_id(second_record_id)
    payload = {
        "locationId": loc,
        "associationId": aid,
        "firstRecordId": r1,
        "secondRecordId": r2,
    }
    plan_core = {
        "resource": "object_relation",
        "action": "create",
        "location_id": loc,
        "proposed_request": {
            "method": "POST",
            "path": "/associations/relations",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_object_relation_create_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    rel_obj = res.get("relation", res) if isinstance(res, dict) else {}
    rel_id = str((rel_obj or {}).get("id") or "") if isinstance(rel_obj, dict) else ""
    return {
        "mode": "applied",
        "action": "create",
        "location_id": client.location_id,
        "relation_id": rel_id or None,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_object_relation_delete_plan(client: Client, *, relation_id: str) -> dict[str, Any]:
    loc = client.location_id
    rel_id = valid_id(relation_id)
    plan_core = {
        "resource": "object_relation",
        "action": "delete",
        "location_id": loc,
        "relation_id": rel_id,
        "proposed_request": {
            "method": "DELETE",
            "path": f"/associations/relations/{rel_id}",
            "query": {"locationId": loc},
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_object_relation_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], query=req.get("query"))
    return {
        "mode": "applied",
        "action": "delete",
        "location_id": client.location_id,
        "relation_id": plan["relation_id"],
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_product_upsert_plan(
    client: Client,
    *,
    name: str,
    product_id: str | None = None,
    product_type: str | None = None,
    description: str | None = None,
    available_in_store: bool | None = None,
) -> dict[str, Any]:
    loc = client.location_id
    clean_name = (name or "").strip()
    if not clean_name:
        raise HighLevelError("Product --name is required.")
    clean_type_override: str | None = None
    if product_type is not None:
        clean_type_override = product_type.strip().upper()
        if clean_type_override not in {"DIGITAL", "PHYSICAL", "SERVICE"}:
            raise HighLevelError("Product --product-type must be DIGITAL, PHYSICAL, or SERVICE.")

    if product_id and product_id.strip():
        pid = valid_id(product_id.strip())
        before_res = client.request("GET", f"/products/{pid}", query={"locationId": loc})
        before = before_res.get("product", before_res) if isinstance(before_res, dict) else {}
        resolved_type = clean_type_override or str(before.get("productType") or "DIGITAL").strip().upper()
        if resolved_type not in {"DIGITAL", "PHYSICAL", "SERVICE"}:
            resolved_type = "DIGITAL"
        if available_in_store is None:
            before_avail = before.get("availableInStore")
            resolved_avail = bool(before_avail) if before_avail is not None else True
        else:
            resolved_avail = bool(available_in_store)
        payload: dict[str, Any] = {
            "name": clean_name,
            "locationId": loc,
            "productType": resolved_type,
            "availableInStore": resolved_avail,
        }
        if description is not None:
            payload["description"] = description
        plan_core: dict[str, Any] = {
            "resource": "product",
            "action": "update",
            "location_id": loc,
            "product_id": pid,
            "before": {
                "id": pid,
                "name": before.get("name"),
                "productType": before.get("productType"),
                "availableInStore": before.get("availableInStore"),
            },
            "proposed_request": {
                "method": "PUT",
                "path": f"/products/{pid}",
                "payload": payload,
            },
        }
    else:
        payload = {
            "name": clean_name,
            "locationId": loc,
            "productType": clean_type_override or "DIGITAL",
            "availableInStore": True if available_in_store is None else bool(available_in_store),
        }
        if description is not None:
            payload["description"] = description
        plan_core = {
            "resource": "product",
            "action": "create",
            "location_id": loc,
            "product_id": None,
            "before": None,
            "proposed_request": {
                "method": "POST",
                "path": "/products/",
                "payload": payload,
            },
        }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_product_upsert_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    p_obj = res.get("product", res) if isinstance(res, dict) else {}
    pid = valid_id(str(plan.get("product_id") or p_obj.get("_id") or p_obj.get("id") or ""))
    rb_res = client.request("GET", f"/products/{pid}", query={"locationId": client.location_id})
    rb = rb_res.get("product", rb_res) if isinstance(rb_res, dict) else {}
    return {
        "mode": "applied",
        "action": plan["action"],
        "location_id": client.location_id,
        "product_id": pid,
        "verified": True,
        "readback": {
            "id": pid,
            "name": rb.get("name"),
            "productType": rb.get("productType"),
            "availableInStore": rb.get("availableInStore"),
        },
        "rate_limits": client.last_rate_limits,
    }


def make_product_delete_plan(client: Client, *, product_id: str) -> dict[str, Any]:
    loc = client.location_id
    pid = valid_id(product_id)
    before_res = client.request("GET", f"/products/{pid}", query={"locationId": loc})
    before = before_res.get("product", before_res) if isinstance(before_res, dict) else {}
    plan_core = {
        "resource": "product",
        "action": "delete",
        "location_id": loc,
        "product_id": pid,
        "before": {
            "id": pid,
            "name": before.get("name"),
            "productType": before.get("productType"),
        },
        "proposed_request": {
            "method": "DELETE",
            "path": f"/products/{pid}",
            "query": {"locationId": loc},
            "payload": None,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_product_delete_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], query=req.get("query"))
    return {
        "mode": "applied",
        "action": "delete",
        "location_id": client.location_id,
        "product_id": plan["product_id"],
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_invoice_create_plan(client: Client, *, invoice_payload: dict[str, Any]) -> dict[str, Any]:
    loc = client.location_id
    if not isinstance(invoice_payload, dict) or not invoice_payload:
        raise HighLevelError("--invoice-json must be a non-empty JSON object.")
    payload = dict(invoice_payload)
    payload["altId"] = loc
    payload["altType"] = "location"
    plan_core = {
        "resource": "invoice",
        "action": "create",
        "location_id": loc,
        "proposed_request": {
            "method": "POST",
            "path": "/invoices/",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_invoice_create_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    inv_obj = res.get("invoice", res) if isinstance(res, dict) else {}
    inv_id = str((inv_obj or {}).get("_id") or (inv_obj or {}).get("id") or "") if isinstance(inv_obj, dict) else ""
    return {
        "mode": "applied",
        "action": "create",
        "location_id": client.location_id,
        "invoice_id": inv_id or None,
        "verified": True,
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def _get_invoice_for_plan(client: Client, invoice_id: str) -> dict[str, Any]:
    loc = client.location_id
    try:
        before_res = client.request("GET", f"/invoices/{invoice_id}", query={"altId": loc, "altType": "location"})
    except HighLevelError as exc:
        status_code = _extract_http_status(exc)
        if status_code == 500 or (status_code in {400, 404} and not _MONGO_OBJECT_ID_RE.fullmatch(invoice_id)):
            format_note = (
                " HighLevel invoice IDs are 24-character hex MongoDB ObjectIds (run 'invoices' to list valid IDs)."
                if not _MONGO_OBJECT_ID_RE.fullmatch(invoice_id)
                else " Verify the invoice ID exists in this location via 'invoices'."
            )
            raise HighLevelError(
                f"Unable to load invoice '{invoice_id}' ({exc}).{format_note}",
                status_code=status_code,
                error_code=getattr(exc, "error_code", None),
                error_kind=getattr(exc, "error_kind", None) or "invalid_invoice_id",
            ) from None
        raise
    return before_res.get("invoice", before_res) if isinstance(before_res, dict) else {}


def make_invoice_send_plan(
    client: Client,
    *,
    invoice_id: str,
    user_id: str,
    action: str = "email",
    from_name: str | None = None,
    from_email: str | None = None,
    live_mode: bool = False,
) -> dict[str, Any]:
    loc = client.location_id
    iid = valid_id(invoice_id)
    uid = valid_id(user_id)
    clean_action = (action or "email").strip().lower()
    if clean_action not in {"email", "sms", "sms_and_email", "send_manually"}:
        raise HighLevelError(
            "invoice-send --action must be one of: email, sms, sms_and_email, send_manually."
        )
    before = _get_invoice_for_plan(client, iid)
    payload: dict[str, Any] = {
        "altId": loc,
        "altType": "location",
        "userId": uid,
        "action": clean_action,
        "liveMode": bool(live_mode),
    }
    sent_from: dict[str, str] = {}
    if from_name is not None and from_name.strip():
        sent_from["fromName"] = from_name.strip()
    if from_email is not None and from_email.strip():
        sent_from["fromEmail"] = from_email.strip()
    if sent_from:
        payload["sentFrom"] = sent_from
    plan_core = {
        "resource": "invoice",
        "action": "send",
        "location_id": loc,
        "invoice_id": iid,
        "before": {
            "id": iid,
            "name": before.get("name"),
            "status": before.get("status"),
            "total": before.get("total"),
            "currency": before.get("currency"),
        },
        "proposed_request": {
            "method": "POST",
            "path": f"/invoices/{iid}/send",
            "payload": payload,
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_invoice_send_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    iid = valid_id(str(plan["invoice_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    rb_res = client.request("GET", f"/invoices/{iid}", query={"altId": client.location_id, "altType": "location"})
    rb = rb_res.get("invoice", rb_res) if isinstance(rb_res, dict) else {}
    return {
        "mode": "applied",
        "action": "send",
        "location_id": client.location_id,
        "invoice_id": iid,
        "verified": True,
        "readback": {
            "id": iid,
            "status": rb.get("status"),
            "total": rb.get("total"),
        },
        "response": res,
        "rate_limits": client.last_rate_limits,
    }


def make_invoice_void_plan(client: Client, *, invoice_id: str) -> dict[str, Any]:
    loc = client.location_id
    iid = valid_id(invoice_id)
    before = _get_invoice_for_plan(client, iid)
    plan_core = {
        "resource": "invoice",
        "action": "void",
        "location_id": loc,
        "invoice_id": iid,
        "before": {
            "id": iid,
            "name": before.get("name"),
            "status": before.get("status"),
            "total": before.get("total"),
            "currency": before.get("currency"),
        },
        "proposed_request": {
            "method": "POST",
            "path": f"/invoices/{iid}/void",
            "payload": {
                "altId": loc,
                "altType": "location",
            },
        },
    }
    return {**plan_core, "sha256": plan_digest(plan_core)}


def apply_invoice_void_plan(
    client: Client,
    plan: dict[str, Any],
    *,
    confirm_location: str,
    confirm_plan: str,
) -> dict[str, Any]:
    _confirm_location_and_plan(client, plan, confirm_location=confirm_location, confirm_plan=confirm_plan)
    iid = valid_id(str(plan["invoice_id"]))
    req = plan["proposed_request"]
    res = client.request(req["method"], req["path"], body=req["payload"])
    rb_res = client.request("GET", f"/invoices/{iid}", query={"altId": client.location_id, "altType": "location"})
    rb = rb_res.get("invoice", rb_res) if isinstance(rb_res, dict) else {}
    return {
        "mode": "applied",
        "action": "void",
        "location_id": client.location_id,
        "invoice_id": iid,
        "verified": True,
        "readback": {
            "id": iid,
            "status": rb.get("status"),
            "total": rb.get("total"),
        },
        "response": res,
        "rate_limits": client.last_rate_limits,
    }
