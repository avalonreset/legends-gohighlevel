"""Offline unit test suite for legends-gohighlevel."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from unittest.mock import patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from legends_gohighlevel.agency import (
    apply_location_full_unnerf_plan,
    apply_location_unnerf_plan,
    apply_rebilling_sync_plan,
    apply_smtp_unlock_plan,
    apply_snapshot_create_plan,
    apply_snapshot_push_plan,
    apply_snapshot_refresh_plan,
    apply_unlock_dashboards_plan,
    apply_user_create_plan,
    apply_user_sync_locations_plan,
    apply_user_unnerf_plan,
    apply_workflow_bulk_status_plan,
    inspect_agency_snapshot,
    inspect_dashboard_permissions,
    inspect_email_domains,
    inspect_location_clone_audit,
    inspect_rebilling_status,
    inspect_smtp_status,
    inspect_user,
    list_agency_locations,
    list_agency_snapshots,
    list_agency_users,
    list_location_workflows_backend,
    list_private_integrations,
    live_agency_audit,
    make_location_full_unnerf_plan,
    make_location_unnerf_plan,
    make_rebilling_sync_plan,
    make_smtp_unlock_plan,
    make_snapshot_create_plan,
    make_snapshot_push_plan,
    make_snapshot_refresh_plan,
    make_unlock_dashboards_plan,
    make_user_create_plan,
    make_user_sync_locations_plan,
    make_user_unnerf_plan,
    make_workflow_bulk_status_plan,
)
from legends_gohighlevel.api import API_VERSION, API_VERSION_V3, BackendClient, Client, HighLevelError, NoRedirect, valid_id
from legends_gohighlevel.cli import execute, main, parser
from legends_gohighlevel.crm import (
    apply_contact_note_plan,
    apply_contact_tag_plan,
    apply_contact_upsert_plan,
    apply_custom_value_plan,
    apply_opportunity_update_plan,
    apply_tag_plan,
    apply_workflow_status_plan,
    inspect_profiles_matrix,
    inspect_workflow_definition,
    list_associations,
    list_calendar_free_slots,
    list_conversation_ai_agents,
    list_email_templates,
    list_funnels,
    list_objects,
    list_tags,
    list_trigger_links,
    list_voice_ai_agents,
    list_voice_ai_calls,
    list_workflow_logs,
    list_workflow_step_types,
    make_contact_note_plan,
    make_contact_tag_plan,
    make_contact_upsert_plan,
    make_custom_value_plan,
    make_opportunity_update_plan,
    make_tag_plan,
    make_workflow_status_plan,
    search_contacts,
    search_object_records,
    subaccount_audit,
    subaccount_rebrand_audit,
    validate_workflow_definition,
)
from legends_gohighlevel.governance import (
    CRITICAL_ACCOUNT_ADMIN_V2_SCOPES,
    DEFAULT_DASHBOARD_PERMISSION_ACCESS,
    MUTUALLY_EXCLUSIVE_V2_SCOPES,
    SAAS_BILLING_V2_KEYS,
    UNNERFED_LOCATION_PERMISSIONS,
    UNNERFED_V1_PERMISSIONS,
    a2p_campaign_pack,
    a2p_preflight,
    dashboard_permission_audit,
    inspect_a2p_phone,
    markup_to_multiplier,
    multiplier_to_markup,
    rebilling_audit,
    scope_audit,
    smtp_audit,
)


class FakeClient:
    """In-memory mock client for deterministic CRM and mutation tests."""

    def __init__(self, location_id: str = "loc_test_12345678"):
        self.location_id = location_id
        self.auth_kind = "pit"
        self.last_rate_limits = {"burst_remaining": 99, "daily_remaining": 199990}
        self.custom_values: list[dict] = [
            {
                "id": "cv_existing_01",
                "name": "Support Email",
                "fieldKey": "{{ custom_values.support_email }}",
                "value": "old@example.com",
            }
        ]
        self.tags_store: list[dict] = [{"id": "tag_01____", "name": "vip"}]
        self.contact_tags: list[str] = ["vip"]
        self.opp_store = {
            "id": "opp_12345678",
            "name": "Deal A",
            "status": "open",
            "pipelineId": "pip_01____",
            "pipelineStageId": "stg_01____",
            "monetaryValue": 1000.0,
        }
        self.calls: list[tuple[str, str, dict | None, dict | None]] = []

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        query: dict | None = None,
        version: str = API_VERSION,
    ) -> dict:
        self.calls.append((method, path, body, query))
        if method == "GET" and path == f"/locations/{self.location_id}/customValues":
            return {"customValues": [dict(item) for item in self.custom_values]}
        if method == "POST" and path == f"/locations/{self.location_id}/customValues":
            assert body is not None
            created = {
                "id": "cv_created_99",
                "name": body["name"],
                "fieldKey": "{{ custom_values.created_99 }}",
                "value": body["value"],
            }
            self.custom_values.append(created)
            return {"customValue": created}
        if method == "PUT" and path.startswith(f"/locations/{self.location_id}/customValues/"):
            assert body is not None
            cid = path.rsplit("/", 1)[-1]
            for item in self.custom_values:
                if item["id"] == cid:
                    item["name"] = body["name"]
                    item["value"] = body["value"]
                    return {"customValue": dict(item)}
            raise HighLevelError("Not found")
        if method == "DELETE" and path.startswith(f"/locations/{self.location_id}/customValues/"):
            cid = path.rsplit("/", 1)[-1]
            self.custom_values = [item for item in self.custom_values if item["id"] != cid]
            return {"succeeded": True}
        if method == "GET" and path == "/contacts/":
            return {
                "contacts": [
                    {
                        "id": "cnt_12345678",
                        "type": "lead",
                        "tags": ["vip"],
                        "dateAdded": "2026-10-22T00:00:00Z",
                        "contactName": "Jane Doe",
                        "firstName": "Jane",
                        "lastName": "Doe",
                        "email": "jane@example.com",
                        "phone": "+15550109999",
                    }
                ]
            }
        if method == "GET" and path == f"/locations/{self.location_id}":
            return {
                "location": {
                    "id": self.location_id,
                    "name": "Test Subaccount",
                    "email": "hello@example.com",
                    "website": "https://example.com",
                    "address": "123 Main St",
                    "city": "Austin",
                    "state": "TX",
                    "postalCode": "78701",
                    "timezone": "America/Chicago",
                }
            }
        if method == "GET" and path == f"/locations/{self.location_id}/customFields":
            return {"customFields": []}
        if method == "GET" and path == "/opportunities/pipelines":
            return {"pipelines": [{"id": "pip_01____", "name": "Main", "stages": []}]}
        if method == "GET" and path == "/opportunities/search":
            return {"opportunities": [dict(self.opp_store)]}
        if method == "GET" and path == "/opportunities/opp_12345678":
            return {"opportunity": dict(self.opp_store)}
        if method == "PUT" and path == "/opportunities/opp_12345678":
            assert body is not None
            self.opp_store.update(body)
            return {"opportunity": dict(self.opp_store)}
        if method == "GET" and path == "/calendars/":
            return {"calendars": [{"id": "cal_12345678", "name": "Booking", "calendarType": "round_robin", "isActive": True}]}
        if method == "GET" and path == "/calendars/cal_12345678/free-slots":
            return {"2026-11-01": {"slots": ["2026-11-01T14:00:00Z"]}}
        if method == "GET" and path == "/forms/":
            return {"forms": []}
        if method == "GET" and path == "/surveys/":
            return {"surveys": []}
        if method == "GET" and path == f"/locations/{self.location_id}/tags":
            return {"tags": [dict(t) for t in self.tags_store]}
        if method == "POST" and path == f"/locations/{self.location_id}/tags":
            assert body is not None
            new_t = {"id": "tag_created_99", "name": body["name"]}
            self.tags_store.append(new_t)
            return {"tag": new_t}
        if method == "GET" and path == f"/locations/{self.location_id}/tags/tag_created_99":
            return {"tag": {"id": "tag_created_99", "name": self.tags_store[-1]["name"]}}
        if method == "DELETE" and path == f"/locations/{self.location_id}/tags/tag_created_99":
            self.tags_store = [t for t in self.tags_store if t["id"] != "tag_created_99"]
            return {"succeeded": True}
        if method == "POST" and path == "/contacts/upsert":
            return {"contact": {"id": "cnt_12345678", "tags": list(self.contact_tags)}, "new": False}
        if method == "GET" and path == "/contacts/cnt_12345678":
            return {"contact": {"id": "cnt_12345678", "tags": list(self.contact_tags), "dateUpdated": "2026-10-31T00:00:00Z"}}
        if method == "POST" and path == "/contacts/cnt_12345678/tags":
            assert body is not None
            for t in body.get("tags", []):
                if t not in self.contact_tags:
                    self.contact_tags.append(t)
            return {"tags": list(self.contact_tags)}
        if method == "DELETE" and path == "/contacts/cnt_12345678/tags":
            assert body is not None
            rem = {t.lower() for t in body.get("tags", [])}
            self.contact_tags = [t for t in self.contact_tags if t.lower() not in rem]
            return {"tags": list(self.contact_tags)}
        if method == "POST" and path == "/contacts/cnt_12345678/notes":
            return {"note": {"id": "note_12345678", "body": (body or {}).get("body")}}
        if method == "GET" and path == "/funnels/funnel/list":
            return {"funnels": [{"_id": "fnl_01", "name": "Main Funnel", "type": "funnel", "steps": [{}]}]}
        if method == "GET" and path == "/funnels/lookup/redirect/list":
            return {"data": [{"id": "red_01", "domain": "example.com", "path": "/go", "target": "https://example.com/offer", "action": "funnel"}]}
        if method == "GET" and path == "/objects/":
            return {"objects": [{"id": "obj_01", "key": "custom_objects.vehicles", "labels": {"singular": "Vehicle", "plural": "Vehicles"}, "standard": False}]}
        if method == "POST" and path == "/objects/custom_objects.vehicles/records/search":
            return {"records": [{"id": "rec_01", "objectKey": "custom_objects.vehicles", "properties": {"vin": "12345"}}], "total": 1}
        if method == "GET" and path == "/associations/":
            return {"associations": [{"id": "asc_01", "key": "contact_vehicle", "associationType": "USER_DEFINED", "firstObjectKey": "contact", "secondObjectKey": "custom_objects.vehicles"}]}
        if method == "GET" and path == "/voice-ai/agents":
            return {"agents": [{"id": "vai_01", "name": "Receptionist", "status": "active", "voiceId": "v_1"}], "total": 1}
        if method == "GET" and path == "/voice-ai/dashboard/call-logs":
            return {"callLogs": [{"id": "call_01", "agentId": "vai_01", "contactId": "cnt_12345678", "status": "completed", "duration": 42}], "totalRecords": 1}
        if method == "GET" and path == "/conversation-ai/agents/search":
            return {"agents": [{"id": "cai_01", "name": "Support Bot", "status": "published", "mode": "autopilot"}], "totalCount": 1}
        if method == "GET" and path == "/workflows/":
            return {"workflows": [{"id": "wf_12345678", "name": "Lead Nurture", "status": "draft", "version": 2}]}
        if version == API_VERSION_V3 and method == "GET" and path == "/workflows/step-types":
            return {"stepTypes": [{"type": "send_sms", "category": "action"}]}
        if version == API_VERSION_V3 and method == "GET" and path == "/workflows/wf_12345678/definition":
            return {"definition": {"id": "wf_12345678", "name": "Lead Nurture", "steps": []}}
        if version == API_VERSION_V3 and method == "GET" and path == "/workflows/wf_12345678/logs":
            return {"logs": [{"id": "log_01", "status": "completed"}]}
        if version == API_VERSION_V3 and method == "POST" and path == "/workflows/definition/validate":
            return {"valid": True, "errors": []}
        if version == API_VERSION_V3 and method == "PUT" and path == "/workflows/wf_12345678/status":
            return {"id": "wf_12345678", "status": (body or {}).get("status", "published")}
        if method == "GET" and path == "/emails/builder":
            return {"builders": [{"id": "em_01", "name": "Welcome OldBrand Email", "templateType": "builder"}], "total": 1}
        if method == "GET" and path == "/links/":
            return {"links": [{"id": "lnk_01", "name": "OldBrand CTA", "redirectTo": "https://oldbrand.example.com/start"}]}
        if method == "POST" and path == "/links/":
            return {"link": {"id": "lnk_02", **(body or {})}}
        if method == "PUT" and path.startswith("/links/"):
            return {"link": {"id": path.rsplit("/", 1)[-1], **(body or {})}}
        if method == "DELETE" and path.startswith("/links/"):
            return {"succeeded": True}
        if method == "PUT" and path == f"/locations/{self.location_id}":
            return {"location": {"id": self.location_id, **(body or {})}}
        if method == "POST" and path == f"/locations/{self.location_id}/customFields":
            return {"customField": {"id": "cf_new_01", **(body or {})}}
        if method == "PUT" and path.startswith(f"/locations/{self.location_id}/customFields/"):
            return {"customField": {"id": path.rsplit("/", 1)[-1], **(body or {})}}
        if method == "DELETE" and path.startswith(f"/locations/{self.location_id}/customFields/"):
            return {"succeeded": True}
        if method == "GET" and path == "/calendars/cal_12345678":
            return {"calendar": {"id": "cal_12345678", "name": "Booking", "slug": "booking", "isActive": True}}
        if method == "PUT" and path.startswith("/calendars/"):
            return {"calendar": {"id": path.rsplit("/", 1)[-1], **(body or {})}}
        if method == "GET" and path.startswith("/conversations/") and path.endswith("/messages"):
            return {"messages": {"messages": [{"id": "msg_01", "type": "SMS", "direction": "inbound", "body": "Hi there"}]}}
        if method == "POST" and path == "/conversations/messages":
            return {"messageId": "msg_out_01", **(body or {})}
        if method == "GET" and path == "/users/":
            return {"users": [{"id": "usr_sub_01", "name": "Jane Subuser", "email": "jane@example.com", "roles": {"type": "account", "role": "admin"}}]}
        if method == "GET" and path == "/contacts/cnt_12345678/notes":
            return {"notes": [{"id": "note_01", "body": "Initial call note", "dateAdded": "2026-11-01T00:00:00Z"}]}
        if method == "GET" and path == "/contacts/cnt_12345678/tasks":
            return {"tasks": [{"id": "tsk_01", "title": "Follow up", "completed": False, "dueDate": "2026-12-31T17:00:00Z"}]}
        if method == "POST" and path == "/contacts/cnt_12345678/tasks":
            return {"task": {"id": "tsk_new_01", **(body or {})}}
        if method == "PUT" and path.startswith("/contacts/cnt_12345678/tasks/"):
            return {"task": {"id": path.rsplit("/", 1)[-1], **(body or {})}}
        if method == "GET" and path == "/calendars/events":
            return {"events": [{"id": "ev_01", "title": "Strategy Call", "calendarId": "cal_12345678", "contactId": "cnt_12345678", "appointmentStatus": "confirmed"}]}
        if method == "POST" and path == "/calendars/events/appointments":
            return {"id": "appt_new_01", **(body or {})}
        if method == "GET" and path == "/medias/files":
            return {"files": [{"id": "med_01", "name": "logo.png", "url": "https://cdn.example.com/logo.png", "type": "file"}]}
        if method == "GET" and path == "/products/":
            return {"products": [{"_id": "prd_01", "name": "Starter Plan", "productType": "SERVICE"}]}
        if method == "GET" and path == "/invoices/":
            return {"invoices": [{"_id": "inv_01", "name": "Invoice #101", "status": "paid", "total": 500}], "total": 1}
        if method == "GET" and path == "/payments/transactions":
            return {"data": [{"_id": "tx_01", "amount": 500, "currency": "EUR", "status": "succeeded"}], "totalCount": 1}
        if method == "GET" and path == "/blogs/site/all":
            return {"data": [{"_id": "blg_01", "name": "Main Blog", "domain": "blog.example.com"}]}
        return {}


class FakeBackendClient:
    """In-memory mock client for HighLevel internal backend (backend.leadconnectorhq.com)."""

    def __init__(self, company_id: str | None = "cmp_test_12345678"):
        self.company_id = company_id or "cmp_test_12345678"
        self.token_source = "mock:test"
        self.worker_user_id = "usr_worker_9999"
        self.workflows_by_loc = {
            "loc_alpha_1234": [
                {"id": "wf_alpha_01", "name": "OldBrand Meta CAPI Lead", "status": "published", "version": 1},
                {"id": "wf_alpha_02", "name": "Followup Sequence", "status": "published", "version": 1},
            ],
            "loc_source_0001": [
                {"id": "wf_src_01", "name": "Source Workflow", "status": "published", "version": 1},
            ],
        }
        self.snapshots = {
            "snap_master_01": {
                "_id": "snap_master_01",
                "name": "Master Snapshot",
                "locationId": "loc_source_0001",
                "companyId": self.company_id,
                "type": "own",
                "version": 2,
                "snapshotVersion": 1,
                "dehydrationStatus": {
                    "state": "completed",
                    "operationType": "refresh",
                    "completed": 56,
                    "total": 56,
                },
                "dateAdded": "2026-11-06T17:00:00Z",
                "dateUpdated": "2026-11-06T17:05:00Z",
            }
        }
        self.locations = {
            "loc_alpha_1234": {
                "id": "loc_alpha_1234",
                "_id": "loc_alpha_1234",
                "name": "Alpha Subaccount",
                "email": "alpha@example.com",
                "phone": "+15550001111",
                "companyId": self.company_id,
                "timezone": "America/New_York",
                "settings": {
                    "allowDuplicateContact": False,
                    "saasSettings": {
                        "saasMode": "setup_pending",
                        "stripeCustomerId": "cus_test_123",
                        "twilioRebilling": {"enabled": False, "markup": 10},
                    },
                },
                "reseller": {},
                "permissions": {"workflowsEnabled": True, "dashboardStatsEnabled": True},
            }
        }
        self.location_metadata = {
            "loc_alpha_1234": {
                "locationId": "loc_alpha_1234",
                "companyId": self.company_id,
                "saasMode": "setup_pending",
                "stripeCustomerId": "cus_test_123",
                "twilioRebilling": {"enabled": False, "markup": 10},
            }
        }
        self.saas_billing_v2 = {
            "loc_alpha_1234": {
                k: {"enabled": False, "optIn": False, "markup": 5}
                for k in SAAS_BILLING_V2_KEYS
            }
        }
        excluded = {pair[0] for pair in MUTUALLY_EXCLUSIVE_V2_SCOPES}
        full_scopes = [s for s in CRITICAL_ACCOUNT_ADMIN_V2_SCOPES if s not in excluded]
        self.users = {
            "usr_primary_1234": {
                "id": "usr_primary_1234",
                "name": "Member One",
                "email": "member@example.com",
                "roles": {"type": "account", "role": "admin", "locationIds": ["loc_alpha_1234"]},
                "permissions": dict(UNNERFED_V1_PERMISSIONS),
                "scopes": list(full_scopes),
            },
            "usr_alias_1234": {
                "id": "usr_alias_1234",
                "name": "Member One Alias",
                "email": "member+ghl@example.com",
                "roles": {
                    "type": "account",
                    "role": "admin",
                    "locationIds": ["loc_alpha_1234", "loc_beta_5678"],
                },
                "permissions": dict(UNNERFED_V1_PERMISSIONS),
                "scopes": list(full_scopes),
            },
        }
        self.dashboard_perms = {
            "dash_default_1234": [
                {"role": "agency_user", "permission": "full"},
                {"role": "account_user", "permission": "read"},
            ]
        }
        self.smtp_blocked = {"loc_alpha_1234": True}
        self.twilio_accounts: dict[str, dict] = {}
        self.excluded_rebilling_location_ids: list[str] = []
        self.stripe_connect_id: str = "acct_test_connect_123"
        self.requests_log: list[tuple[str, str, dict | None, dict | None]] = []
        self.enable_saas_calls: dict[str, int] = {}
        self.conflict_emails: set[str] = set()
        self.new_location_initial_saas_mode: str = "setup_pending"
        self.new_location_initial_stripe_customer_id: str | None = "cus_clone_1"
        self.fail_on_route: dict[tuple[str, str], str] = {}

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        query: dict | None = None,
    ) -> dict:
        self.requests_log.append((method, path, dict(body) if isinstance(body, dict) else body, dict(query) if isinstance(query, dict) else query))
        for (f_method, f_substr), f_msg in self.fail_on_route.items():
            if method == f_method and f_substr in path:
                raise HighLevelError(f_msg)
        if method == "GET" and path.startswith("/companies/"):
            return {"company": {"id": self.company_id, "stripeConnectId": self.stripe_connect_id}}
        if method == "POST" and path in {"/users/", "/users"}:
            assert body is not None
            em = str(body.get("email") or "").strip().lower()
            if em in self.conflict_emails:
                raise HighLevelError(
                    "HighLevel backend HTTP 400 (duplicate/email conflict) on POST /users/; inspect payload."
                )
            new_uid = f"usr_created_{len(self.users) + 1:04d}"
            created_user = {
                "id": new_uid,
                "firstName": body.get("firstName"),
                "lastName": body.get("lastName"),
                "name": body.get("name"),
                "email": body.get("email"),
                "roles": {
                    "type": body.get("type", "account"),
                    "role": body.get("role", "admin"),
                    "locationIds": list(body.get("locationIds") or []),
                },
                "permissions": dict(body.get("permissions") or {}),
                "scopes": list(body.get("scopes") or []),
                "scopesAssignedToOnly": list(body.get("scopesAssignedToOnly") or []),
            }
            self.users[new_uid] = created_user
            return dict(created_user)
        if method == "POST" and path.startswith("/saas_service/saas-config/") and path.endswith("/enable-saas"):
            lid = path.split("/")[3]
            self.enable_saas_calls[lid] = self.enable_saas_calls.get(lid, 0) + 1
            loc = self.locations.setdefault(lid, {"id": lid, "_id": lid, "companyId": self.company_id})
            settings = dict(loc.get("settings") or {})
            saas = dict(settings.get("saasSettings") or {})
            saas["saasMode"] = "setup_pending"
            saas["stripeCustomerId"] = f"cus_enabled_{lid}"
            saas["paymentPendingReason"] = "REBILLING"
            settings["saasSettings"] = saas
            loc["settings"] = settings
            meta = self.location_metadata.setdefault(lid, {"locationId": lid, "companyId": self.company_id})
            meta["saasMode"] = "setup_pending"
            meta["stripeCustomerId"] = f"cus_enabled_{lid}"
            meta["paymentPendingReason"] = "REBILLING"
            return {"ok": True, "stripeCustomerId": f"cus_enabled_{lid}"}
        if method == "PUT" and path.startswith("/saas-api/saas-config/allow-attach-rebilling/"):
            return {"ok": True}
        if method == "POST" and path == "/conversations/providers/twilio/setup/subaccount":
            lid = (query or {}).get("locationId", "loc_alpha_1234")
            acc = self.twilio_accounts.setdefault(lid, {})
            acc.update({
                "id": f"tw_{lid}",
                "accountSid": "AC11112222333344445555666677778888",
                "underGhlAccount": True,
                "underGHLAccount": True,
                "twilioSubaccount": {"status": "active"},
                "locationId": lid,
            })
            return dict(acc)
        if method == "GET" and path == "/conversations/providers/twilio/fetch":
            lid = (query or {}).get("locationId", "loc_alpha_1234")
            return dict(self.twilio_accounts.get(lid, {}))
        if method == "GET" and path == "/phone-system/twilio-accounts":
            lid = (query or {}).get("entityId", "loc_alpha_1234")
            return dict(self.twilio_accounts.get(lid, {}))
        if method == "PUT" and path == "/phone-system/twilio-accounts":
            assert body is not None
            lid = (query or {}).get("locationId", "loc_alpha_1234")
            acc = self.twilio_accounts.setdefault(lid, {})
            acc.update(body)
            return dict(acc)
        if method == "GET" and path.startswith("/phone-system/numbers/location/") and path.endswith("/available"):
            return {
                "numbers": [
                    {
                        "phoneNumber": "+15122345678",
                        "friendlyName": "(512) 234-5678",
                        "locality": "Austin",
                        "region": "TX",
                        "postalCode": "78701",
                        "price": {"number_type": "local", "price": 1.15, "price_unit": "USD"},
                    }
                ]
            }
        if method == "GET" and path.startswith("/phone-system/numbers/location/"):
            return {"numbers": [], "total": 0}
        if method == "GET" and path == "/phone-system/kyc-verification/compliance-check":
            return {"isCompleted": False, "status": "not-started", "inquiryId": None}
        if method == "GET" and path == "/locations/search":
            return {"locations": list(self.locations.values())}
        if method == "GET" and path.startswith("/locations/") and path.endswith("/customValues"):
            return {"customValues": [{"id": "cv_01", "name": "Brand URL", "fieldKey": "{{ custom_values.brand_url }}", "value": "https://oldbrand.example.com"}]}
        if method == "GET" and path.startswith("/locations/") and path.endswith("/customFields"):
            return {"customFields": [{"id": "cf_01", "name": "Project Type"}]}
        if method == "GET" and path.startswith("/locations/") and path.endswith("/tags"):
            return {"tags": [{"id": "tg_01", "name": "vip"}]}
        if method == "GET" and path.startswith("/locations/"):
            lid = path.rsplit("/", 1)[-1]
            return {"location": dict(self.locations.get(lid, {"id": lid, "_id": lid, "name": f"Loc {lid}", "companyId": self.company_id, "permissions": dict(UNNERFED_LOCATION_PERMISSIONS)}))}
        if method == "PUT" and path.startswith("/locations/") and "/customValues" not in path:
            assert body is not None
            lid = path.rsplit("/", 1)[-1]
            if lid not in self.locations:
                self.locations[lid] = {"id": lid, "_id": lid, "companyId": self.company_id}
            for k in (
                "name",
                "legalBusinessName",
                "address",
                "city",
                "state",
                "postalCode",
                "country",
                "phone",
                "email",
                "website",
                "timezone",
                "businessInformation",
                "authorizedRepresentative",
            ):
                if k in body:
                    self.locations[lid][k] = body[k]
            if "permissions" in body:
                self.locations[lid]["permissions"] = dict(body["permissions"])
                if not self.locations[lid].get("reseller"):
                    self.locations[lid]["reseller"] = {"active": True}
            if "settings" in body and isinstance(body["settings"], dict):
                cur_set = dict(self.locations[lid].get("settings") or {})
                if "saasSettings" in body["settings"]:
                    cur_saas = dict(cur_set.get("saasSettings") or {})
                    cur_saas.update(body["settings"]["saasSettings"])
                    cur_set["saasSettings"] = cur_saas
                self.locations[lid]["settings"] = cur_set
            return {"location": dict(self.locations[lid])}
        if method == "GET" and path.startswith("/saas-api/location-metadata/"):
            lid = path.rsplit("/", 1)[-1]
            return {"data": dict(self.location_metadata.get(lid, {"locationId": lid, "saasMode": "not_activated", "paymentPendingReason": None}))}
        if method == "PUT" and path.startswith("/saas-api/location-metadata/"):
            assert body is not None
            lid = path.rsplit("/", 1)[-1]
            self.location_metadata[lid].update(body)
            return {"data": dict(self.location_metadata[lid])}
        if method == "GET" and path.startswith("/saas-billing-v2/billing-config/LOCATION/"):
            lid = path.rsplit("/", 1)[-1]
            cfg_map = self.saas_billing_v2.get(lid, {})
            return {
                "data": [
                    {"product": k, "config": dict(v)}
                    for k, v in cfg_map.items()
                ]
            }
        if method == "PUT" and path.startswith("/saas-billing-v2/billing-config/group/"):
            assert body is not None
            parts = path.split("/")
            lid = parts[4]
            markups = body.get("markups") or {}
            enabled = bool(body.get("enabled", True))
            opt_in = bool(body.get("optIn", True))
            for k, mk in markups.items():
                self.saas_billing_v2[lid][k] = {"enabled": enabled, "optIn": opt_in, "markup": int(mk)}
            return {"message": "Config updated successfully"}
        if method == "POST" and path.endswith("/update-twilio-rebilling"):
            return {"ok": True, "message": "OK"}
        if method == "GET" and path.startswith("/marketplace/private-integration/location/"):
            return [{"_id": "pit_01", "name": "CRM Sync", "activeToken": "pit-****1234", "scopes": ["contacts.write"]}]
        if method == "GET" and path == "/email-isv/feature/domain/list":
            return [{"domain": "mail.example.com", "status": "verified"}]
        if method == "GET" and path == "/conversations/providers/mailgun/fetch":
            return {"domain": "mail.example.com"}
        if method == "GET" and path == "/users/search":
            return {"users": list(self.users.values())}
        if method == "GET" and path == "/users/permissions":
            excluded = {pair[0] for pair in MUTUALLY_EXCLUSIVE_V2_SCOPES}
            uid = (query or {}).get("userId")
            if uid and uid in self.users:
                cur_scopes = set(self.users[uid]["scopes"])
                assigned_only = set(self.users[uid].get("scopesAssignedToOnly") or [])
            else:
                cur_scopes = {s for s in CRITICAL_ACCOUNT_ADMIN_V2_SCOPES if s not in excluded}
                assigned_only = set()
            catalog = {}
            for s in CRITICAL_ACCOUNT_ADMIN_V2_SCOPES:
                catalog[s] = {
                    "enabled": (s not in excluded) and (s in cur_scopes),
                    "userConfig": {"assignedToSupported": s in assigned_only},
                }
            return {"permissions": catalog}
        if method == "GET" and path.startswith("/users/"):
            uid = path.rsplit("/", 1)[-1]
            return dict(self.users[uid])
        if method == "PUT" and path.startswith("/users/"):
            assert body is not None
            uid = path.rsplit("/", 1)[-1]
            if "locationIds" in body:
                self.users[uid]["roles"]["locationIds"] = list(body["locationIds"])
            if "permissions" in body:
                self.users[uid]["permissions"] = dict(body["permissions"])
            if "scopes" in body:
                self.users[uid]["scopes"] = list(body["scopes"])
            return dict(self.users[uid])
        if method == "GET" and path == "/email-isv/onload":
            lid = (query or {}).get("locationId", "loc_alpha_1234")
            return {"blockAddSmtp": self.smtp_blocked.get(lid, False), "hasLcEmail": True}
        if method == "PUT" and path.startswith("/email-isv/Setting/feature/company/"):
            return {"ok": True}
        if method == "PUT" and path.startswith("/email-isv/Setting/feature/location/"):
            assert body is not None
            lid = path.rsplit("/", 1)[-1]
            self.smtp_blocked[lid] = bool(body.get("blockAddSmtp", False))
            return {"ok": True}
        if method == "GET" and path == "/reporting/dashboards":
            return {
                "data": {
                    "defaultDashboardId": "dash_default_1234",
                    "sharedDashboards": [{"_id": "dash_default_1234", "title": "Default", "isDefault": True}],
                }
            }
        if method == "GET" and path == "/reporting/dashboards/dash_default_1234/permissions":
            return {
                "data": {
                    "isPrivate": False,
                    "permission": [dict(x) for x in self.dashboard_perms["dash_default_1234"]],
                }
            }
        if method == "POST" and path == "/reporting/dashboards/dash_default_1234/permissions":
            assert body is not None
            self.dashboard_perms["dash_default_1234"] = [
                dict(x) for x in body.get("permissionAccess", [])
            ]
            return {"data": {"permission": self.dashboard_perms["dash_default_1234"]}}
        if method == "GET" and path == "/workflows/":
            lid = (query or {}).get("locationId", "loc_alpha_1234")
            return {"workflows": [dict(w) for w in self.workflows_by_loc.get(lid, [])]}
        if method == "PUT" and path.startswith("/workflow/") and path.endswith("/change-status"):
            assert body is not None
            lid = path.split("/")[2]
            wids = set(body.get("workflowIds") or [])
            new_st = body.get("status", "draft")
            for w in self.workflows_by_loc.get(lid, []):
                if w["id"] in wids:
                    w["status"] = new_st
            return {"success": True, "results": {"totalProcessed": len(wids), "successfulUpdates": len(wids)}}
        if method == "GET" and path.startswith("/snapshots/v2/"):
            return {"snapshots": list(self.snapshots.values()), "totalCount": len(self.snapshots)}
        if method == "GET" and path.startswith("/snapshots/snapshotDetails/"):
            sid = path.rsplit("/", 1)[-1]
            return dict(self.snapshots[sid])
        if method == "GET" and path.startswith("/snapshots/") and path.endswith("/assets"):
            return {
                "workflow": [{"id": "wf_alpha_01", "name": "OldBrand Meta CAPI Lead"}],
                "pipelines": [{"id": "pip_01", "name": "Sales Pipeline"}],
                "dashboards": [{"id": "dash_default_1234", "name": "Default", "isDefault": True}],
            }
        if method == "GET" and path.startswith("/snapshots/snapshot-push/") and path.endswith("/push-in-progress"):
            return {"pushInProgress": False}
        if method == "GET" and path.startswith("/snapshots/push-batch/v2/"):
            sid = path.split("/")[4]
            return {
                "batches": [
                    {
                        "_id": "batch_01",
                        "snapshotId": sid,
                        "status": "completed",
                        "totalLocations": 1,
                        "completedLocations": 1,
                    }
                ],
                "totalCount": 1,
            }
        if method == "POST" and path == "/snapshots/create":
            assert body is not None
            new_snap = {
                "_id": "snap_created_02",
                "name": body["name"],
                "locationId": body["location_id"],
                "companyId": body["company_id"],
                "type": "own",
                "version": 2,
                "snapshotVersion": 1,
                "dehydrationStatus": {"state": "completed", "completed": 56, "total": 56},
            }
            self.snapshots["snap_created_02"] = new_snap
            return new_snap
        if method == "POST" and path.startswith("/snapshots/") and path.endswith("/refresh"):
            sid = path.split("/")[2]
            self.snapshots[sid]["snapshotVersion"] = int(self.snapshots[sid].get("snapshotVersion", 1)) + 1
            return {"ok": True}
        if method == "POST" and path.startswith("/snapshots/snapshot-push/v2/") and path.endswith("/set_assets_to_locations"):
            return {"ok": True, "batchId": "batch_01"}
        if method == "GET" and path.startswith("/snapshots/locations/") and path.endswith("/snapshot-history"):
            lid = path.split("/")[3]
            return {
                "data": [
                    {
                        "id": "hist_01",
                        "snapshotId": "snap_master_01",
                        "locationId": lid,
                        "snapshotName": "Master Snapshot",
                        "lastLoadedVersion": 1,
                    }
                ]
            }
        if method == "GET" and path == "/opportunities/pipelines":
            return {"pipelines": [{"id": "pip_01", "name": "OldBrand Pipeline", "stages": [{"name": "New"}]}]}
        if method == "GET" and path == "/calendars/":
            return {"calendars": [{"id": "cal_01", "name": "OldBrand Intake", "slug": "oldbrand-intake", "isActive": True}]}
        if method == "GET" and path == "/forms/":
            return {"forms": [{"id": "frm_01", "name": "OldBrand Form"}], "total": 1}
        if method == "GET" and path == "/emails/builder":
            return {"builders": [{"id": "em_01", "name": "OldBrand Welcome"}], "total": 1}
        if method == "GET" and path == "/links/":
            return {"links": [{"id": "lnk_01", "name": "OldBrand Link", "redirectTo": "https://oldbrand.example.com"}]}
        if method == "PUT" and path.startswith("/links/"):
            return {"link": {"id": path.rsplit("/", 1)[-1], **(body or {})}}
        if method == "PUT" and path.startswith("/calendars/"):
            return {"calendar": {"id": path.rsplit("/", 1)[-1], **(body or {})}}
        if method == "PUT" and path.startswith("/locations/") and "/customValues/" in path:
            return {"customValue": {"id": path.rsplit("/", 1)[-1], **(body or {})}}
        if method == "POST" and path.startswith("/locations/") and path.endswith("/customValues"):
            return {"customValue": {"id": "cv_new_01", **(body or {})}}
        if method == "GET" and path == "/oauth/static/scopes":
            return {"scopes": list(CRITICAL_ACCOUNT_ADMIN_V2_SCOPES) + ["wallet.readonly"]}
        if method == "POST" and path.startswith("/marketplace/private-integration/location/"):
            return {
                "_id": "pit_created_99",
                "name": (body or {}).get("name", "Agent PIT"),
                "activeToken": "pit-us-test-1234-5678-abcdef123456",
                "scopes": (body or {}).get("scopes", []),
            }
        if method == "DELETE" and "/marketplace/private-integration/location/" in path and "/integration/" in path:
            return {"success": True}
        if method == "POST" and path == "/locations/":
            assert body is not None
            if "firstName" in body or "lastName" in body:
                raise HighLevelError(
                    "HighLevel backend HTTP 422 on POST /locations/; firstName/lastName not allowed."
                )
            new_id = f"loc_cloned_{len(self.locations) + 1:04d}"
            init_mode = self.new_location_initial_saas_mode
            init_cus = self.new_location_initial_stripe_customer_id
            saas_cfg: dict = {
                "saasMode": init_mode,
                "twilioRebilling": {"enabled": False, "markup": 5},
                "mailgunRebilling": {"enabled": False, "markup": 5},
            }
            if init_cus:
                saas_cfg["stripeCustomerId"] = init_cus
            new_loc = {
                "id": new_id,
                "_id": new_id,
                "name": body["name"],
                "email": body.get("email"),
                "country": body.get("country", "NL"),
                "timezone": body.get("timezone", "Europe/Amsterdam"),
                "companyId": self.company_id,
                "settings": {
                    "saasSettings": saas_cfg,
                },
                "reseller": {"active": True},
                "permissions": dict(UNNERFED_LOCATION_PERMISSIONS),
            }
            self.locations[new_id] = new_loc
            meta_doc: dict = {
                "locationId": new_id,
                "companyId": self.company_id,
                "saasMode": init_mode,
                "paymentPendingReason": "REBILLING" if init_mode == "setup_pending" else None,
                "attachedRebillingConfig": {
                    "Phone": {"enabled": True, "markup": 5},
                    "Email": {"enabled": True, "markup": 5},
                },
                "twilioRebilling": {"enabled": False, "markup": 5},
                "mailgunRebilling": {"enabled": False, "markup": 5},
            }
            if init_cus:
                meta_doc["stripeCustomerId"] = init_cus
            self.location_metadata[new_id] = meta_doc
            self.saas_billing_v2[new_id] = {
                k: {"enabled": init_mode in {"activated", "setup_pending"}, "optIn": True, "markup": 5}
                for k in SAAS_BILLING_V2_KEYS
            }
            self.workflows_by_loc[new_id] = [
                {"id": "wf_clone_01", "name": "Cloned Workflow", "status": "published", "version": 1}
            ]
            self.smtp_blocked[new_id] = False
            return {"location": new_loc}
        if method == "GET" and path.startswith("/workflow/") and path.count("/") == 3:
            _, _, lid, wid = path.split("/")
            return {
                "_id": wid,
                "name": "OldBrand Meta CAPI Lead",
                "status": "draft",
                "version": 1,
                "locationId": lid,
                "workflowData": {
                    "triggers": [{"id": "trg_01", "name": "Form Submitted", "type": "form_submission"}],
                    "templates": [
                        {
                            "id": "stp_email_01",
                            "name": "Welcome Email",
                            "type": "email",
                            "attributes": {
                                "from_name": "Mike van OldBrand",
                                "from_email": "info@mail.oldbrand.nl",
                                "subject": "Welcome to OldBrand",
                                "preHeader": "Personal note from OldBrand",
                            },
                        },
                        {
                            "id": "stp_capi_01",
                            "name": "Meta CAPI Lead",
                            "type": "facebook_conversion_api",
                            "attributes": {
                                "pixel_id": "2339635620171477",
                                "access_token": "EAAQplTDtestsecret1234567890",
                                "event_name": "Lead",
                            },
                        },
                    ],
                },
                "settings": {},
            }
        if method == "PUT" and path.startswith("/workflow/") and path.count("/") == 3 and not path.endswith("/change-status"):
            _, _, lid, wid = path.split("/")
            return {"_id": wid, "locationId": lid, "version": 2, **(body or {})}
        if method == "POST" and path == "/snapshots/share/v2/link":
            return {"shareLink": "https://affiliates.gohighlevel.com/?fp_ref=test&share=snap_master_01"}
        raise HighLevelError(f"Unhandled mock backend route: {method} {path}")


class GovernanceTests(unittest.TestCase):
    def test_rebilling_multiplier_math_and_stripe_shield(self) -> None:
        self.assertEqual(markup_to_multiplier(5), 1.05)
        self.assertEqual(markup_to_multiplier(0), 1.0)
        self.assertEqual(multiplier_to_markup(1.05), 5)
        self.assertEqual(multiplier_to_markup(1.0), 0)

        res_safe = rebilling_audit(wallet_topup_usd=10.0, markup=5, location_id="loc_12345678")
        self.assertEqual(res_safe["ui_multiplier"], 1.05)
        self.assertEqual(res_safe["stripe_processing_fee_usd"], 0.59)
        self.assertEqual(res_safe["agency_received_after_stripe_usd"], 9.41)
        self.assertEqual(res_safe["wholesale_usage_unlocked_usd"], 9.5238)
        self.assertEqual(res_safe["agency_net_after_stripe_and_usage_usd"], -0.1138)
        self.assertFalse(res_safe["agency_loss_risk"])
        self.assertIn("saas_billing_v2", res_safe["four_store_sync_blueprint"])
        self.assertIn("twilio_rebilling", res_safe["four_store_sync_blueprint"])
        self.assertIn("mailgun_rebilling", res_safe["four_store_sync_blueprint"])
        self.assertIn("location_metadata", res_safe["four_store_sync_blueprint"])

        res_zero = rebilling_audit(wallet_topup_usd=10.0, markup=0, location_id="loc_12345678")
        self.assertEqual(res_zero["ui_multiplier"], 1.0)
        self.assertEqual(res_zero["agency_net_after_stripe_and_usage_usd"], -0.59)
        self.assertTrue(res_zero["agency_loss_risk"])
        self.assertIn("WARNING", res_zero["recommendation"])

    def test_scope_audit_mutual_exclusions_and_worker_inheritance(self) -> None:
        audit = scope_audit(
            role="admin",
            account_type="account",
            current_scopes=["contacts.write", "workflows.readonly", "workflows.write"],
            creator_scopes=["contacts.write", "opportunities.write"],
        )
        self.assertEqual(audit["required_update_source"], "agency_team")
        self.assertEqual(audit["recommended_v2_scope_count"], 130)
        self.assertNotIn("workflows.readonly", audit["recommended_v2_scopes"])
        self.assertNotIn("campaigns.readonly", audit["recommended_v2_scopes"])
        self.assertIn("workflows.readonly + workflows.write", audit["mutual_exclusion_conflicts"])
        self.assertIn("campaigns.write", audit["missing_v2_scopes_on_user"])
        self.assertIn("workflows.write", audit["worker_inheritance_stripped_scopes"])
        self.assertTrue(audit["unnerfed_v1_permissions"]["botService"])
        self.assertFalse(audit["unnerfed_v1_permissions"]["adPublishingReadOnly"])

    def test_smtp_audit_two_level_unlock(self) -> None:
        res = smtp_audit(
            company_id="cmp_12345678",
            location_id="loc_12345678",
            company_block_add_smtp=False,
            location_block_add_smtp=False,
        )
        self.assertIs(res["add_service_button_unlocked"], True)
        self.assertEqual(
            res["agency_unlock_request"]["path"],
            "/email-isv/Setting/feature/company/cmp_12345678",
        )
        self.assertEqual(
            res["location_unlock_request"]["path"],
            "/email-isv/Setting/feature/location/loc_12345678",
        )

    def test_dashboard_permission_audit(self) -> None:
        res_locked = dashboard_permission_audit(
            location_id="loc_12345678",
            dashboard_id="dash_12345678",
            current_permissions=[
                {"role": "agency_user", "permission": "full"},
                {"role": "account_user", "permission": "read"},
            ],
        )
        self.assertFalse(res_locked["account_admin_full_verified"])
        self.assertFalse(res_locked["account_user_full_verified"])
        self.assertEqual(
            res_locked["unlock_request"]["payload"]["permissionAccess"],
            list(DEFAULT_DASHBOARD_PERMISSION_ACCESS),
        )

        res_unlocked = dashboard_permission_audit(
            location_id="loc_12345678",
            dashboard_id="dash_12345678",
            current_permissions=list(DEFAULT_DASHBOARD_PERMISSION_ACCESS),
        )
        self.assertTrue(res_unlocked["account_admin_full_verified"])
        self.assertTrue(res_unlocked["account_user_full_verified"])


class TransportAndSafetyTests(unittest.TestCase):
    def test_valid_id_and_client_bounds(self) -> None:
        self.assertEqual(valid_id("loc_12345678"), "loc_12345678")
        with self.assertRaises(HighLevelError):
            valid_id("bad/id")
        with self.assertRaises(HighLevelError):
            Client(token="short", location_id="loc_12345678")
        with self.assertRaises(HighLevelError):
            Client(token="pit-valid-token-value-12345", location_id="")

        client = Client(token="pit-valid-token-value-12345", location_id="loc_12345678")
        self.assertEqual(client.auth_kind, "pit")
        with self.assertRaises(HighLevelError):
            client.request("GET", "/arbitrary/endpoint")
        with self.assertRaises(HighLevelError):
            client.request("POST", "/workflows/", body={})

    def test_backend_client_bounds(self) -> None:
        bclient = BackendClient(token_id="eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.valid.token", company_id="cmp_12345678")
        self.assertEqual(bclient.token_source, "env:GHL_TOKEN_ID")
        with self.assertRaises(HighLevelError):
            bclient.request("GET", "/arbitrary/internal/path")
        with self.assertRaises(HighLevelError):
            bclient.request("POST", "/locations/search", body={})

    def test_no_redirect_refuses_forwarding(self) -> None:
        handler = NoRedirect()
        with self.assertRaises(HighLevelError):
            handler.redirect_request(None, None, 302, "Found", {}, "https://example.com")

    def test_http_error_sanitizes_provider_body(self) -> None:
        client = Client(token="pit-valid-token-value-12345", location_id="loc_12345678")
        err = urllib.error.HTTPError(
            url="https://services.leadconnectorhq.com/locations/loc_12345678",
            code=401,
            msg="Unauthorized",
            hdrs={"x-ratelimit-remaining": "95"},
            fp=io.BytesIO(b'{"secret":"should-never-appear"}'),
        )
        with patch.object(client.opener, "open", side_effect=err):
            with self.assertRaises(HighLevelError) as ctx:
                client.request("GET", "/locations/loc_12345678")
        self.assertNotIn("should-never-appear", str(ctx.exception))
        self.assertEqual(client.last_rate_limits.get("burst_remaining"), 95)


class AgencyBackendControlTests(unittest.TestCase):
    def test_agency_audit_and_unlock_dashboards_and_sync_locations(self) -> None:
        fb = FakeBackendClient()
        # Simulate a nerfed user missing forms.write
        fb.users["usr_primary_1234"]["scopes"] = [
            s for s in fb.users["usr_primary_1234"]["scopes"] if s != "forms.write"
        ]

        # Initial audit should detect nerfed location flags, nerfed user, out-of-sync plus-alias, locked dashboard, locked SMTP, and rebilling drift
        audit_before = live_agency_audit(fb)
        self.assertFalse(audit_before["ok"])
        layers = [issue["layer"] for issue in audit_before["issues"]]
        self.assertIn("location_permissions", layers)
        self.assertIn("user_scopes", layers)
        self.assertIn("user_alias_sync", layers)
        self.assertIn("dashboard_rbac", layers)
        self.assertIn("custom_smtp_lock", layers)
        self.assertIn("rebilling_config", layers)

        # Unnerf location feature flags via preview + apply
        loc_plan = make_location_unnerf_plan(fb, all_locations=True)
        self.assertEqual(loc_plan["target_count"], 1)
        self.assertFalse(loc_plan["targets"][0]["already_healthy"])
        loc_applied = apply_location_unnerf_plan(fb, loc_plan, confirm_plan=loc_plan["sha256"])
        self.assertTrue(loc_applied["verified"])

        # Sync 4-store rebilling via preview + apply
        reb_plan = make_rebilling_sync_plan(fb, all_locations=True, markup=5)
        self.assertEqual(reb_plan["target_count"], 1)
        self.assertFalse(reb_plan["targets"][0]["already_healthy"])
        reb_applied = apply_rebilling_sync_plan(fb, reb_plan, confirm_plan=reb_plan["sha256"])
        self.assertTrue(reb_applied["verified"])

        # Unnerf user via preview + apply
        unnerf_plan = make_user_unnerf_plan(fb, user_id="usr_primary_1234")
        self.assertFalse(unnerf_plan["already_healthy"])
        unnerf_applied = apply_user_unnerf_plan(
            fb,
            unnerf_plan,
            confirm_user="usr_primary_1234",
            confirm_plan=unnerf_plan["sha256"],
        )
        self.assertTrue(unnerf_applied["verified"])

        # Unlock Custom SMTP via preview + apply
        smtp_plan = make_smtp_unlock_plan(fb, all_locations=True)
        self.assertEqual(smtp_plan["target_count"], 1)
        smtp_applied = apply_smtp_unlock_plan(fb, smtp_plan, confirm_plan=smtp_plan["sha256"])
        self.assertTrue(smtp_applied["verified"])

        # Unlock default dashboards via preview + apply
        dash_plan = make_unlock_dashboards_plan(fb, all_locations=True)
        self.assertEqual(dash_plan["target_count"], 1)
        self.assertFalse(dash_plan["targets"][0]["already_healthy"])
        dash_applied = apply_unlock_dashboards_plan(fb, dash_plan, confirm_plan=dash_plan["sha256"])
        self.assertTrue(dash_applied["verified"])

        # Sync primary user locationIds from plus-alias via preview + apply
        sync_plan = make_user_sync_locations_plan(
            fb,
            user_id="usr_primary_1234",
            from_user_id="usr_alias_1234",
        )
        self.assertEqual(
            sync_plan["proposed_payload"]["locationIds"],
            ["loc_alpha_1234", "loc_beta_5678"],
        )
        sync_applied = apply_user_sync_locations_plan(
            fb,
            sync_plan,
            confirm_user="usr_primary_1234",
            confirm_plan=sync_plan["sha256"],
        )
        self.assertTrue(sync_applied["verified"])

        # Re-run live agency audit: all 5 layers now pass with 0 issues
        audit_after = live_agency_audit(fb)
        self.assertTrue(audit_after["ok"])
        self.assertEqual(audit_after["summary"]["issue_count"], 0)

        # Verify pit-list, email-domains, and rebilling-status
        pits = list_private_integrations(fb, location_id="loc_alpha_1234")
        self.assertEqual(pits["count"], 1)
        self.assertEqual(pits["private_integrations"][0]["id"], "pit_01")

        domains = inspect_email_domains(fb, location_id="loc_alpha_1234")
        self.assertEqual(len(domains["dedicated_domains"]), 1)
        self.assertFalse(domains["block_add_smtp"])

        reb_status = inspect_rebilling_status(fb, location_id="loc_alpha_1234")
        self.assertTrue(reb_status["ok"])

    def test_snapshots_v2_bulk_workflow_status_and_full_unnerf(self) -> None:
        fb = FakeBackendClient()

        # 1. List and inspect V2 snapshots
        snaps = list_agency_snapshots(fb)
        self.assertEqual(snaps["count"], 1)
        self.assertEqual(snaps["snapshots"][0]["id"], "snap_master_01")

        inspected = inspect_agency_snapshot(fb, snapshot_id="snap_master_01")
        self.assertEqual(inspected["total_asset_count"], 3)
        self.assertEqual(inspected["default_dashboard_id"], "dash_default_1234")

        # 2. Create and refresh V2 snapshots
        cr_plan = make_snapshot_create_plan(fb, name="Clone Snapshot", location_id="loc_alpha_1234")
        cr_app = apply_snapshot_create_plan(fb, cr_plan, confirm_plan=cr_plan["sha256"], wait=True)
        self.assertTrue(cr_app["verified"])
        self.assertEqual(cr_app["snapshot_id"], "snap_created_02")

        rf_plan = make_snapshot_refresh_plan(fb, snapshot_id="snap_master_01")
        rf_app = apply_snapshot_refresh_plan(fb, rf_plan, confirm_plan=rf_plan["sha256"], wait=True)
        self.assertTrue(rf_app["verified"])
        self.assertEqual(rf_app["after_snapshot_version"], 2)

        # 3. Push snapshot into loc_alpha_1234 with automatic workflow drafting and dashboard unlocking
        with self.assertRaises(HighLevelError):
            make_snapshot_push_plan(fb, snapshot_id="snap_master_01", location_ids=["loc_source_0001"])

        push_plan = make_snapshot_push_plan(
            fb,
            snapshot_id="snap_master_01",
            location_ids=["loc_alpha_1234"],
            draft_workflows=True,
            unlock_dashboards=True,
        )
        self.assertEqual(push_plan["target_location_count"], 1)
        push_app = apply_snapshot_push_plan(fb, push_plan, confirm_plan=push_plan["sha256"], wait=True)
        self.assertTrue(push_app["verified"])
        self.assertTrue(push_app["workflow_draft_results"][0]["all_workflows_draft"])
        self.assertEqual(push_app["dashboard_unlock_results"][0]["permission_map"]["account_admin"], "full")

        # 4. 1-command 5-layer full un-nerf
        full_plan = make_location_full_unnerf_plan(
            fb,
            location_id="loc_alpha_1234",
            email="member@example.com",
            markup=5,
        )
        self.assertEqual(len(full_plan["layers"]["layer_2_user_scopes"]), 2)
        full_app = apply_location_full_unnerf_plan(fb, full_plan, confirm_plan=full_plan["sha256"])
        self.assertTrue(full_app["verified"])

        # 5. Clone readiness & brand-leak audit via BackendClient
        clone_aud = inspect_location_clone_audit(
            fb,
            location_id="loc_alpha_1234",
            brand_terms=["oldbrand"],
        )
        self.assertTrue(clone_aud["ok"])
        self.assertTrue(clone_aud["all_workflows_draft"])
        self.assertGreaterEqual(clone_aud["brand_match_count"], 5)
        self.assertEqual(len(clone_aud["integration_risk_workflows"]), 1)

        # 6. Bulk workflow status switch back to published via CLI execute
        args_wf_prev = parser().parse_args(["workflow-bulk-status", "--location-id", "loc_alpha_1234", "--status", "published"])
        prev_res = execute(args_wf_prev, backend_factory=lambda **_: fb)
        self.assertEqual(prev_res["mode"], "preview")
        args_wf_app = parser().parse_args([
            "workflow-bulk-status",
            "--location-id",
            "loc_alpha_1234",
            "--status",
            "published",
            "--apply",
            "--confirm-plan",
            prev_res["plan"]["sha256"],
        ])
        app_res = execute(args_wf_app, backend_factory=lambda **_: fb)
        self.assertTrue(app_res["verified"])
        self.assertEqual(app_res["results"][0]["after_published_count"], 2)


class CrmAndMutationTests(unittest.TestCase):
    def test_contacts_pii_lean_default_vs_full(self) -> None:
        fake = FakeClient()
        lean = search_contacts(fake, full=False)
        self.assertEqual(lean["pii_mode"], "lean")
        self.assertNotIn("email", lean["contacts"][0])
        self.assertNotIn("phone", lean["contacts"][0])

        full = search_contacts(fake, full=True)
        self.assertEqual(full["pii_mode"], "full")
        self.assertEqual(full["contacts"][0]["email"], "jane@example.com")

    def test_custom_value_create_update_delete_lifecycle(self) -> None:
        fake = FakeClient()

        # 1. Create preview + apply
        create_plan = make_custom_value_plan(fake, name="Booking Link", value="https://example.com/book")
        self.assertEqual(create_plan["action"], "create")
        self.assertIsNone(create_plan["before"])

        with self.assertRaises(HighLevelError):
            apply_custom_value_plan(
                fake,
                create_plan,
                confirm_location="wrong_location_id",
                confirm_plan=create_plan["sha256"],
            )
        with self.assertRaises(HighLevelError):
            apply_custom_value_plan(
                fake,
                create_plan,
                confirm_location=fake.location_id,
                confirm_plan="0" * 64,
            )

        created = apply_custom_value_plan(
            fake,
            create_plan,
            confirm_location=fake.location_id,
            confirm_plan=create_plan["sha256"],
        )
        self.assertTrue(created["verified"])
        self.assertEqual(created["custom_value_id"], "cv_created_99")

        # 2. Update preview + apply
        update_plan = make_custom_value_plan(
            fake,
            name="Booking Link",
            value="https://example.com/book-v2",
        )
        self.assertEqual(update_plan["action"], "update")
        self.assertEqual(update_plan["custom_value_id"], "cv_created_99")
        updated = apply_custom_value_plan(
            fake,
            update_plan,
            confirm_location=fake.location_id,
            confirm_plan=update_plan["sha256"],
        )
        self.assertTrue(updated["verified"])
        self.assertEqual(updated["readback"]["value"], "https://example.com/book-v2")

        # 3. Delete preview + apply
        delete_plan = make_custom_value_plan(
            fake,
            name="Booking Link",
            custom_value_id="cv_created_99",
            delete=True,
        )
        self.assertEqual(delete_plan["action"], "delete")
        deleted = apply_custom_value_plan(
            fake,
            delete_plan,
            confirm_location=fake.location_id,
            confirm_plan=delete_plan["sha256"],
        )
        self.assertTrue(deleted["verified"])

    def test_v2_and_v3_crm_ai_objects_funnels_workflows(self) -> None:
        fake = FakeClient()

        tags = list_tags(fake)
        self.assertEqual(tags["count"], 1)
        self.assertEqual(tags["tags"][0]["name"], "vip")

        funnels = list_funnels(fake, include_redirects=True)
        self.assertEqual(funnels["count"], 1)
        self.assertEqual(len(funnels["redirects"]), 1)

        objs = list_objects(fake)
        self.assertEqual(objs["count"], 1)
        self.assertEqual(objs["objects"][0]["key"], "custom_objects.vehicles")

        recs = search_object_records(fake, object_key="custom_objects.vehicles")
        self.assertEqual(recs["count"], 1)

        assocs = list_associations(fake)
        self.assertEqual(assocs["count"], 1)

        v_agents = list_voice_ai_agents(fake)
        self.assertEqual(v_agents["count"], 1)
        self.assertEqual(v_agents["agents"][0]["name"], "Receptionist")

        v_calls = list_voice_ai_calls(fake)
        self.assertEqual(v_calls["count"], 1)

        c_agents = list_conversation_ai_agents(fake)
        self.assertEqual(c_agents["count"], 1)
        self.assertEqual(c_agents["agents"][0]["name"], "Support Bot")

        steps = list_workflow_step_types(fake)
        self.assertEqual(len(steps["step_types"]), 1)

        wf_def = inspect_workflow_definition(fake, workflow_id="wf_12345678")
        self.assertEqual(wf_def["workflow_id"], "wf_12345678")

        wf_logs = list_workflow_logs(fake, workflow_id="wf_12345678")
        self.assertEqual(len(wf_logs["logs"]), 1)

        wf_val = validate_workflow_definition(fake, definition={"steps": []})
        self.assertTrue(wf_val["validation"]["valid"])

        wf_plan = make_workflow_status_plan(fake, workflow_id="wf_12345678", status="published")
        self.assertEqual(wf_plan["proposed"]["status"], "published")
        wf_applied = apply_workflow_status_plan(
            fake,
            wf_plan,
            confirm_location=fake.location_id,
            confirm_plan=wf_plan["sha256"],
        )
        self.assertTrue(wf_applied["verified"])

        # Subaccount audit, calendar slots, tag CRUD, contact upsert/tag/note, opportunity update
        sub_aud = subaccount_audit(fake)
        self.assertTrue(sub_aud["ok"])
        self.assertEqual(sub_aud["summary"]["pipelines"], 1)

        slots = list_calendar_free_slots(fake, calendar_id="cal_12345678", start_date="2026-11-01", end_date="2026-11-02")
        self.assertIn("2026-11-01", slots["slots"])

        t_plan = make_tag_plan(fake, name="new-lead")
        self.assertEqual(t_plan["action"], "create")
        t_app = apply_tag_plan(fake, t_plan, confirm_location=fake.location_id, confirm_plan=t_plan["sha256"])
        self.assertTrue(t_app["verified"])
        td_plan = make_tag_plan(fake, name="new-lead", tag_id="tag_created_99", delete=True)
        td_app = apply_tag_plan(fake, td_plan, confirm_location=fake.location_id, confirm_plan=td_plan["sha256"])
        self.assertTrue(td_app["verified"])

        cu_plan = make_contact_upsert_plan(fake, email="jane@example.com", first_name="Jane", tags=["vip"])
        cu_app = apply_contact_upsert_plan(fake, cu_plan, confirm_location=fake.location_id, confirm_plan=cu_plan["sha256"])
        self.assertTrue(cu_app["verified"])

        ct_plan = make_contact_tag_plan(fake, contact_id="cnt_12345678", tags=["hot-lead"])
        ct_app = apply_contact_tag_plan(fake, ct_plan, confirm_location=fake.location_id, confirm_plan=ct_plan["sha256"])
        self.assertTrue(ct_app["verified"])
        self.assertIn("hot-lead", ct_app["tags"])

        cn_plan = make_contact_note_plan(fake, contact_id="cnt_12345678", body="Spoke on discovery call.")
        cn_app = apply_contact_note_plan(fake, cn_plan, confirm_location=fake.location_id, confirm_plan=cn_plan["sha256"])
        self.assertTrue(cn_app["verified"])

        ou_plan = make_opportunity_update_plan(fake, opportunity_id="opp_12345678", status="won", monetary_value=2500.0)
        ou_app = apply_opportunity_update_plan(fake, ou_plan, confirm_location=fake.location_id, confirm_plan=ou_plan["sha256"])
        self.assertTrue(ou_app["verified"])
        self.assertEqual(ou_app["readback"]["status"], "won")
        self.assertEqual(ou_app["readback"]["monetaryValue"], 2500.0)

        em_tmps = list_email_templates(fake)
        self.assertEqual(em_tmps["count"], 1)
        self.assertEqual(em_tmps["email_templates"][0]["name"], "Welcome OldBrand Email")

        t_links = list_trigger_links(fake)
        self.assertEqual(t_links["count"], 1)
        self.assertEqual(t_links["links"][0]["name"], "OldBrand CTA")

        reb_aud = subaccount_rebrand_audit(fake, brand_terms=["oldbrand"])
        self.assertTrue(reb_aud["all_workflows_draft"])
        self.assertGreaterEqual(reb_aud["brand_match_count"], 2)

        mat = inspect_profiles_matrix(profiles=["alpha", "beta"], client_factory=lambda profile=None: FakeClient(location_id=f"loc_{profile}_12345"))
        self.assertTrue(mat["ok"])
        self.assertEqual(mat["profile_count"], 2)

    def test_cli_offline_doctor_and_confirmation_guards(self) -> None:
        args = parser().parse_args(["doctor"])
        res = execute(args)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "offline")

        args_bad = parser().parse_args(["custom-value-upsert", "--name", "X", "--value", "Y", "--apply"])
        with self.assertRaises(HighLevelError):
            execute(args_bad, client_factory=FakeClient)

        args_bad_dash = parser().parse_args(["unlock-dashboards", "--all-locations", "--apply"])
        with self.assertRaises(HighLevelError):
            execute(args_bad_dash, backend_factory=FakeBackendClient)

        args_live = parser().parse_args(["live-audit"])
        res_live = execute(args_live, backend_factory=FakeBackendClient)
        self.assertFalse(res_live["ok"])

        buf = io.StringIO()
        with patch("sys.stdout", buf):
            rc = main(["rebilling-audit", "--markup", "5"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["ui_multiplier"], 1.05)

    def test_v034_subaccount_and_agency_superpowers(self) -> None:
        fake = FakeClient()
        bclient = FakeBackendClient()

        # 1. Subaccount profile set / use / delete in temp config file
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_file = Path(tmpdir) / "config.json"
            pit_file = Path(tmpdir) / "pit.txt"
            pit_file.write_text("pit-us-valid-token-999999\n", encoding="utf-8")
            with patch.dict(os.environ, {"GHL_CONFIG_FILE": str(cfg_file)}, clear=False):
                with self.assertRaises(HighLevelError):
                    execute(
                        parser().parse_args([
                            "subaccount-profile-set",
                            "--profile-name", "klant-a",
                            "--location-id", "loc_klant_a_1234",
                            "--pit", "pit-us-valid-token-999999",
                        ])
                    )
                res_set = execute(
                    parser().parse_args([
                        "subaccount-profile-set",
                        "--profile-name", "klant-a",
                        "--location-id", "loc_klant_a_1234",
                        "--pit", f"@{pit_file}",
                        "--name", "Klant A",
                        "--set-default",
                    ])
                )
                self.assertEqual(res_set["profile"], "klant-a")
                self.assertEqual(res_set["default_profile"], "klant-a")

                res_del = execute(
                    parser().parse_args(["subaccount-profile-delete", "--profile-name", "klant-a"])
                )
                self.assertEqual(res_del["deleted_profile"], "klant-a")

        # 2. Subaccount update & atomic subaccount-rebrand via GHL_PIT
        su_prev = execute(
            parser().parse_args(["subaccount-update", "--name", "New Client Co", "--website", "https://newclient.nl"]),
            client_factory=lambda: fake,
        )
        self.assertEqual(su_prev["mode"], "preview")
        su_app = execute(
            parser().parse_args([
                "subaccount-update",
                "--name", "New Client Co",
                "--website", "https://newclient.nl",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", su_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(su_app["verified"])

        sr_prev = execute(
            parser().parse_args([
                "subaccount-rebrand",
                "--name", "NewBrand NL",
                "--replace-from", "oldbrand,example.com",
                "--replace-to", "newbrand,newbrand.nl",
                "--custom-values-json", '{"Support Email": "info@newbrand.nl"}',
            ]),
            client_factory=lambda: fake,
        )
        self.assertEqual(sr_prev["mode"], "preview")
        self.assertGreaterEqual(sr_prev["plan"]["summary"]["trigger_links_changed"], 1)
        sr_app = execute(
            parser().parse_args([
                "subaccount-rebrand",
                "--name", "NewBrand NL",
                "--replace-from", "oldbrand,example.com",
                "--replace-to", "newbrand,newbrand.nl",
                "--custom-values-json", '{"Support Email": "info@newbrand.nl"}',
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", sr_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(sr_app["verified"])

        # 3. Custom field, trigger link, calendar update, conversation messages & send
        cf_prev = execute(
            parser().parse_args(["custom-field-upsert", "--name", "VAT Number", "--data-type", "TEXT"]),
            client_factory=lambda: fake,
        )
        cf_app = execute(
            parser().parse_args([
                "custom-field-upsert",
                "--name", "VAT Number",
                "--data-type", "TEXT",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", cf_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(cf_app["verified"])

        tl_prev = execute(
            parser().parse_args(["trigger-link-upsert", "--name", "Intake Link", "--redirect-to", "https://newbrand.nl/intake"]),
            client_factory=lambda: fake,
        )
        tl_app = execute(
            parser().parse_args([
                "trigger-link-upsert",
                "--name", "Intake Link",
                "--redirect-to", "https://newbrand.nl/intake",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", tl_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(tl_app["verified"])

        cal_prev = execute(
            parser().parse_args(["calendar-update", "--calendar-id", "cal_12345678", "--name", "Strategy Call", "--active"]),
            client_factory=lambda: fake,
        )
        cal_app = execute(
            parser().parse_args([
                "calendar-update",
                "--calendar-id", "cal_12345678",
                "--name", "Strategy Call",
                "--active",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", cal_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(cal_app["verified"])

        msgs = execute(
            parser().parse_args(["conversation-messages", "--conversation-id", "conv_12345678"]),
            client_factory=lambda: fake,
        )
        self.assertEqual(msgs["count"], 1)

        cs_prev = execute(
            parser().parse_args(["conversation-send", "--contact-id", "cnt_12345678", "--type", "SMS", "--message", "Hello!"]),
            client_factory=lambda: fake,
        )
        cs_app = execute(
            parser().parse_args([
                "conversation-send",
                "--contact-id", "cnt_12345678",
                "--type", "SMS",
                "--message", "Hello!",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", cs_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(cs_app["verified"])

        # 4. Agency PIT create & delete, location-rebrand, and 1-command location-batch-clone
        pit_prev = execute(
            parser().parse_args(["pit-create", "--location-id", "loc_alpha_1234", "--name", "Agent PIT"]),
            backend_factory=lambda company_id=None: bclient,
        )
        pit_app = execute(
            parser().parse_args([
                "pit-create",
                "--location-id", "loc_alpha_1234",
                "--name", "Agent PIT",
                "--apply",
                "--confirm-plan", pit_prev["plan"]["sha256"],
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(pit_app["verified"])

        pdel_prev = execute(
            parser().parse_args(["pit-delete", "--location-id", "loc_alpha_1234", "--integration-id", "pit_01____"]),
            backend_factory=lambda company_id=None: bclient,
        )
        pdel_app = execute(
            parser().parse_args([
                "pit-delete",
                "--location-id", "loc_alpha_1234",
                "--integration-id", "pit_01____",
                "--apply",
                "--confirm-plan", pdel_prev["plan"]["sha256"],
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(pdel_app["verified"])

        lreb_prev = execute(
            parser().parse_args([
                "location-rebrand",
                "--location-id", "loc_alpha_1234",
                "--name", "Alpha Rebranded",
                "--replace-from", "oldbrand",
                "--replace-to", "alphabrand",
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        lreb_app = execute(
            parser().parse_args([
                "location-rebrand",
                "--location-id", "loc_alpha_1234",
                "--name", "Alpha Rebranded",
                "--replace-from", "oldbrand",
                "--replace-to", "alphabrand",
                "--apply",
                "--confirm-plan", lreb_prev["plan"]["sha256"],
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(lreb_app["verified"])

        bclone_prev = execute(
            parser().parse_args([
                "location-batch-clone",
                "--source-location-id", "loc_alpha_1234",
                "--snapshot-id", "snap_master_01",
                "--names", "Clone A,Clone B",
                "--assign-email", "member@example.com",
                "--create-pits",
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(bclone_prev["plan"]["target_count"], 2)
        bclone_app = execute(
            parser().parse_args([
                "location-batch-clone",
                "--source-location-id", "loc_alpha_1234",
                "--snapshot-id", "snap_master_01",
                "--names", "Clone A,Clone B",
                "--assign-email", "member@example.com",
                "--create-pits",
                "--apply",
                "--confirm-plan", bclone_prev["plan"]["sha256"],
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(bclone_app["verified"])
        self.assertEqual(len(bclone_app["created_locations"]), 2)
        self.assertEqual(len(bclone_app["created_pits"]), 2)

        # 5. Agency workflow X-Ray, workflow-steps-rebrand, and snapshot-share-link
        xray_res = execute(
            parser().parse_args([
                "agency-workflow-xray",
                "--location-id", "loc_alpha_1234",
                "--brand-terms", "oldbrand,2339635620171477",
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(xray_res["workflow_count"], 2)
        self.assertGreaterEqual(xray_res["brand_match_count"], 4)
        self.assertEqual(xray_res["capi_pixel_ids"], ["2339635620171477"])

        wfs_prev = execute(
            parser().parse_args([
                "workflow-steps-rebrand",
                "--location-id", "loc_alpha_1234",
                "--replace-from", "OldBrand,oldbrand.nl",
                "--replace-to", "NewBrand,newbrand.nl",
                "--pixel-id", "999888777666",
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(wfs_prev["mode"], "preview")
        self.assertEqual(wfs_prev["plan"]["workflows_to_update"], 2)
        wfs_app = execute(
            parser().parse_args([
                "workflow-steps-rebrand",
                "--location-id", "loc_alpha_1234",
                "--replace-from", "OldBrand,oldbrand.nl",
                "--replace-to", "NewBrand,newbrand.nl",
                "--pixel-id", "999888777666",
                "--apply",
                "--confirm-plan", wfs_prev["plan"]["sha256"],
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(wfs_app["verified"])
        self.assertEqual(wfs_app["workflows_updated"], 2)

        sh_prev = execute(
            parser().parse_args([
                "snapshot-share-link",
                "--snapshot-id", "snap_master_01",
                "--share-type", "permanent_link",
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        sh_app = execute(
            parser().parse_args([
                "snapshot-share-link",
                "--snapshot-id", "snap_master_01",
                "--share-type", "permanent_link",
                "--apply",
                "--confirm-plan", sh_prev["plan"]["sha256"],
            ]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(sh_app["verified"])
        self.assertIn("share=snap_master_01", sh_app["share_link"])

        # 6. Second-wave sub-account commands (users, notes, tasks, calendar-events, appointment, medias, products, invoices, transactions, blogs)
        u_sub = execute(parser().parse_args(["subaccount-users"]), client_factory=lambda: fake)
        self.assertEqual(u_sub["count"], 1)

        c_notes = execute(parser().parse_args(["contact-notes", "--contact-id", "cnt_12345678"]), client_factory=lambda: fake)
        self.assertEqual(c_notes["count"], 1)

        c_tasks = execute(parser().parse_args(["contact-tasks", "--contact-id", "cnt_12345678"]), client_factory=lambda: fake)
        self.assertEqual(c_tasks["count"], 1)

        ctk_prev = execute(
            parser().parse_args(["contact-task-upsert", "--contact-id", "cnt_12345678", "--title", "Send proposal"]),
            client_factory=lambda: fake,
        )
        ctk_app = execute(
            parser().parse_args([
                "contact-task-upsert",
                "--contact-id", "cnt_12345678",
                "--title", "Send proposal",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", ctk_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(ctk_app["verified"])

        cal_evs = execute(parser().parse_args(["calendar-events"]), client_factory=lambda: fake)
        self.assertEqual(cal_evs["count"], 1)

        ap_prev = execute(
            parser().parse_args([
                "appointment-create",
                "--calendar-id", "cal_12345678",
                "--contact-id", "cnt_12345678",
                "--start-time", "2026-12-01T14:00:00Z",
                "--title", "Intake Call",
            ]),
            client_factory=lambda: fake,
        )
        ap_app = execute(
            parser().parse_args([
                "appointment-create",
                "--calendar-id", "cal_12345678",
                "--contact-id", "cnt_12345678",
                "--start-time", "2026-12-01T14:00:00Z",
                "--title", "Intake Call",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", ap_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(ap_app["verified"])

        self.assertEqual(execute(parser().parse_args(["medias"]), client_factory=lambda: fake)["count"], 1)
        self.assertEqual(execute(parser().parse_args(["products"]), client_factory=lambda: fake)["count"], 1)
        self.assertEqual(execute(parser().parse_args(["invoices"]), client_factory=lambda: fake)["count"], 1)
        self.assertEqual(execute(parser().parse_args(["transactions"]), client_factory=lambda: fake)["count"], 1)
        self.assertEqual(execute(parser().parse_args(["blogs"]), client_factory=lambda: fake)["count"], 1)

    def test_client_write_allowlist_and_secret_scrubbing(self) -> None:
        from legends_gohighlevel.api import scrub_secrets

        client = Client(token="pit-1234567890abcdef", location_id="loc_12345678")
        allowed_writes = [
            "/locations/loc_12345678",
            "/locations/loc_12345678/customFields",
            "/locations/loc_12345678/customFields/cf_12345678",
            "/locations/loc_12345678/customValues",
            "/locations/loc_12345678/tags",
            "/links/",
            "/links/lnk_12345678",
            "/calendars/cal_12345678",
            "/calendars/events/appointments",
            "/conversations/messages",
            "/contacts/cnt_12345678/tasks",
        ]
        for wp in allowed_writes:
            self.assertTrue(client._allowed_path(wp), f"Expected _allowed_path True for {wp}")
            self.assertTrue(client._allowed_write_path(wp), f"Expected _allowed_write_path True for {wp}")

        self.assertFalse(client._allowed_write_path("/users/"))
        self.assertFalse(client._allowed_write_path("/payments/transactions"))
        self.assertFalse(client._allowed_write_path("/forms/submissions"))
        self.assertFalse(client._allowed_write_path("/surveys/submissions"))
        self.assertTrue(client._allowed_write_path("/products/"))
        self.assertTrue(client._allowed_write_path("/invoices/"))

        raw_err = "Failed with pit-abcdef1234567890 and Bearer secret_token_xyz123 and eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlMTIzNDU="
        scrubbed = scrub_secrets(raw_err)
        self.assertNotIn("pit-abcdef1234567890", scrubbed)
        self.assertNotIn("secret_token_xyz123", scrubbed)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", scrubbed)
        self.assertIn("[REDACTED]", scrubbed)

    def test_a2p_phone_and_preflight_detects_redirect_and_dom_mismatches(self) -> None:
        ph_555 = inspect_a2p_phone("+15125550100")
        self.assertFalse(ph_555["ok"])
        self.assertTrue(ph_555["is_555_placeholder"])
        self.assertEqual(ph_555["area_code"], "512")

        ph_live = inspect_a2p_phone("+15122345678")
        self.assertTrue(ph_live["ok"])
        self.assertFalse(ph_live["is_555_placeholder"])

        legacy_dom = {
            "https://legacy-example.com": {
                "url": "https://legacy-example.com",
                "status": 301,
                "is_redirect": True,
                "redirect_location": "https://example.com/",
                "html": "",
            },
            "/": """
            <html><body>
              <form id="quoteForm">
                <div class="consent-box">
                  <input type="checkbox" id="tcpaConsent" name="tcpaConsent" checked required>
                  <label for="tcpaConsent">
                    By submitting this request, I authorize my matched concrete and metal building crew to contact me via phone calls, text messages, and emails at the number provided. Msg and data rates may apply. Reply STOP to opt out. View our <a href="/privacy-policy">Privacy Policy</a> and <a href="/terms-of-service">Terms</a>.
                  </label>
                </div>
              </form>
            </body></html>
            """,
            "/privacy-policy": """
            <html><body>
              <h2>SMS &amp; Mobile Messaging Compliance</h2>
              <p>No mobile telephone number or SMS opt-in data is ever sold or shared with third parties for independent marketing purposes.</p>
            </body></html>
            """,
            "/terms-of-service": """
            <html><body>
              <h2>Terms of Service</h2>
              <p>By opting in, you consent to receive SMS updates.</p>
            </body></html>
            """,
        }

        audit_fail = a2p_preflight(
            brand_name="Example Concrete & Metal",
            website="https://example.com",
            email="dispatch@example.com",
            phone="+15125550100",
            location_id="loc_test_example_01",
            current_profile={
                "name": "Legacy Concrete Building Quotes",
                "website": "https://legacy-example.com",
                "email": "quotes@legacy-example.com",
                "phone": "+15125550100",
            },
            dom_fixtures=legacy_dom,
            skip_http=True,
        )
        self.assertFalse(audit_fail["ok"])
        profile_codes = {i["code"] for i in audit_fail["profile_audit"]["issues"]}
        self.assertIn("BRAND_NAME_MISMATCH", profile_codes)
        self.assertIn("WEBSITE_DOMAIN_MISMATCH", profile_codes)
        self.assertIn("WEBSITE_IS_REDIRECT_PIPE", profile_codes)
        self.assertIn("EMAIL_DOMAIN_MISMATCH", profile_codes)
        self.assertIn("PHONE_555_PLACEHOLDER", profile_codes)

        dom_codes = {i["code"] for i in audit_fail["dom_audit"]["issues"]}
        self.assertIn("SMS_CHECKBOX_PRECHECKED", dom_codes)
        self.assertIn("SMS_CHECKBOX_REQUIRED", dom_codes)
        self.assertIn("SMS_CONSENT_BUNDLED_CHANNELS", dom_codes)
        self.assertIn("MISSING_PROGRAM_NAME_IN_OPTIN", dom_codes)
        self.assertIn("MISSING_MSG_FREQUENCY_DISCLOSURE", dom_codes)
        self.assertIn("MISSING_STOP_OR_HELP_DISCLOSURE", dom_codes)
        self.assertTrue(audit_fail["dom_audit"]["checks"]["privacy_policy_non_sharing_clause"])

        compliant_dom = {
            "/": audit_fail["dom_audit"]["recommended_optin_html"],
            "/privacy-policy": legacy_dom["/privacy-policy"],
            "/terms-of-service": legacy_dom["/terms-of-service"],
        }
        audit_pass = a2p_preflight(
            brand_name="Example Concrete & Metal",
            website="https://example.com",
            email="dispatch@example.com",
            phone="+15122345678",
            location_id="loc_test_example_01",
            current_profile={
                "name": "Example Concrete & Metal",
                "website": "https://example.com",
                "email": "dispatch@example.com",
                "phone": "+15122345678",
            },
            dom_fixtures=compliant_dom,
            skip_http=True,
        )
        self.assertTrue(audit_pass["ok"])
        self.assertEqual(audit_pass["profile_audit"]["issue_count"], 0)
        self.assertEqual(audit_pass["dom_audit"]["issue_count"], 0)
        self.assertTrue(audit_pass["dom_audit"]["ok"])

    def test_a2p_cli_commands_and_campaign_pack_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            md_path = Path(tmp) / "A2P-Pack.md"
            profile_path = Path(tmp) / "subaccount.json"
            profile_path.write_text(
                json.dumps(
                    {
                        "location_id": "loc_test_example_01",
                        "location_name": "Legacy Concrete Building Quotes",
                        "website": "https://legacy-example.com",
                        "email": "quotes@legacy-example.com",
                        "phone": "+15125550100",
                    }
                ),
                encoding="utf-8",
            )
            pf_res = execute(
                parser().parse_args(
                    [
                        "a2p-preflight",
                        "--location-id",
                        "loc_test_example_01",
                        "--brand-name",
                        "Example Concrete & Metal",
                        "--website",
                        "https://example.com",
                        "--email",
                        "dispatch@example.com",
                        "--location-profile-json",
                        str(profile_path),
                        "--skip-http",
                    ]
                )
            )
            self.assertFalse(pf_res["ok"])
            self.assertGreaterEqual(pf_res["profile_audit"]["issue_count"], 4)

            pack_res = execute(
                parser().parse_args(
                    [
                        "a2p-campaign-pack",
                        "--location-id",
                        "loc_test_example_01",
                        "--brand-name",
                        "Example Concrete & Metal",
                        "--website",
                        "https://example.com",
                        "--email",
                        "dispatch@example.com",
                        "--phone",
                        "+15122345678",
                        "--address",
                        "100 Main St",
                        "--city",
                        "Austin",
                        "--state",
                        "TX",
                        "--postal-code",
                        "78701",
                        "--output-markdown",
                        str(md_path),
                    ]
                )
            )
            self.assertTrue(pack_res["ok"])
            self.assertEqual(len(pack_res["campaign_registration"]["sample_messages"]), 3)
            for msg in pack_res["campaign_registration"]["sample_messages"]:
                self.assertIn("Example Concrete & Metal:", msg)
                self.assertIn("STOP to opt out", msg)
            self.assertTrue(md_path.is_file())
            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("A2P 10DLC 1-Shot Registration Pack: Example Concrete & Metal", md_text)
            self.assertNotIn("\u2014", md_text)
            self.assertNotIn("\u2013", md_text)

            # Overwrite protection without --overwrite
            with self.assertRaises(HighLevelError):
                execute(
                    parser().parse_args(
                        [
                            "a2p-campaign-pack",
                            "--location-id",
                            "loc_test_example_01",
                            "--brand-name",
                            "Example Concrete & Metal",
                            "--website",
                            "https://example.com",
                            "--email",
                            "dispatch@example.com",
                            "--output-markdown",
                            str(md_path),
                        ]
                    )
                )

            bclient = FakeBackendClient()
            tc_before = execute(
                parser().parse_args(
                    [
                        "a2p-trust-center-status",
                        "--location-id",
                        "loc_test_example_01",
                    ]
                ),
                backend_factory=lambda company_id=None: bclient,
            )
            self.assertFalse(tc_before["ok"])
            self.assertFalse(tc_before["lc_phone_subaccount"]["provisioned"])

            stage_args = [
                "a2p-trust-center-stage",
                "--location-id",
                "loc_test_example_01",
                "--brand-name",
                "Example Concrete and Metal",
                "--legal-name",
                "Example Concrete LLC",
                "--ein",
                "12-3456789",
                "--website",
                "https://example.com",
                "--email",
                "dispatch@example.com",
                "--phone",
                "+15122345678",
                "--address",
                "100 Main St",
                "--city",
                "Austin",
                "--state",
                "TX",
                "--postal-code",
                "78701",
                "--rep-first-name",
                "Jane",
                "--rep-last-name",
                "Doe",
                "--rep-email",
                "jane.doe@example.com",
                "--rep-phone",
                "+15122345678",
            ]
            tc_prev = execute(
                parser().parse_args(stage_args),
                backend_factory=lambda company_id=None: bclient,
            )
            self.assertEqual(tc_prev["mode"], "preview")
            self.assertTrue(tc_prev["plan"]["needs_lc_phone_subaccount"])

            tc_app = execute(
                parser().parse_args(
                    stage_args + ["--apply", "--confirm-plan", tc_prev["plan"]["sha256"]]
                ),
                backend_factory=lambda company_id=None: bclient,
            )
            self.assertEqual(tc_app["mode"], "applied")
            self.assertTrue(tc_app["verified"])
            self.assertEqual(tc_app["writes_sent"], 3)
            self.assertTrue(tc_app["status"]["lc_phone_subaccount"]["provisioned"])
            self.assertEqual(tc_app["status"]["business_profile"]["ein"], "12-3456789")
            self.assertEqual(
                tc_app["status"]["business_profile"]["legal_business_name"],
                "Example Concrete LLC",
            )
            self.assertTrue(tc_app["status"]["campaign_draft"]["staged"])

    def test_v035_security_hardening_dns_pinning_and_completed_steps(self) -> None:
        from legends_gohighlevel.governance import _normalize_root_url, _probe_public_url
        from legends_gohighlevel.agency import make_location_create_plan

        with self.assertRaises(HighLevelError):
            _normalize_root_url("http://example.com")
        with self.assertRaises(HighLevelError):
            _normalize_root_url("https://127.0.0.1")
        with self.assertRaises(HighLevelError):
            _normalize_root_url("https://metadata.local")
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("169.254.169.254", 443))]):
            with self.assertRaises(HighLevelError):
                _probe_public_url("https://example.com")
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("100.64.0.1", 443))]):
            with self.assertRaises(HighLevelError):
                _probe_public_url("https://example.com")

        bclient = FakeBackendClient()
        with self.assertRaises(HighLevelError):
            make_location_create_plan(bclient, name="Missing Email Subaccount")


class V038ProvisioningAndRebillingGuardTests(unittest.TestCase):
    def test_backend_users_path_allowlist_and_write_gate_hardening(self) -> None:
        from legends_gohighlevel.api import BackendClient

        bc = BackendClient(token_id="valid-token-value-12345", company_id="cmp_12345678")
        # Allowed read & write user paths
        for p in ("/users/", "/users", "/users/usr_12345678"):
            self.assertTrue(bc._allowed_path(p), f"Expected _allowed_path True for {p}")
            self.assertTrue(bc._allowed_write_path(p), f"Expected _allowed_write_path True for {p}")

        # Read-only user paths must NOT be writable
        for p in ("/users/search", "/users/permissions"):
            self.assertTrue(bc._allowed_path(p), f"Expected _allowed_path True for {p}")
            self.assertFalse(bc._allowed_write_path(p), f"Expected _allowed_write_path False for {p}")

        # Path traversal and invalid user paths must be refused
        for bad in ("/users/../companies/cmp_12345678", "/users/usr_12345678/delete", "/users/short", "/users//"):
            self.assertFalse(bc._allowed_path(bad), f"Expected _allowed_path False for {bad}")
            self.assertFalse(bc._allowed_write_path(bad), f"Expected _allowed_write_path False for {bad}")

    def test_user_create_preview_apply_alias_fallback_and_fail_closed_guards(self) -> None:
        bclient = FakeBackendClient()
        # 1. Happy path preview + apply
        prev = execute(
            parser().parse_args(
                [
                    "user-create",
                    "--email",
                    "newowner@example.com",
                    "--first-name",
                    "Jane",
                    "--last-name",
                    "Doe",
                    "--location-ids",
                    "loc_alpha_1234",
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(prev["mode"], "preview")
        self.assertEqual(prev["writes_sent"], 0)
        payload = prev["plan"]["proposed_request"]["payload"]
        self.assertEqual(payload["companyId"], bclient.company_id)
        self.assertEqual(payload["firstName"], "Jane")
        self.assertEqual(payload["lastName"], "Doe")
        self.assertEqual(payload["name"], "Jane Doe")
        self.assertEqual(payload["email"], "newowner@example.com")
        self.assertEqual(payload["source"], "agency_team")
        self.assertEqual(payload["type"], "account")
        self.assertEqual(payload["role"], "admin")
        self.assertEqual(payload["locationIds"], ["loc_alpha_1234"])
        self.assertEqual(payload["permissions"], dict(UNNERFED_V1_PERMISSIONS))
        self.assertEqual(payload["scopesAssignedToOnly"], [])
        self.assertNotIn("campaigns.readonly", payload["scopes"])
        self.assertNotIn("workflows.readonly", payload["scopes"])
        self.assertIn("workflows.write", payload["scopes"])
        self.assertIn("campaigns.write", payload["scopes"])

        applied = execute(
            parser().parse_args(
                [
                    "user-create",
                    "--email",
                    "newowner@example.com",
                    "--first-name",
                    "Jane",
                    "--last-name",
                    "Doe",
                    "--location-ids",
                    "loc_alpha_1234",
                    "--apply",
                    "--confirm-plan",
                    prev["plan"]["sha256"],
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(applied["mode"], "applied")
        self.assertTrue(applied["verified"])
        self.assertFalse(applied["alias_fallback_used"])
        self.assertEqual(applied["email"], "newowner@example.com")
        self.assertEqual(applied["assigned_data_only_restrictions"], [])
        self.assertEqual(applied["missing_critical_v2_scopes"], [])
        # Verify GET /users/{id} and GET /users/permissions were both called for readback
        created_uid = applied["user_id"]
        self.assertTrue(
            any(m == "GET" and p == f"/users/{created_uid}" for m, p, _, _ in bclient.requests_log)
        )
        self.assertTrue(
            any(
                m == "GET" and p == "/users/permissions" and (q or {}).get("userId") == created_uid
                for m, p, _, q in bclient.requests_log
            )
        )

        # 2. Alias fallback with configurable --alias-tag (default 'ghl' and custom 'subaccount')
        bclient.conflict_emails.add("crossagency@example.com")
        fb_prev = execute(
            parser().parse_args(
                [
                    "user-create",
                    "--email",
                    "crossagency@example.com",
                    "--first-name",
                    "Alex",
                    "--last-name",
                    "Smith",
                    "--location-ids",
                    "loc_alpha_1234",
                    "--allow-alias-fallback",
                    "--alias-tag",
                    "subaccount",
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(fb_prev["plan"]["alias_fallback_email"], "crossagency+subaccount@example.com")
        fb_app = execute(
            parser().parse_args(
                [
                    "user-create",
                    "--email",
                    "crossagency@example.com",
                    "--first-name",
                    "Alex",
                    "--last-name",
                    "Smith",
                    "--location-ids",
                    "loc_alpha_1234",
                    "--allow-alias-fallback",
                    "--alias-tag",
                    "subaccount",
                    "--apply",
                    "--confirm-plan",
                    fb_prev["plan"]["sha256"],
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(fb_app["verified"])
        self.assertTrue(fb_app["alias_fallback_used"])
        self.assertEqual(fb_app["email"], "crossagency+subaccount@example.com")

        # 3. Fail closed on existing non-Account/Admin user
        bclient.users["usr_agency_admin_01"] = {
            "id": "usr_agency_admin_01",
            "name": "Agency Boss",
            "email": "boss@example.com",
            "roles": {"type": "agency", "role": "admin", "locationIds": []},
            "permissions": dict(UNNERFED_V1_PERMISSIONS),
            "scopes": [],
        }
        with self.assertRaises(HighLevelError) as ctx_role:
            execute(
                parser().parse_args(
                    [
                        "user-create",
                        "--email",
                        "boss@example.com",
                        "--first-name",
                        "Agency",
                        "--last-name",
                        "Boss",
                        "--location-ids",
                        "loc_alpha_1234",
                        "--attach-if-exists",
                    ]
                ),
                backend_factory=lambda company_id=None: bclient,
            )
        self.assertIn("non-Account/Admin", str(ctx_role.exception))

        # 4. Fail closed on ambiguous existing email match
        bclient.users["usr_dup_01"] = {
            "id": "usr_dup_01",
            "name": "Dup One",
            "email": "dup@example.com",
            "roles": {"type": "account", "role": "admin", "locationIds": ["loc_alpha_1234"]},
            "permissions": dict(UNNERFED_V1_PERMISSIONS),
            "scopes": [],
        }
        bclient.users["usr_dup_02"] = {
            "id": "usr_dup_02",
            "name": "Dup Two",
            "email": "dup@example.com",
            "roles": {"type": "account", "role": "admin", "locationIds": ["loc_alpha_1234"]},
            "permissions": dict(UNNERFED_V1_PERMISSIONS),
            "scopes": [],
        }
        with self.assertRaises(HighLevelError) as ctx_dup:
            execute(
                parser().parse_args(
                    [
                        "user-create",
                        "--email",
                        "dup@example.com",
                        "--first-name",
                        "Dup",
                        "--last-name",
                        "User",
                        "--location-ids",
                        "loc_alpha_1234",
                        "--attach-if-exists",
                    ]
                ),
                backend_factory=lambda company_id=None: bclient,
            )
        self.assertIn("Ambiguous", str(ctx_dup.exception))

    def test_location_provision_pipeline_no_first_last_name_duplicate_stripe_guard_and_failure_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.dict(os.environ, {"GHL_CONFIG_FILE": str(cfg_path)}, clear=False):
                # 1. Exact-name collision fails closed before any write
                bclient = FakeBackendClient()
                bclient.new_location_initial_saas_mode = "not_activated"
                bclient.new_location_initial_stripe_customer_id = None
                with self.assertRaises(HighLevelError) as ctx_col:
                    execute(
                        parser().parse_args(
                            [
                                "location-provision",
                                "--name",
                                "Alpha Subaccount",
                                "--email",
                                "client@example.com",
                            ]
                        ),
                        backend_factory=lambda company_id=None: bclient,
                    )
                self.assertIn("already exists", str(ctx_col.exception))

                # 2. Full happy-path blank provision with Stripe hold, new Account/Admin user, 5-layer un-nerf, and PIT saved to profile
                prov_args = [
                    "location-provision",
                    "--name",
                    "Blank Client Co",
                    "--email",
                    "billing@example.com",
                    "--country",
                    "United States",
                    "--timezone",
                    "America/New_York",
                    "--owner-email",
                    "owner@example.com",
                    "--owner-first-name",
                    "Jane",
                    "--owner-last-name",
                    "Owner",
                    "--create-pit",
                    "--pit-name",
                    "Blank Client PIT",
                    "--save-profile",
                    "blank-client",
                    "--set-default-profile",
                ]
                prev = execute(
                    parser().parse_args(prov_args),
                    backend_factory=lambda company_id=None: bclient,
                )
                self.assertEqual(prev["mode"], "preview")
                self.assertEqual(prev["writes_sent"], 0)
                loc_payload = prev["plan"]["location_create_request"]["payload"]
                self.assertNotIn("firstName", loc_payload)
                self.assertNotIn("lastName", loc_payload)
                self.assertEqual(loc_payload["country"], "US")

                app = execute(
                    parser().parse_args(prov_args + ["--apply", "--confirm-plan", prev["plan"]["sha256"]]),
                    backend_factory=lambda company_id=None: bclient,
                )
                self.assertEqual(app["mode"], "applied")
                self.assertTrue(app["verified"])
                self.assertTrue(app["full_unnerf_verified"])
                new_lid = app["location_id"]
                self.assertEqual(bclient.enable_saas_calls.get(new_lid), 1)
                self.assertEqual(app["hold"]["action"], "enabled_saas_hold")
                self.assertEqual(app["owner_user"]["email"], "owner@example.com")
                self.assertTrue(app["pit"]["verified"])
                self.assertEqual(app["pit"]["profile_saved"]["profile"], "blank-client")
                self.assertTrue(app["readback"]["location_permissions_healthy"])
                self.assertTrue(app["readback"]["user_scopes_healthy"])
                self.assertTrue(app["readback"]["dashboards_healthy"])
                self.assertTrue(app["readback"]["custom_smtp_unlocked"])
                self.assertTrue(app["readback"]["rebilling_healthy"])

                # Verify POST /locations/ request strictly omitted firstName and lastName
                post_locs = [b for m, p, b, _ in bclient.requests_log if m == "POST" and p == "/locations/"]
                self.assertEqual(len(post_locs), 1)
                self.assertNotIn("firstName", post_locs[0])
                self.assertNotIn("lastName", post_locs[0])

                # 3. Duplicate-Stripe customer guard: if location already has setup_pending / stripeCustomerId, NEVER call enable-saas
                bclient_dup = FakeBackendClient()
                bclient_dup.new_location_initial_saas_mode = "setup_pending"
                bclient_dup.new_location_initial_stripe_customer_id = "cus_existing_999"
                dup_args = [
                    "location-provision",
                    "--name",
                    "Preheld Client Co",
                    "--email",
                    "preheld@example.com",
                    "--owner-email",
                    "member@example.com",
                ]
                dup_prev = execute(
                    parser().parse_args(dup_args),
                    backend_factory=lambda company_id=None: bclient_dup,
                )
                self.assertEqual(dup_prev["plan"]["owner_user"]["mode"], "attach_and_unnerf_existing")
                dup_app = execute(
                    parser().parse_args(dup_args + ["--apply", "--confirm-plan", dup_prev["plan"]["sha256"]]),
                    backend_factory=lambda company_id=None: bclient_dup,
                )
                self.assertTrue(dup_app["verified"])
                self.assertEqual(dup_app["hold"]["action"], "reused_existing_stripe_customer")
                self.assertEqual(bclient_dup.enable_saas_calls, {})

                # 4. --no-hold skips enable-saas cleanly and leaves saasMode=not_activated
                bclient_nh = FakeBackendClient()
                bclient_nh.new_location_initial_saas_mode = "not_activated"
                bclient_nh.new_location_initial_stripe_customer_id = None
                nh_args = [
                    "location-provision",
                    "--name",
                    "House Workspace",
                    "--email",
                    "house@example.com",
                    "--no-hold",
                ]
                nh_prev = execute(
                    parser().parse_args(nh_args),
                    backend_factory=lambda company_id=None: bclient_nh,
                )
                nh_app = execute(
                    parser().parse_args(nh_args + ["--apply", "--confirm-plan", nh_prev["plan"]["sha256"]]),
                    backend_factory=lambda company_id=None: bclient_nh,
                )
                self.assertTrue(nh_app["verified"])
                self.assertEqual(nh_app["hold"]["action"], "skipped")
                self.assertEqual(bclient_nh.enable_saas_calls, {})
                self.assertFalse(nh_app["readback"]["hold_pending"])

                # 5. Mid-pipeline failure attaches structured completed_steps & location_id
                bclient_fail = FakeBackendClient()
                bclient_fail.new_location_initial_saas_mode = "not_activated"
                bclient_fail.new_location_initial_stripe_customer_id = None
                bclient_fail.fail_on_route[("POST", "/marketplace/private-integration/location/")] = (
                    "Simulated PIT mint failure"
                )
                fail_args = [
                    "location-provision",
                    "--name",
                    "Failing Mid Pipeline Co",
                    "--email",
                    "fail@example.com",
                    "--no-hold",
                    "--create-pit",
                ]
                fail_prev = execute(
                    parser().parse_args(fail_args),
                    backend_factory=lambda company_id=None: bclient_fail,
                )
                with self.assertRaises(HighLevelError) as ctx_fail:
                    execute(
                        parser().parse_args(fail_args + ["--apply", "--confirm-plan", fail_prev["plan"]["sha256"]]),
                        backend_factory=lambda company_id=None: bclient_fail,
                    )
                exc = ctx_fail.exception
                self.assertTrue(hasattr(exc, "location_id"))
                self.assertTrue(getattr(exc, "location_id").startswith("loc_cloned_"))
                self.assertTrue(hasattr(exc, "completed_steps"))
                steps = getattr(exc, "completed_steps")
                self.assertTrue(any(s.startswith("create_location:") for s in steps))
                self.assertTrue(any(s.startswith("full_5_layer_unnerf:") for s in steps))

    def test_rebilling_exclusion_guard_all_locations_default_hold_pending_and_saas_hold_release(self) -> None:
        from legends_gohighlevel.api import load_agency_config

        # 1. agency.json excluded_rebilling_location_ids + env merge
        with tempfile.TemporaryDirectory() as tmp:
            ag_cfg = Path(tmp) / "agency.json"
            ag_cfg.write_text(
                json.dumps(
                    {
                        "company_id": "cmp_test_1234",
                        "excluded_rebilling_location_ids": ["loc_house_0001"],
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {
                    "GHL_AGENCY_CONFIG": str(ag_cfg),
                    "GHL_EXCLUDED_REBILLING_LOCATION_IDS": "loc_house_0002",
                },
                clear=False,
            ):
                loaded = load_agency_config()
                self.assertEqual(
                    loaded["excluded_rebilling_location_ids"],
                    ["loc_house_0001", "loc_house_0002"],
                )

        # 2. Setup 2 locations: loc_alpha_1234 (setup_pending / REBILLING) and loc_house_0001 (not_activated)
        bclient = FakeBackendClient()
        bclient.location_metadata["loc_alpha_1234"]["paymentPendingReason"] = "REBILLING"
        bclient.locations["loc_alpha_1234"]["settings"]["saasSettings"]["saasPlanId"] = "plan_keep_me"
        bclient.locations["loc_house_0001"] = {
            "id": "loc_house_0001",
            "_id": "loc_house_0001",
            "name": "Internal House Account",
            "email": "house@example.com",
            "companyId": bclient.company_id,
            "settings": {
                "saasSettings": {
                    "saasMode": "not_activated",
                    "twilioRebilling": {"enabled": False, "markup": 5},
                    "mailgunRebilling": {"enabled": False, "markup": 5},
                }
            },
            "reseller": {"active": True},
            "permissions": dict(UNNERFED_LOCATION_PERMISSIONS),
        }
        bclient.location_metadata["loc_house_0001"] = {
            "locationId": "loc_house_0001",
            "companyId": bclient.company_id,
            "saasMode": "not_activated",
            "paymentPendingReason": None,
            "twilioRebilling": {"enabled": False, "markup": 5},
            "mailgunRebilling": {"enabled": False, "markup": 5},
        }
        bclient.saas_billing_v2["loc_house_0001"] = {
            k: {"enabled": False, "optIn": True, "markup": 5}
            for k in SAAS_BILLING_V2_KEYS
        }

        # 3. rebilling-status explicitly flags hold_pending: true for setup_pending / REBILLING
        st = execute(
            parser().parse_args(["rebilling-status", "--all-locations"]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(st["hold_pending_count"], 1)
        self.assertEqual(st["hold_pending_location_ids"], ["loc_alpha_1234"])
        by_id = {loc["location_id"]: loc for loc in st["locations"]}
        self.assertTrue(by_id["loc_alpha_1234"]["hold_pending"])
        self.assertEqual(by_id["loc_alpha_1234"]["payment_pending_reason"], "REBILLING")
        self.assertFalse(by_id["loc_house_0001"]["hold_pending"])

        # 4. rebilling-sync --all-locations defaults enable_hold_if_needed=False unless --enable-hold is explicitly passed
        rs_default = execute(
            parser().parse_args(["rebilling-sync", "--all-locations", "--markup", "5"]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertFalse(rs_default["plan"]["enable_hold_if_needed"])
        house_target = next(t for t in rs_default["plan"]["targets"] if t["location_id"] == "loc_house_0001")
        self.assertIsNone(house_target["requests"]["enable_saas"])

        # 5. With --enable-hold AND exclusion (via excluded_rebilling_location_ids or --exclude-location-ids), house location is skipped cleanly
        bclient.excluded_rebilling_location_ids = ["loc_house_0001"]
        rs_en = execute(
            parser().parse_args(["rebilling-sync", "--all-locations", "--markup", "5", "--enable-hold"]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(rs_en["plan"]["enable_hold_if_needed"])
        self.assertIn("loc_house_0001", rs_en["plan"]["excluded_location_ids"])
        house_excl = next(t for t in rs_en["plan"]["targets"] if t["location_id"] == "loc_house_0001")
        self.assertTrue(house_excl["excluded"])
        self.assertIsNone(house_excl["requests"])

        rs_en_app = execute(
            parser().parse_args(
                [
                    "rebilling-sync",
                    "--all-locations",
                    "--markup",
                    "5",
                    "--enable-hold",
                    "--apply",
                    "--confirm-plan",
                    rs_en["plan"]["sha256"],
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(rs_en_app["verified"])
        self.assertIn("loc_house_0001", rs_en_app["skipped_excluded_locations"])
        self.assertEqual(bclient.enable_saas_calls, {})

        # 6. location-full-unnerf respects --no-hold and --exclude-location-ids
        fu_prev = execute(
            parser().parse_args(
                [
                    "location-full-unnerf",
                    "--location-id",
                    "loc_house_0001",
                    "--no-hold",
                    "--exclude-location-ids",
                    "loc_house_0001",
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(fu_prev["plan"]["no_hold"])
        self.assertEqual(fu_prev["plan"]["excluded_rebilling_location_ids"], ["loc_house_0001"])

        # 7. saas-hold-release reverts setup_pending -> not_activated (paymentPendingReason: null) while preserving existing settings.saasSettings fields
        rel_prev = execute(
            parser().parse_args(["saas-hold-release", "--location-id", "loc_alpha_1234"]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(rel_prev["mode"], "preview")
        self.assertEqual(rel_prev["writes_sent"], 0)
        rel_loc_payload = rel_prev["plan"]["targets"][0]["requests"]["location_saas_settings"]["payload"]
        self.assertEqual(rel_loc_payload["settings"]["saasSettings"]["saasMode"], "not_activated")
        self.assertIsNone(rel_loc_payload["settings"]["saasSettings"]["paymentPendingReason"])
        # Existing settings.saasSettings fields preserved!
        self.assertEqual(rel_loc_payload["settings"]["saasSettings"]["stripeCustomerId"], "cus_test_123")
        self.assertEqual(rel_loc_payload["settings"]["saasSettings"]["saasPlanId"], "plan_keep_me")

        rel_app = execute(
            parser().parse_args(
                [
                    "saas-hold-release",
                    "--location-id",
                    "loc_alpha_1234",
                    "--apply",
                    "--confirm-plan",
                    rel_prev["plan"]["sha256"],
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(rel_app["mode"], "applied")
        self.assertTrue(rel_app["verified"])
        self.assertEqual(rel_app["results"][0]["location_saas_mode"], "not_activated")
        self.assertEqual(rel_app["results"][0]["metadata_saas_mode"], "not_activated")
        self.assertIsNone(rel_app["results"][0]["payment_pending_reason"])
        self.assertFalse(rel_app["results"][0]["hold_pending"])

        # Confirm rebilling-status now reports hold_pending: False
        st_after = execute(
            parser().parse_args(["rebilling-status", "--location-id", "loc_alpha_1234"]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(st_after["hold_pending_count"], 0)
        self.assertFalse(st_after["locations"][0]["hold_pending"])

        # 8. saas-hold-release fails closed if location is activated (paying client)
        bclient.locations["loc_alpha_1234"]["settings"]["saasSettings"]["saasMode"] = "activated"
        with self.assertRaises(HighLevelError) as ctx_act:
            execute(
                parser().parse_args(["saas-hold-release", "--location-id", "loc_alpha_1234"]),
                backend_factory=lambda company_id=None: bclient,
            )
        self.assertIn("activated", str(ctx_act.exception))

    def test_rebilling_status_ignores_stale_rebilling_reason_on_activated_locations(self) -> None:
        bclient = FakeBackendClient()
        # Keep loc_alpha_1234 in setup_pending with REBILLING reason -> hold_pending=True
        bclient.location_metadata["loc_alpha_1234"]["paymentPendingReason"] = "REBILLING"
        # Add an already-activated location that retains GHL's stale historical paymentPendingReason="REBILLING"
        bclient.locations["loc_act_stale"] = {
            "id": "loc_act_stale",
            "_id": "loc_act_stale",
            "name": "Activated Stale Reason Co",
            "email": "activated@example.com",
            "companyId": bclient.company_id,
            "settings": {
                "saasSettings": {
                    "saasMode": "activated",
                    "paymentPendingReason": "REBILLING",
                    "stripeCustomerId": "cus_act_stale",
                    "twilioRebilling": {"enabled": True, "markup": 5},
                    "mailgunRebilling": {"enabled": True, "markup": 5},
                }
            },
            "reseller": {"active": True},
            "permissions": dict(UNNERFED_LOCATION_PERMISSIONS),
        }
        bclient.location_metadata["loc_act_stale"] = {
            "locationId": "loc_act_stale",
            "companyId": bclient.company_id,
            "saasMode": "activated",
            "paymentPendingReason": "REBILLING",
            "attachedRebillingConfig": {
                "Phone": {"enabled": True, "markup": 5},
                "Email": {"enabled": True, "markup": 5},
            },
            "twilioRebilling": {"enabled": True, "markup": 5},
            "mailgunRebilling": {"enabled": True, "markup": 5},
        }
        bclient.saas_billing_v2["loc_act_stale"] = {
            k: {"enabled": True, "optIn": True, "markup": 5}
            for k in SAAS_BILLING_V2_KEYS
        }

        st = execute(
            parser().parse_args(["rebilling-status", "--all-locations"]),
            backend_factory=lambda company_id=None: bclient,
        )
        by_id = {loc["location_id"]: loc for loc in st["locations"]}
        self.assertFalse(by_id["loc_act_stale"]["hold_pending"])
        self.assertEqual(by_id["loc_act_stale"]["payment_pending_reason"], "REBILLING")
        self.assertTrue(by_id["loc_alpha_1234"]["hold_pending"])
        self.assertEqual(st["hold_pending_count"], 1)
        self.assertEqual(st["hold_pending_location_ids"], ["loc_alpha_1234"])

    def test_saas_hold_release_already_released_no_op_and_checks_both_stores(self) -> None:
        bclient = FakeBackendClient()
        # 1. Location already released in both stores -> requests=None and apply sends 0 HTTP PUTs
        bclient.locations["loc_released_01"] = {
            "id": "loc_released_01",
            "_id": "loc_released_01",
            "name": "Already Released Co",
            "email": "released@example.com",
            "companyId": bclient.company_id,
            "settings": {
                "saasSettings": {
                    "saasMode": "not_activated",
                    "paymentPendingReason": None,
                    "twilioRebilling": {"enabled": False, "markup": 5},
                    "mailgunRebilling": {"enabled": False, "markup": 5},
                }
            },
            "reseller": {"active": True},
            "permissions": dict(UNNERFED_LOCATION_PERMISSIONS),
        }
        bclient.location_metadata["loc_released_01"] = {
            "locationId": "loc_released_01",
            "companyId": bclient.company_id,
            "saasMode": "not_activated",
            "paymentPendingReason": None,
            "twilioRebilling": {"enabled": False, "markup": 5},
            "mailgunRebilling": {"enabled": False, "markup": 5},
        }

        prev = execute(
            parser().parse_args(["saas-hold-release", "--location-id", "loc_released_01"]),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(prev["mode"], "preview")
        self.assertEqual(prev["writes_sent"], 0)
        target = prev["plan"]["targets"][0]
        self.assertTrue(target["already_released"])
        self.assertIsNone(target["requests"])

        bclient.requests_log.clear()
        applied = execute(
            parser().parse_args(
                [
                    "saas-hold-release",
                    "--location-id",
                    "loc_released_01",
                    "--apply",
                    "--confirm-plan",
                    prev["plan"]["sha256"],
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertEqual(applied["mode"], "applied")
        self.assertTrue(applied["verified"])
        self.assertTrue(applied["skipped"])
        self.assertEqual(applied["writes_sent"], 0)
        self.assertEqual(applied["results"][0]["skipped"], True)
        self.assertEqual(applied["results"][0]["writes_sent"], 0)
        put_calls = [req for req in bclient.requests_log if req[0] == "PUT"]
        self.assertEqual(put_calls, [])

        # 2. If existing_saas still has paymentPendingReason="REBILLING" while metadata is None -> NOT already_released
        bclient.locations["loc_released_01"]["settings"]["saasSettings"]["paymentPendingReason"] = "REBILLING"
        prev_loc_reason = execute(
            parser().parse_args(["saas-hold-release", "--location-id", "loc_released_01"]),
            backend_factory=lambda company_id=None: bclient,
        )
        target_loc_reason = prev_loc_reason["plan"]["targets"][0]
        self.assertFalse(target_loc_reason["already_released"])
        self.assertEqual(target_loc_reason["before"]["payment_pending_reason"], "REBILLING")
        self.assertIsInstance(target_loc_reason["requests"], dict)

        bclient.requests_log.clear()
        app_loc_reason = execute(
            parser().parse_args(
                [
                    "saas-hold-release",
                    "--location-id",
                    "loc_released_01",
                    "--apply",
                    "--confirm-plan",
                    prev_loc_reason["plan"]["sha256"],
                ]
            ),
            backend_factory=lambda company_id=None: bclient,
        )
        self.assertTrue(app_loc_reason["verified"])
        self.assertFalse(app_loc_reason["skipped"])
        self.assertEqual(app_loc_reason["writes_sent"], 2)
        put_calls_2 = [req for req in bclient.requests_log if req[0] == "PUT"]
        self.assertEqual(len(put_calls_2), 2)

    def test_routes_json_validity_and_resources_discovery(self) -> None:
        from legends_gohighlevel.cli import resolve_resources

        res = resolve_resources()
        self.assertTrue(res["ok"])
        routes_path = Path(res["routes"])
        self.assertTrue(routes_path.is_file())
        data = json.loads(routes_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "legends.routes/v1")
        self.assertEqual(data["module"], "legends-gohighlevel")
        self.assertIn("official_api_v2", data["planes"])
        self.assertIn("workflows_api_v3", data["planes"])
        self.assertIn("internal_backend", data["planes"])
        self.assertEqual(data["planes"]["official_api_v2"]["version_header"], "2021-07-28")
        self.assertEqual(data["planes"]["workflows_api_v3"]["version_header"], "v3")

        routes = data["routes"]
        self.assertGreaterEqual(len(routes), 25)
        planes_seen = set()
        commands_seen = set()
        for entry in routes:
            for key in ("plane", "version", "methods", "path", "mutability", "commands", "cost_tag", "notes"):
                self.assertIn(key, entry)
            planes_seen.add(entry["plane"])
            commands_seen.update(entry["commands"])
        self.assertEqual(planes_seen, {"official_api_v2", "workflows_api_v3", "internal_backend"})
        for expected_cmd in ("user-create", "location-provision", "saas-hold-release", "rebilling-sync", "workflow-step-types"):
            self.assertIn(expected_cmd, commands_seen)

    def test_user_create_fails_closed_for_non_account_admin(self) -> None:
        from legends_gohighlevel.agency import plan_digest

        bclient = FakeBackendClient()
        bclient.requests_log.clear()

        for bad_type, bad_role in (("agency", "admin"), ("account", "user"), ("agency", "user")):
            with self.assertRaises(HighLevelError) as ctx:
                make_user_create_plan(
                    bclient,
                    email="member@example.com",
                    first_name="Non",
                    last_name="Admin",
                    location_ids=["loc_alpha_1234"],
                    user_type=bad_type,
                    role=bad_role,
                    attach_if_exists=True,
                    allow_alias_fallback=True,
                )
            self.assertIn("Account/Admin", str(ctx.exception))
        # Fail closed before any network call or write
        self.assertEqual(bclient.requests_log, [])

        # apply_user_create_plan also fails closed with 0 writes on any non-account/admin plan
        for plan_type, plan_role, payload_type, payload_role in (
            ("agency", "admin", "agency", "admin"),
            ("account", "user", "account", "user"),
            ("account", "admin", "agency", "admin"),
            ("account", "admin", "account", "user"),
        ):
            plan_core = {
                "resource": "user",
                "action": "create_user",
                "company_id": bclient.company_id,
                "email": "crossagency@example.com",
                "type": plan_type,
                "role": plan_role,
                "location_ids": ["loc_alpha_1234"],
                "allow_alias_fallback": True,
                "alias_fallback_email": "member+ghl@example.com",
                "existing_alias_user_id": "usr_alias_1234",
                "attach_if_exists": True,
                "proposed_request": {
                    "method": "POST",
                    "path": "/users/",
                    "payload": {
                        "companyId": bclient.company_id,
                        "email": "crossagency@example.com",
                        "type": payload_type,
                        "role": payload_role,
                        "locationIds": ["loc_alpha_1234"],
                        "permissions": dict(UNNERFED_V1_PERMISSIONS),
                        "scopes": [],
                        "scopesAssignedToOnly": [],
                    },
                },
            }
            forged_plan = {**plan_core, "sha256": plan_digest(plan_core)}
            with self.assertRaises(HighLevelError) as ctx_apply:
                apply_user_create_plan(bclient, forged_plan, confirm_plan=forged_plan["sha256"])
            self.assertIn("Account/Admin", str(ctx_apply.exception))
        self.assertEqual(bclient.requests_log, [])

        # CLI parser restricts --type to account and --role to admin
        for bad_flag in (["--type", "agency"], ["--role", "user"]):
            with patch("sys.stderr", new_callable=io.StringIO):
                with self.assertRaises(SystemExit):
                    parser().parse_args(
                        [
                            "user-create",
                            "--email",
                            "owner@example.com",
                            "--location-ids",
                            "loc_alpha_1234",
                            *bad_flag,
                        ]
                    )

    def test_cli_main_forwards_user_id_in_error_json(self) -> None:
        err = HighLevelError("User readback verification failed for user usr_readback_9999.")
        err.user_id = "usr_readback_9999"  # type: ignore[attr-defined]
        buf = io.StringIO()
        with patch("legends_gohighlevel.cli.execute", side_effect=err), patch("sys.stderr", buf):
            rc = main(["doctor"])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["user_id"], "usr_readback_9999")
        self.assertIn("usr_readback_9999", payload["error"])


class V040ZeroFrictionSubaccountTests(unittest.TestCase):
    def _make_v040_client(self):
        class V040FakeClient:
            def __init__(self, location_id: str = "loc_v040_12345678"):
                self.location_id = location_id
                self.auth_kind = "pit"
                self.last_rate_limits = {
                    "burst_limit": 100,
                    "burst_remaining": 98,
                    "burst_interval_ms": 10000,
                    "daily_limit": 200000,
                    "daily_remaining": 199950,
                    "daily_reset_ms": 43200000,
                }
                self.calls: list[tuple[str, str, dict | None, dict | None]] = []
                self.fail_paths: dict[tuple[str, str], HighLevelError] = {}
                self.contacts: dict[str, dict] = {
                    "cnt_12345678": {
                        "id": "cnt_12345678",
                        "type": "lead",
                        "tags": ["vip"],
                        "dateAdded": "2026-11-01T00:00:00Z",
                        "dateUpdated": "2026-11-15T00:00:00Z",
                        "dnd": False,
                        "contactName": "Jane Doe",
                        "firstName": "Jane",
                        "lastName": "Doe",
                        "email": "jane@example.com",
                        "phone": "+15125550199",
                        "companyName": "Acme LLC",
                        "address1": "100 Main St",
                        "city": "Austin",
                        "state": "TX",
                        "postalCode": "78701",
                        "country": "US",
                        "website": "https://example.com",
                        "source": "webform",
                        "assignedTo": "usr_12345678",
                        "customFields": [{"id": "cf_score_01", "key": "contact.lead_score", "value": "92"}],
                    }
                }
                self.notes: list[dict] = [{"id": "note_12345678", "body": "Initial call", "userId": "usr_12345678"}]
                self.tasks: list[dict] = [{"id": "task_12345678", "title": "Follow up", "completed": False}]
                self.opps: dict[str, dict] = {
                    "opp_12345678": {
                        "id": "opp_12345678",
                        "name": "Deal Alpha",
                        "pipelineId": "pip_12345678",
                        "pipelineStageId": "stg_12345678",
                        "status": "open",
                        "monetaryValue": 2500.0,
                        "contactId": "cnt_12345678",
                    }
                }
                self.appointments: dict[str, dict] = {
                    "evt_12345678": {
                        "id": "evt_12345678",
                        "calendarId": "cal_12345678",
                        "contactId": "cnt_12345678",
                        "title": "Intro Call",
                        "appointmentStatus": "confirmed",
                        "startTime": "2026-12-01T14:00:00Z",
                        "endTime": "2026-12-01T14:30:00Z",
                    }
                }
                self.conversations: dict[str, dict] = {
                    "conv_12345678": {
                        "id": "conv_12345678",
                        "contactId": "cnt_12345678",
                        "unreadCount": 2,
                        "starred": False,
                        "lastMessageDate": "2026-11-28T12:00:00Z",
                    }
                }
                self.records: dict[str, dict] = {
                    "rec_12345678": {
                        "id": "rec_12345678",
                        "objectKey": "custom_objects.vehicles",
                        "properties": {"make": "Ford", "year": 2026},
                    }
                }
                self.products: dict[str, dict] = {
                    "prod_12345678": {
                        "id": "prod_12345678",
                        "name": "Existing Product",
                        "productType": "DIGITAL",
                        "availableInStore": True,
                    }
                }
                self.invoices: dict[str, dict] = {
                    "inv_12345678": {
                        "id": "inv_12345678",
                        "name": "Q4 Retainer",
                        "status": "draft",
                        "total": 1500,
                        "currency": "USD",
                    }
                }
                self.custom_values: list[dict] = [
                    {"id": "cv_12345678", "name": "Brand URL", "fieldKey": "{{ custom_values.brand_url }}", "value": "https://oldbrand.example.com"}
                ]
                self.links: list[dict] = [
                    {"id": "lnk_12345678", "name": "OldBrand CTA", "redirectTo": "https://oldbrand.example.com/go"}
                ]
                self.calendars: list[dict] = [
                    {"id": "cal_12345678", "name": "OldBrand Booking", "slug": "oldbrand-booking", "calendarType": "event", "isActive": True}
                ]

            def request(self, method: str, path: str, body: dict | None = None, query: dict | None = None, version: str = API_VERSION) -> dict:
                self.calls.append((method, path, body, query))
                err = self.fail_paths.get((method, path))
                if err is not None:
                    raise err
                if method == "GET" and path == f"/locations/{self.location_id}":
                    return {
                        "location": {
                            "id": self.location_id,
                            "name": "OldBrand Workspace",
                            "email": "hello@oldbrand.example.com",
                            "website": "https://oldbrand.example.com",
                            "address": "100 Main St",
                            "city": "Austin",
                            "state": "TX",
                            "postalCode": "78701",
                            "timezone": "America/Chicago",
                        }
                    }
                if method == "GET" and path == f"/locations/{self.location_id}/customValues":
                    return {"customValues": [dict(x) for x in self.custom_values]}
                if method == "PUT" and path.startswith(f"/locations/{self.location_id}/customValues/"):
                    return {"customValue": body or {}}
                if method == "GET" and path == f"/locations/{self.location_id}/customFields":
                    return {"customFields": [{"id": "cf_12345678", "name": "Lead Score", "fieldKey": "contact.lead_score", "dataType": "NUMERICAL", "model": (query or {}).get("model", "contact")}]}
                if method == "GET" and path == f"/locations/{self.location_id}/tags":
                    return {"tags": [{"id": "tag_12345678", "name": "vip"}]}
                if method == "GET" and path == "/links/":
                    return {"links": [dict(x) for x in self.links]}
                if method == "PUT" and path.startswith("/links/"):
                    return {"link": body or {}}
                if method == "GET" and path == "/calendars/":
                    return {"calendars": [dict(x) for x in self.calendars]}
                if method == "PUT" and path.startswith("/calendars/"):
                    return {"calendar": body or {}}
                if method == "GET" and path == "/calendars/cal_12345678/free-slots":
                    return {"2026-12-01": {"slots": ["2026-12-01T14:00:00Z"]}}
                if method == "GET" and path == "/calendars/events":
                    return {"events": list(self.appointments.values())}
                if method == "GET" and path.startswith("/calendars/events/appointments/"):
                    eid = path.rsplit("/", 1)[-1]
                    if eid not in self.appointments:
                        raise HighLevelError("HighLevel HTTP 404", status_code=404)
                    return {"appointment": dict(self.appointments[eid])}
                if method == "PUT" and path.startswith("/calendars/events/appointments/"):
                    eid = path.rsplit("/", 1)[-1]
                    self.appointments[eid].update(body or {})
                    return {"appointment": dict(self.appointments[eid])}
                if method == "DELETE" and path.startswith("/calendars/events/"):
                    eid = path.rsplit("/", 1)[-1]
                    self.appointments.pop(eid, None)
                    return {"succeeded": True}
                if method == "GET" and path == "/contacts/":
                    return {"contacts": list(self.contacts.values()), "meta": {"total": len(self.contacts), "startAfter": 1700000000000, "startAfterId": "cnt_12345678"}}
                if method == "POST" and path == "/contacts/search":
                    return {"contacts": list(self.contacts.values()), "total": len(self.contacts)}
                if method == "POST" and path == "/contacts/upsert":
                    cid = "cnt_12345678"
                    self.contacts[cid].update(body or {})
                    return {"contact": dict(self.contacts[cid]), "new": False}
                if method == "GET" and path.startswith("/contacts/") and path.count("/") == 2:
                    cid = path.rsplit("/", 1)[-1]
                    if cid not in self.contacts:
                        raise HighLevelError("HighLevel HTTP 404", status_code=404)
                    return {"contact": dict(self.contacts[cid])}
                if method == "PUT" and path.startswith("/contacts/") and path.count("/") == 2:
                    cid = path.rsplit("/", 1)[-1]
                    self.contacts[cid].update(body or {})
                    return {"contact": dict(self.contacts[cid])}
                if method == "DELETE" and path.startswith("/contacts/") and path.count("/") == 2:
                    cid = path.rsplit("/", 1)[-1]
                    self.contacts.pop(cid, None)
                    return {"succeeded": True}
                if method in {"POST", "DELETE"} and "/workflow/" in path:
                    return {"succeeded": True}
                if method == "GET" and path.endswith("/notes"):
                    return {"notes": list(self.notes)}
                if method == "DELETE" and "/notes/" in path:
                    nid = path.rsplit("/", 1)[-1]
                    self.notes = [n for n in self.notes if n["id"] != nid]
                    return {"succeeded": True}
                if method == "GET" and path.endswith("/tasks"):
                    return {"tasks": list(self.tasks)}
                if method == "DELETE" and "/tasks/" in path:
                    tid = path.rsplit("/", 1)[-1]
                    self.tasks = [t for t in self.tasks if t["id"] != tid]
                    return {"succeeded": True}
                if method == "GET" and path == "/opportunities/pipelines":
                    return {"pipelines": [{"id": "pip_12345678", "name": "Main", "stages": []}]}
                if method == "GET" and path == "/opportunities/search":
                    return {"opportunities": list(self.opps.values()), "meta": {"total": len(self.opps), "currentPage": 1, "nextPage": 2}}
                if method == "POST" and path in {"/opportunities/", "/opportunities/upsert"}:
                    oid = "opp_created_99"
                    created = {"id": oid, **(body or {})}
                    self.opps[oid] = created
                    return {"opportunity": created, "new": True}
                if method == "GET" and path.startswith("/opportunities/"):
                    oid = path.rsplit("/", 1)[-1]
                    if oid not in self.opps:
                        raise HighLevelError("HighLevel HTTP 404", status_code=404)
                    return {"opportunity": dict(self.opps[oid])}
                if method == "PUT" and path.endswith("/status"):
                    oid = path.split("/")[2]
                    self.opps[oid].update(body or {})
                    return {"succeeded": True}
                if method == "PUT" and path.startswith("/opportunities/"):
                    oid = path.rsplit("/", 1)[-1]
                    self.opps[oid].update(body or {})
                    return {"opportunity": dict(self.opps[oid])}
                if method == "DELETE" and path.startswith("/opportunities/"):
                    oid = path.rsplit("/", 1)[-1]
                    self.opps.pop(oid, None)
                    return {"succeeded": True}
                if method == "GET" and path == "/forms/":
                    return {"forms": [{"id": "frm_12345678", "name": "Quote Form"}]}
                if method == "GET" and path == "/forms/submissions":
                    return {
                        "submissions": [
                            {
                                "id": "sub_form_01",
                                "contactId": "cnt_12345678",
                                "formId": "frm_12345678",
                                "createdAt": "2026-11-28T10:00:00Z",
                                "name": "Jane Doe",
                                "email": "jane@example.com",
                                "others": {
                                    "full_name": "Jane Doe",
                                    "phone": "+15125550199",
                                    "ip": "203.0.113.10",
                                    "service_type": "Roofing",
                                },
                            }
                        ],
                        "meta": {"total": 1, "currentPage": 1, "nextPage": None, "prevPage": None},
                    }
                if method == "GET" and path == "/surveys/":
                    return {"surveys": [{"id": "srv_12345678", "name": "CSAT"}]}
                if method == "GET" and path == "/surveys/submissions":
                    return {
                        "submissions": [
                            {
                                "id": "sub_surv_01",
                                "contactId": "cnt_12345678",
                                "surveyId": "srv_12345678",
                                "createdAt": "2026-11-28T11:00:00Z",
                                "name": "Jane Doe",
                                "email": "jane@example.com",
                                "others": {"first_name": "Jane", "nps_score": 10},
                            }
                        ],
                        "meta": {"total": 1, "currentPage": 1, "nextPage": None, "prevPage": None},
                    }
                if method == "GET" and path == "/conversations/search":
                    return {"conversations": list(self.conversations.values()), "total": 1}
                if method == "GET" and path.startswith("/conversations/messages/email/"):
                    return {"emailMessage": {"id": "eml_12345678", "conversationId": "conv_12345678", "contactId": "cnt_12345678", "direction": "inbound", "status": "delivered", "subject": "Private Subject", "body": "Secret email body", "html": "<p>Secret</p>"}}
                if method == "GET" and path.startswith("/conversations/messages/"):
                    return {"message": {"id": "msg_12345678", "conversationId": "conv_12345678", "contactId": "cnt_12345678", "type": "SMS", "direction": "inbound", "status": "delivered", "body": "Private SMS text"}}
                if method == "GET" and path.startswith("/conversations/") and path.endswith("/messages"):
                    return {"messages": {"messages": [{"id": "msg_12345678", "type": "SMS", "direction": "inbound", "body": "Hi"}], "lastMessageId": "msg_12345678", "nextPage": False}}
                if method == "GET" and path.startswith("/conversations/"):
                    cid = path.rsplit("/", 1)[-1]
                    return {"conversation": dict(self.conversations[cid])}
                if method == "PUT" and path.startswith("/conversations/"):
                    cid = path.rsplit("/", 1)[-1]
                    self.conversations[cid].update(body or {})
                    return {"conversation": dict(self.conversations[cid])}
                if method == "GET" and path == "/objects/":
                    return {"objects": [{"id": "obj_12345678", "key": "custom_objects.vehicles"}]}
                if method == "POST" and path.endswith("/records"):
                    rid = "rec_created_99"
                    self.records[rid] = {"id": rid, "objectKey": "custom_objects.vehicles", "properties": (body or {}).get("properties", {})}
                    return {"record": dict(self.records[rid])}
                if method == "GET" and "/records/" in path:
                    rid = path.rsplit("/", 1)[-1]
                    if rid not in self.records:
                        raise HighLevelError("HighLevel HTTP 404", status_code=404)
                    return {"record": dict(self.records[rid])}
                if method == "PUT" and "/records/" in path:
                    rid = path.rsplit("/", 1)[-1]
                    self.records[rid]["properties"].update((body or {}).get("properties", {}))
                    return {"record": dict(self.records[rid])}
                if method == "DELETE" and "/records/" in path:
                    rid = path.rsplit("/", 1)[-1]
                    self.records.pop(rid, None)
                    return {"succeeded": True}
                if method == "GET" and path.startswith("/associations/relations/"):
                    return {"relations": [{"id": "rel_12345678", "associationId": "asc_12345678", "firstRecordId": "cnt_12345678", "secondRecordId": "rec_12345678"}]}
                if method == "POST" and path == "/associations/relations":
                    return {"relation": {"id": "rel_created_99", **(body or {})}}
                if method == "DELETE" and path.startswith("/associations/relations/"):
                    return {"succeeded": True}
                if method == "POST" and path == f"/social-media-posting/{self.location_id}/posts":
                    return {"results": {"post": {"_id": "post_created_99", **(body or {})}}}
                if method == "DELETE" and path.startswith(f"/social-media-posting/{self.location_id}/posts/"):
                    return {"succeeded": True}
                if method == "GET" and path == f"/social-media-posting/{self.location_id}/accounts":
                    return {"results": {"accounts": [{"id": "acc_12345678", "platform": "linkedin"}]}}
                if method == "POST" and path == "/products/":
                    pid = "prod_created_99"
                    self.products[pid] = {"id": pid, **(body or {})}
                    return {"product": dict(self.products[pid])}
                if method == "GET" and path.startswith("/products/"):
                    pid = path.rsplit("/", 1)[-1]
                    return {"product": dict(self.products[pid])}
                if method == "PUT" and path.startswith("/products/"):
                    pid = path.rsplit("/", 1)[-1]
                    self.products[pid].update(body or {})
                    return {"product": dict(self.products[pid])}
                if method == "DELETE" and path.startswith("/products/"):
                    pid = path.rsplit("/", 1)[-1]
                    self.products.pop(pid, None)
                    return {"succeeded": True}
                if method == "POST" and path == "/invoices/":
                    iid = "inv_created_99"
                    self.invoices[iid] = {"id": iid, "status": "draft", **(body or {})}
                    return {"invoice": dict(self.invoices[iid])}
                if method == "GET" and path.startswith("/invoices/"):
                    iid = path.rsplit("/", 1)[-1]
                    return {"invoice": dict(self.invoices[iid])}
                if method == "POST" and path.endswith("/send"):
                    iid = path.split("/")[2]
                    self.invoices[iid]["status"] = "sent"
                    return {"invoice": dict(self.invoices[iid])}
                if method == "POST" and path.endswith("/void"):
                    iid = path.split("/")[2]
                    self.invoices[iid]["status"] = "void"
                    return {"invoice": dict(self.invoices[iid])}
                if method == "GET" and path == "/workflows/":
                    return {"workflows": [{"id": "wf_12345678", "name": "Welcome", "status": "published"}]}
                if method == "GET" and path == "/funnels/funnel/list":
                    return {"funnels": [{"_id": "fnl_12345678", "name": "Main"}]}
                if method == "GET" and path == "/funnels/lookup/redirect/list":
                    return {"data": []}
                if method == "GET" and path == "/emails/builder":
                    return {"builders": []}
                if method == "GET" and path == "/voice-ai/agents":
                    return {"agents": []}
                if method == "GET" and path == "/conversation-ai/agents/search":
                    return {"agents": []}
                if method == "GET" and path == "/users/":
                    return {"users": [{"id": "usr_12345678", "name": "Owner"}]}
                raise AssertionError(f"Unexpected call: {method} {path} query={query} body={body}")

        return V040FakeClient()

    def test_transport_versions_rate_limit_daily_reset_and_error_sanitizer(self) -> None:
        from legends_gohighlevel.api import API_VERSION_2021_04

        c = Client(token="pit-1234567890abcdef", location_id="loc_v040_12345678")
        # 1. Verify v0.4.0 path allowlists and agency-only exclusions
        for p in (
            "/contacts/search",
            "/contacts/cnt_12345678/workflow/wf_12345678",
            "/contacts/cnt_12345678/notes/note_12345678",
            "/opportunities/",
            "/opportunities/upsert",
            "/opportunities/opp_12345678/status",
            "/calendars/events/evt_12345678",
            "/conversations/conv_12345678",
            "/objects/custom_objects.vehicles/records",
            "/objects/custom_objects.vehicles/records/rec_12345678",
            "/associations/relations",
            "/associations/relations/rel_12345678",
            "/products/prod_12345678",
            "/invoices/inv_12345678/send",
            "/invoices/inv_12345678/void",
        ):
            self.assertTrue(c._allowed_path(p), f"Expected _allowed_path True for {p}")
            self.assertTrue(c._allowed_write_path(p), f"Expected _allowed_write_path True for {p}")

        for ro_p in ("/forms/submissions", "/surveys/submissions", "/conversations/messages/msg_12345678", "/conversations/messages/email/eml_12345678"):
            self.assertTrue(c._allowed_path(ro_p), f"Expected read path allowed for {ro_p}")
            self.assertFalse(c._allowed_write_path(ro_p), f"Expected write blocked for {ro_p}")

        for blocked in ("/locations/", "/oauth/token", "/oauth/installedLocations", "/calendars/events/appointments"):
            if blocked != "/calendars/events/appointments":
                self.assertFalse(c._allowed_path(blocked), f"Expected agency/oauth path blocked: {blocked}")

        # 2. Verify daily_reset_ms extraction
        rl = c._extract_rate_limits({
            "x-ratelimit-max": "100",
            "x-ratelimit-remaining": "95",
            "x-ratelimit-interval-milliseconds": "10000",
            "x-ratelimit-limit-daily": "200000",
            "x-ratelimit-daily-remaining": "199500",
            "x-ratelimit-daily-reset": "54321",
        })
        self.assertEqual(rl["daily_reset_ms"], 54321)

        # 3. Verify API_VERSION_2021_04 accepted and HTTPError classification + secret/PII scrubbing
        class DummyResp:
            def __init__(self):
                self.headers = {"x-ratelimit-daily-reset": "12345"}
            def read(self, n=-1):
                return b'{"calendars": []}'
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        with patch.object(c.opener, "open", return_value=DummyResp()):
            res = c.request("GET", "/calendars/", version=API_VERSION_2021_04)
            self.assertEqual(res, {"calendars": []})
            self.assertEqual(c.last_rate_limits["daily_reset_ms"], 12345)

        # 422 validation with reflected email, phone, and PIT token -> all scrubbed while preserving field hint
        err_422_body = json.dumps({
            "statusCode": 422,
            "message": [
                "Invalid email person@example.com or phone +15125550199 for pit-1234567890abcdef",
                "pipelineId must be a string",
            ],
            "error": "Unprocessable Entity",
        }).encode("utf-8")
        http_422 = urllib.error.HTTPError("https://services.leadconnectorhq.com/contacts/upsert", 422, "Unprocessable Entity", {}, io.BytesIO(err_422_body))
        with patch.object(c.opener, "open", side_effect=http_422):
            with self.assertRaises(HighLevelError) as ctx_422:
                c.request("POST", "/contacts/upsert", body={"locationId": c.location_id})
        msg_422 = str(ctx_422.exception)
        self.assertEqual(ctx_422.exception.status_code, 422)
        self.assertEqual(ctx_422.exception.error_kind, "validation_error")
        self.assertIn("pipelineId must be a string", msg_422)
        self.assertIn("[REDACTED_EMAIL]", msg_422)
        self.assertIn("[REDACTED_PHONE]", msg_422)
        self.assertIn("[REDACTED]", msg_422)
        self.assertNotIn("person@example.com", msg_422)
        self.assertNotIn("+15125550199", msg_422)
        self.assertNotIn("pit-1234567890abcdef", msg_422)

        # 403 missing scope classification
        err_403_scope = json.dumps({"statusCode": 403, "message": "The token is not authorized for this scope.", "error": "Forbidden"}).encode("utf-8")
        http_403 = urllib.error.HTTPError("https://services.leadconnectorhq.com/forms/", 403, "Forbidden", {}, io.BytesIO(err_403_scope))
        with patch.object(c.opener, "open", side_effect=http_403):
            with self.assertRaises(HighLevelError) as ctx_403:
                c.request("GET", "/forms/")
        self.assertEqual(ctx_403.exception.status_code, 403)
        self.assertEqual(ctx_403.exception.error_kind, "missing_scope")
        self.assertIn("missing_scope", str(ctx_403.exception))

        # 403 Workflows v3 beta classification
        err_403_wf = json.dumps({"statusCode": 403, "code": "WORKFLOW_API_NOT_ENABLED_FOR_LOCATION", "message": "Not enabled"}).encode("utf-8")
        http_403_wf = urllib.error.HTTPError("https://services.leadconnectorhq.com/workflows/step-types", 403, "Forbidden", {}, io.BytesIO(err_403_wf))
        with patch.object(c.opener, "open", side_effect=http_403_wf):
            with self.assertRaises(HighLevelError) as ctx_wf:
                c.request("GET", "/workflows/step-types", version=API_VERSION_V3)
        self.assertEqual(ctx_wf.exception.error_code, "WORKFLOW_API_NOT_ENABLED_FOR_LOCATION")
        self.assertEqual(ctx_wf.exception.error_kind, "workflow_v3_beta_disabled")

    def test_subaccount_audit_degrades_per_lane_and_rebrand_skips_403_business_profile(self) -> None:
        fake = self._make_v040_client()
        # Simulate missing optional scopes on voice AI, conversation AI, and funnel redirects
        fake.fail_paths[("GET", "/voice-ai/agents")] = HighLevelError("HighLevel HTTP 403 (missing_scope)", status_code=403)
        fake.fail_paths[("GET", "/conversation-ai/agents/search")] = HighLevelError("HighLevel HTTP 403 (missing_scope)", status_code=403)
        fake.fail_paths[("GET", "/funnels/lookup/redirect/list")] = HighLevelError("HighLevel HTTP 403 (missing_scope)", status_code=403)

        audit = subaccount_audit(fake)
        self.assertTrue(audit["ok"])
        self.assertTrue(audit["degraded"])
        self.assertIn("voice-ai-agents.readonly", audit["missing_scopes"])
        self.assertIn("conversation-ai.readonly", audit["missing_scopes"])
        self.assertIn("funnels/redirect.readonly", audit["missing_scopes"])
        self.assertFalse(audit["lanes_status"]["voice_ai_agents"]["ok"])
        self.assertTrue(audit["lanes_status"]["pipelines"]["ok"])
        self.assertEqual(audit["summary"]["pipelines"], 1)
        self.assertIsNone(audit["summary"]["voice_ai_agents"])
        # Verify GET /locations/{id} was called ONLY ONCE (duplicate removed!)
        loc_gets = [c for c in fake.calls if c[0] == "GET" and c[1] == f"/locations/{fake.location_id}"]
        self.assertEqual(len(loc_gets), 1)

        # Verify doctor --live --all-lanes reports missing scopes
        doc = execute(parser().parse_args(["doctor", "--live", "--all-lanes"]), client_factory=lambda: fake)
        self.assertTrue(doc["all_lanes"])
        self.assertIn("voice-ai-agents.readonly", doc["missing_scopes"])
        self.assertIn("conversation-ai.readonly", doc["missing_scopes"])
        self.assertGreaterEqual(doc["lanes_total"], 18)

        # Verify profiles-matrix degrades per-lane inside a profile row
        fake.fail_paths[("GET", "/forms/")] = HighLevelError("HighLevel HTTP 403 (missing_scope)", status_code=403)
        mat = inspect_profiles_matrix(profiles=["client-a"], client_factory=lambda profile=None: fake)
        self.assertTrue(mat["ok"])
        row = mat["profiles"][0]
        self.assertTrue(row["ok"])
        self.assertTrue(row["degraded"])
        self.assertEqual(row["pipelines"], 1)
        self.assertIsNone(row["forms"])
        self.assertIn("forms.readonly", row["missing_scopes"])

        # Verify list_calendars includes slug
        cals = execute(parser().parse_args(["calendars"]), client_factory=lambda: fake)
        self.assertEqual(cals["calendars"][0]["slug"], "oldbrand-booking")

        # Verify subaccount-rebrand gracefully skips PUT /locations/{id} on HTTP 403 and continues CVs, links, calendars
        fake.fail_paths[("PUT", f"/locations/{fake.location_id}")] = HighLevelError("HighLevel HTTP 403 (missing_scope)", status_code=403)
        reb_prev = execute(
            parser().parse_args([
                "subaccount-rebrand",
                "--name", "NewBrand Workspace",
                "--replace-from", "oldbrand",
                "--replace-to", "newbrand",
            ]),
            client_factory=lambda: fake,
        )
        reb_app = execute(
            parser().parse_args([
                "subaccount-rebrand",
                "--name", "NewBrand Workspace",
                "--replace-from", "oldbrand",
                "--replace-to", "newbrand",
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", reb_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(reb_app["verified"])
        self.assertTrue(reb_app["business_profile_skipped"])
        self.assertIn("locations.write", reb_app["business_profile_skipped_reason"])
        self.assertEqual(len(reb_app["custom_values_applied"]), 1)
        self.assertEqual(len(reb_app["trigger_links_applied"]), 1)
        self.assertEqual(len(reb_app["calendars_applied"]), 1)

        # Verify subaccount-update gives actionable agency-only locations.write hint on 403
        su_prev = execute(parser().parse_args(["subaccount-update", "--name", "New Name"]), client_factory=lambda: fake)
        with self.assertRaises(HighLevelError) as ctx_su:
            execute(
                parser().parse_args([
                    "subaccount-update",
                    "--name", "New Name",
                    "--apply",
                    "--confirm-location", fake.location_id,
                    "--confirm-plan", su_prev["plan"]["sha256"],
                ]),
                client_factory=lambda: fake,
            )
        self.assertIn("locations.write", str(ctx_su.exception))

    def test_p0_p1_p2_crud_pii_lean_calendar_slots_and_profile_verify(self) -> None:
        from datetime import datetime, timedelta, timezone

        fake = self._make_v040_client()

        # 1. Profile set --verify, subaccount-profile-test, and env_override visibility
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            pit_file = Path(tmp) / "pit.txt"
            pit_file.write_text("pit-us-valid-token-999999\n", encoding="utf-8")
            with patch.dict(os.environ, {"GHL_CONFIG_FILE": str(cfg_file)}, clear=False):
                set_res = execute(
                    parser().parse_args([
                        "subaccount-profile-set",
                        "--profile-name", "alpha",
                        "--location-id", fake.location_id,
                        "--pit", f"@{pit_file}",
                        "--set-default",
                        "--verify",
                    ]),
                    client_factory=lambda: fake,
                )
                self.assertTrue(set_res["verification"]["ok"])
                self.assertEqual(set_res["config"]["profiles"]["alpha"]["location_name"], "OldBrand Workspace")

                test_res = execute(
                    parser().parse_args(["subaccount-profile-test", "--profile-name", "alpha", "--all-lanes"]),
                    client_factory=lambda: fake,
                )
                self.assertTrue(test_res["ok"])
                self.assertTrue(test_res["all_lanes"])

                with patch.dict(os.environ, {"GHL_PIT": "pit-1234567890abcdef"}, clear=False):
                    cfg_res = execute(parser().parse_args(["subaccount-config"]))
                    self.assertTrue(cfg_res["env_override"])
                    self.assertIn("GHL_PIT", cfg_res["env_override_vars"])
                    self.assertIn("override default_profile", cfg_res["env_override_warning"])

        # 2. Contacts: contact-get (lean vs --full), rich contact-upsert (--contact-id + customFields + tags warning), contacts search/pagination, workflows, notes/tasks delete, contact-delete
        c_lean = execute(parser().parse_args(["contact-get", "--contact-id", "cnt_12345678"]), client_factory=lambda: fake)
        self.assertEqual(c_lean["pii_mode"], "lean")
        self.assertNotIn("email", c_lean["contact"])
        self.assertNotIn("phone", c_lean["contact"])
        self.assertEqual(c_lean["contact"]["customFields_count"], 1)
        self.assertEqual(c_lean["contact"]["customFields_keys"], ["contact.lead_score"])

        c_full = execute(parser().parse_args(["contact-get", "--contact-id", "cnt_12345678", "--full"]), client_factory=lambda: fake)
        self.assertEqual(c_full["pii_mode"], "full")
        self.assertEqual(c_full["contact"]["email"], "jane@example.com")

        c_search = execute(
            parser().parse_args(["contacts", "--page", "2", "--filters-json", '[{"field":"tags","operator":"contains","value":"vip"}]']),
            client_factory=lambda: fake,
        )
        self.assertEqual(c_search["pagination"]["style"], "page")
        self.assertTrue(any(m == "POST" and p == "/contacts/search" for m, p, _, _ in fake.calls))

        cu_prev = execute(
            parser().parse_args([
                "contact-upsert",
                "--contact-id", "cnt_12345678",
                "--company-name", "NewCo",
                "--dnd",
                "--tags", "vip,new-tag",
                "--custom-fields-json", '{"contact.lead_score": "99"}',
            ]),
            client_factory=lambda: fake,
        )
        self.assertEqual(cu_prev["plan"]["action"], "update")
        self.assertIn("warnings", cu_prev["plan"])
        self.assertEqual(cu_prev["plan"]["proposed"]["customFields"], [{"key": "contact.lead_score", "field_value": "99"}])
        cu_app = execute(
            parser().parse_args([
                "contact-upsert",
                "--contact-id", "cnt_12345678",
                "--company-name", "NewCo",
                "--dnd",
                "--tags", "vip,new-tag",
                "--custom-fields-json", '{"contact.lead_score": "99"}',
                "--apply",
                "--confirm-location", fake.location_id,
                "--confirm-plan", cu_prev["plan"]["sha256"],
            ]),
            client_factory=lambda: fake,
        )
        self.assertTrue(cu_app["verified"])
        self.assertTrue(any(m == "PUT" and p == "/contacts/cnt_12345678" for m, p, _, _ in fake.calls))

        for wf_cmd in ("contact-workflow-add", "contact-workflow-remove"):
            wf_prev = execute(
                parser().parse_args([wf_cmd, "--contact-id", "cnt_12345678", "--workflow-id", "wf_12345678"]),
                client_factory=lambda: fake,
            )
            wf_app = execute(
                parser().parse_args([
                    wf_cmd,
                    "--contact-id", "cnt_12345678",
                    "--workflow-id", "wf_12345678",
                    "--apply",
                    "--confirm-location", fake.location_id,
                    "--confirm-plan", wf_prev["plan"]["sha256"],
                ]),
                client_factory=lambda: fake,
            )
            self.assertTrue(wf_app["verified"])

        # Dynamic task dueDate (+7 days UTC, never hardcoded 2026-12-31)
        expected_due = (datetime.now(timezone.utc).date() + timedelta(days=7)).isoformat() + "T17:00:00Z"
        tk_prev = execute(
            parser().parse_args(["contact-task-upsert", "--contact-id", "cnt_12345678", "--title", "Dynamic due date test"]),
            client_factory=lambda: fake,
        )
        self.assertEqual(tk_prev["plan"]["proposed_request"]["payload"]["dueDate"], expected_due)

        nd_prev = execute(parser().parse_args(["contact-note-delete", "--contact-id", "cnt_12345678", "--note-id", "note_12345678"]), client_factory=lambda: fake)
        nd_app = execute(parser().parse_args(["contact-note-delete", "--contact-id", "cnt_12345678", "--note-id", "note_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", nd_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(nd_app["verified"])

        td_prev = execute(parser().parse_args(["contact-task-delete", "--contact-id", "cnt_12345678", "--task-id", "task_12345678"]), client_factory=lambda: fake)
        td_app = execute(parser().parse_args(["contact-task-delete", "--contact-id", "cnt_12345678", "--task-id", "task_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", td_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(td_app["verified"])

        cd_prev = execute(parser().parse_args(["contact-delete", "--contact-id", "cnt_12345678"]), client_factory=lambda: fake)
        cd_app = execute(parser().parse_args(["contact-delete", "--contact-id", "cnt_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", cd_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(cd_app["verified"])

        # 3. Opportunities: get, create, upsert, update (lost-reason -> /status), delete
        og = execute(parser().parse_args(["opportunity-get", "--opportunity-id", "opp_12345678"]), client_factory=lambda: fake)
        self.assertEqual(og["opportunity"]["id"], "opp_12345678")

        oc_prev = execute(parser().parse_args(["opportunity-create", "--pipeline-id", "pip_12345678", "--contact-id", "cnt_12345678", "--title", "Big Deal", "--monetary-value", "5000"]), client_factory=lambda: fake)
        oc_app = execute(parser().parse_args(["opportunity-create", "--pipeline-id", "pip_12345678", "--contact-id", "cnt_12345678", "--title", "Big Deal", "--monetary-value", "5000", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", oc_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(oc_app["verified"])

        ou_prev = execute(parser().parse_args(["opportunity-upsert", "--pipeline-id", "pip_12345678", "--contact-id", "cnt_12345678", "--title", "Upsert Deal"]), client_factory=lambda: fake)
        ou_app = execute(parser().parse_args(["opportunity-upsert", "--pipeline-id", "pip_12345678", "--contact-id", "cnt_12345678", "--title", "Upsert Deal", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", ou_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(ou_app["verified"])

        ol_prev = execute(parser().parse_args(["opportunity-update", "--opportunity-id", "opp_12345678", "--status", "lost", "--lost-reason-id", "rsn_12345678"]), client_factory=lambda: fake)
        self.assertEqual(ol_prev["plan"]["endpoint"], "/opportunities/opp_12345678/status")
        ol_app = execute(parser().parse_args(["opportunity-update", "--opportunity-id", "opp_12345678", "--status", "lost", "--lost-reason-id", "rsn_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", ol_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(ol_app["verified"])
        self.assertTrue(any(m == "PUT" and p == "/opportunities/opp_12345678/status" for m, p, _, _ in fake.calls))

        od_prev = execute(parser().parse_args(["opportunity-delete", "--opportunity-id", "opp_12345678"]), client_factory=lambda: fake)
        od_app = execute(parser().parse_args(["opportunity-delete", "--opportunity-id", "opp_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", od_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(od_app["verified"])

        # 4. Calendars & Appointments: ISO date -> epoch ms normalization, get, update, delete (DELETE /calendars/events/{eventId}!)
        slots_res = execute(
            parser().parse_args(["calendar-slots", "--calendar-id", "cal_12345678", "--start-date", "2026-12-01", "--end-date", "2026-12-02"]),
            client_factory=lambda: fake,
        )
        self.assertTrue(slots_res["start_date_ms"].isdigit())
        self.assertTrue(slots_res["end_date_ms"].isdigit())
        self.assertGreater(int(slots_res["end_date_ms"]), int(slots_res["start_date_ms"]))

        ag = execute(parser().parse_args(["appointment-get", "--event-id", "evt_12345678"]), client_factory=lambda: fake)
        self.assertEqual(ag["appointment"]["id"], "evt_12345678")

        au_prev = execute(parser().parse_args(["appointment-update", "--event-id", "evt_12345678", "--status", "showed", "--notes", "Attended", "--to-notify"]), client_factory=lambda: fake)
        au_app = execute(parser().parse_args(["appointment-update", "--event-id", "evt_12345678", "--status", "showed", "--notes", "Attended", "--to-notify", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", au_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(au_app["verified"])

        ad_prev = execute(parser().parse_args(["appointment-delete", "--event-id", "evt_12345678"]), client_factory=lambda: fake)
        self.assertEqual(ad_prev["plan"]["proposed_request"]["path"], "/calendars/events/evt_12345678")
        ad_app = execute(parser().parse_args(["appointment-delete", "--event-id", "evt_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", ad_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(ad_app["verified"])
        self.assertTrue(any(m == "DELETE" and p == "/calendars/events/evt_12345678" for m, p, _, _ in fake.calls))

        # 5. Form & Survey Submissions (strict PII-lean default vs --full)
        fs_lean = execute(parser().parse_args(["form-submissions", "--form-id", "frm_12345678"]), client_factory=lambda: fake)
        self.assertEqual(fs_lean["pii_mode"], "lean")
        sub0 = fs_lean["submissions"][0]
        self.assertNotIn("name", sub0)
        self.assertNotIn("email", sub0)
        self.assertEqual(sub0["others"]["full_name"], "[REDACTED_PII]")
        self.assertEqual(sub0["others"]["phone"], "[REDACTED_PII]")
        self.assertEqual(sub0["others"]["ip"], "[REDACTED_PII]")
        self.assertEqual(sub0["others"]["service_type"], "Roofing")

        fs_full = execute(parser().parse_args(["form-submissions", "--form-id", "frm_12345678", "--full"]), client_factory=lambda: fake)
        self.assertEqual(fs_full["pii_mode"], "full")
        self.assertEqual(fs_full["submissions"][0]["email"], "jane@example.com")

        ss_lean = execute(parser().parse_args(["survey-submissions", "--survey-id", "srv_12345678"]), client_factory=lambda: fake)
        self.assertNotIn("email", ss_lean["submissions"][0])
        self.assertEqual(ss_lean["submissions"][0]["others"]["first_name"], "[REDACTED_PII]")
        self.assertEqual(ss_lean["submissions"][0]["others"]["nps_score"], 10)

        # 6. Conversations: update, message-get, email-get (lean vs --full)
        cv_up_prev = execute(parser().parse_args(["conversation-update", "--conversation-id", "conv_12345678", "--unread-count", "0", "--starred"]), client_factory=lambda: fake)
        cv_up_app = execute(parser().parse_args(["conversation-update", "--conversation-id", "conv_12345678", "--unread-count", "0", "--starred", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", cv_up_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(cv_up_app["verified"])
        self.assertEqual(cv_up_app["readback"]["unreadCount"], 0)
        self.assertTrue(cv_up_app["readback"]["starred"])

        mg_lean = execute(parser().parse_args(["conversation-message-get", "--message-id", "msg_12345678"]), client_factory=lambda: fake)
        self.assertNotIn("body", mg_lean["message"])
        self.assertTrue(mg_lean["message"]["hasBody"])
        mg_full = execute(parser().parse_args(["conversation-message-get", "--message-id", "msg_12345678", "--full"]), client_factory=lambda: fake)
        self.assertEqual(mg_full["message"]["body"], "Private SMS text")

        eg_lean = execute(parser().parse_args(["conversation-email-get", "--email-id", "eml_12345678"]), client_factory=lambda: fake)
        self.assertNotIn("html", eg_lean["email"])
        eg_full = execute(parser().parse_args(["conversation-email-get", "--email-id", "eml_12345678", "--full"]), client_factory=lambda: fake)
        self.assertEqual(eg_full["email"]["subject"], "Private Subject")

        # 7. P1 Custom Objects v2, Associations & Custom Fields --model
        cf_opp = execute(parser().parse_args(["custom-fields", "--model", "opportunity"]), client_factory=lambda: fake)
        self.assertEqual(cf_opp["custom_fields"][0]["model"], "opportunity")

        oget = execute(parser().parse_args(["object-record-get", "--object-key", "custom_objects.vehicles", "--record-id", "rec_12345678"]), client_factory=lambda: fake)
        self.assertEqual(oget["record"]["properties"]["make"], "Ford")

        oup_prev = execute(parser().parse_args(["object-record-upsert", "--object-key", "custom_objects.vehicles", "--record-id", "rec_12345678", "--properties-json", '{"year": 2027}']), client_factory=lambda: fake)
        self.assertEqual(oup_prev["plan"]["proposed_request"]["query"], {"locationId": fake.location_id})
        oup_app = execute(parser().parse_args(["object-record-upsert", "--object-key", "custom_objects.vehicles", "--record-id", "rec_12345678", "--properties-json", '{"year": 2027}', "--apply", "--confirm-location", fake.location_id, "--confirm-plan", oup_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(oup_app["verified"])
        self.assertEqual(oup_app["readback"]["properties"]["year"], 2027)

        odel_prev = execute(parser().parse_args(["object-record-delete", "--object-key", "custom_objects.vehicles", "--record-id", "rec_12345678"]), client_factory=lambda: fake)
        odel_app = execute(parser().parse_args(["object-record-delete", "--object-key", "custom_objects.vehicles", "--record-id", "rec_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", odel_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(odel_app["verified"])

        orels = execute(parser().parse_args(["object-relations", "--record-id", "cnt_12345678"]), client_factory=lambda: fake)
        self.assertEqual(orels["count"], 1)

        orcr_prev = execute(parser().parse_args(["object-relation-create", "--association-id", "asc_12345678", "--first-record-id", "cnt_12345678", "--second-record-id", "rec_12345678"]), client_factory=lambda: fake)
        orcr_app = execute(parser().parse_args(["object-relation-create", "--association-id", "asc_12345678", "--first-record-id", "cnt_12345678", "--second-record-id", "rec_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", orcr_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(orcr_app["verified"])

        ordel_prev = execute(parser().parse_args(["object-relation-delete", "--relation-id", "rel_12345678"]), client_factory=lambda: fake)
        ordel_app = execute(parser().parse_args(["object-relation-delete", "--relation-id", "rel_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", ordel_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(ordel_app["verified"])

        # 8. P2 Social Planner, Products, and Invoices writes
        sp_prev = execute(parser().parse_args(["social-post-create", "--account-ids", "acc_12345678", "--user-id", "usr_12345678", "--summary", "Hello world", "--status", "draft"]), client_factory=lambda: fake)
        sp_app = execute(parser().parse_args(["social-post-create", "--account-ids", "acc_12345678", "--user-id", "usr_12345678", "--summary", "Hello world", "--status", "draft", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", sp_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(sp_app["verified"])

        spd_prev = execute(parser().parse_args(["social-post-delete", "--post-id", "post_created_99"]), client_factory=lambda: fake)
        spd_app = execute(parser().parse_args(["social-post-delete", "--post-id", "post_created_99", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", spd_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(spd_app["verified"])

        pr_prev = execute(parser().parse_args(["product-upsert", "--name", "Service Plan", "--product-type", "SERVICE"]), client_factory=lambda: fake)
        pr_app = execute(parser().parse_args(["product-upsert", "--name", "Service Plan", "--product-type", "SERVICE", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", pr_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(pr_app["verified"])

        prd_prev = execute(parser().parse_args(["product-delete", "--product-id", "prod_12345678"]), client_factory=lambda: fake)
        prd_app = execute(parser().parse_args(["product-delete", "--product-id", "prod_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", prd_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(prd_app["verified"])

        ic_prev = execute(parser().parse_args(["invoice-create", "--invoice-json", '{"name":"Test Invoice","currency":"USD"}']), client_factory=lambda: fake)
        ic_app = execute(parser().parse_args(["invoice-create", "--invoice-json", '{"name":"Test Invoice","currency":"USD"}', "--apply", "--confirm-location", fake.location_id, "--confirm-plan", ic_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(ic_app["verified"])

        is_prev = execute(parser().parse_args(["invoice-send", "--invoice-id", "inv_12345678", "--user-id", "usr_12345678"]), client_factory=lambda: fake)
        is_app = execute(parser().parse_args(["invoice-send", "--invoice-id", "inv_12345678", "--user-id", "usr_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", is_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(is_app["verified"])
        self.assertEqual(is_app["readback"]["status"], "sent")

        iv_prev = execute(parser().parse_args(["invoice-void", "--invoice-id", "inv_12345678"]), client_factory=lambda: fake)
        iv_app = execute(parser().parse_args(["invoice-void", "--invoice-id", "inv_12345678", "--apply", "--confirm-location", fake.location_id, "--confirm-plan", iv_prev["plan"]["sha256"]]), client_factory=lambda: fake)
        self.assertTrue(iv_app["verified"])
        self.assertEqual(iv_app["readback"]["status"], "void")

    def test_routes_json_cli_command_parity_and_knowledge_pack_integrity(self) -> None:
        import hashlib
        from legends_gohighlevel.cli import resolve_resources

        res = resolve_resources()
        routes_data = json.loads(Path(res["routes"]).read_text(encoding="utf-8"))
        routes_cmds: set[str] = set()
        for entry in routes_data["routes"]:
            self.assertIn("required_scopes", entry)
            self.assertIn("pagination_style", entry)
            routes_cmds.update(entry["commands"])

        # Collect all CLI subcommands from argparse
        cli_parser = parser()
        cli_cmds: set[str] = set()
        for action in cli_parser._actions:
            if getattr(action, "choices", None) and isinstance(action.choices, dict):
                cli_cmds.update(action.choices.keys())

        offline_or_local_cmds = {
            "doctor",
            "resources",
            "subaccount-config",
            "subaccount-profile-set",
            "subaccount-profile-use",
            "subaccount-profile-delete",
            "agency-config",
            "rebilling-audit",
            "scope-audit",
            "smtp-audit",
            "dashboard-audit",
            "a2p-preflight",
            "a2p-campaign-pack",
            "x-bridge-status",
        }
        # Every command listed in routes.json MUST exist in cli.py
        self.assertEqual(routes_cmds - cli_cmds, set(), f"routes.json lists unknown CLI commands: {routes_cmds - cli_cmds}")
        # Every API-backed CLI command MUST be cataloged in routes.json
        missing_from_routes = (cli_cmds - offline_or_local_cmds) - routes_cmds
        self.assertEqual(missing_from_routes, set(), f"CLI commands missing from routes.json: {missing_from_routes}")

        # Verify knowledge pack SHA-256 checksums and exact mirror with wiki/
        pack_path = Path(res["pack_manifest"])
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
        self.assertEqual(pack["version"], res["version"])
        for f_entry in pack["files"]:
            v_file = pack_path.parent / "vault" / f_entry["path"]
            self.assertTrue(v_file.is_file())
            self.assertEqual(hashlib.sha256(v_file.read_bytes()).hexdigest(), f_entry["sha256"])
        root_dir = Path(res["root"])
        vault_dir = pack_path.parent / "vault"
        mirrored_pairs = [
            (root_dir / "wiki" / "agency-governance.md", vault_dir / "agency-governance.md"),
            (root_dir / "wiki" / "authentication.md", vault_dir / "authentication.md"),
            (root_dir / "wiki" / "crm-operations.md", vault_dir / "crm-operations.md"),
            (root_dir / "wiki" / "email-and-deliverability.md", vault_dir / "email-and-deliverability.md"),
            (root_dir / "wiki" / "internal-backend-and-dashboards.md", vault_dir / "internal-backend-and-dashboards.md"),
            (root_dir / "wiki" / "troubleshooting.md", vault_dir / "troubleshooting.md"),
            (root_dir / "references" / "sources.md", vault_dir / "sources.md"),
            (root_dir / "templates" / "change-receipt.md", vault_dir / "templates" / "change-receipt.md"),
            (root_dir / "templates" / "subaccount-inventory.md", vault_dir / "templates" / "subaccount-inventory.md"),
            (root_dir / "templates" / "unnerf-audit-receipt.md", vault_dir / "templates" / "unnerf-audit-receipt.md"),
        ]
        for src_file, dst_file in mirrored_pairs:
            self.assertEqual(
                src_file.read_bytes(),
                dst_file.read_bytes(),
                f"{dst_file.relative_to(root_dir)} drifted from {src_file.relative_to(root_dir)}",
            )


class Stage4ABattleTestRegressionTests(unittest.TestCase):
    def test_custom_value_and_delete_eventual_consistency_readback_retry(self) -> None:
        from legends_gohighlevel.crm import (
            apply_contact_delete_plan,
            apply_custom_value_plan,
            apply_opportunity_delete_plan,
            make_contact_delete_plan,
            make_custom_value_plan,
            make_opportunity_delete_plan,
        )

        class LaggyClient:
            def __init__(self) -> None:
                self.location_id = "loc_lag_12345678"
                self.auth_kind = "pit"
                self.last_rate_limits = {"burst_remaining": 90, "daily_remaining": 199900}
                self.cv_reads_after_write = 0
                self.cv_mode = "initial"
                self.contact_del_reads = 0
                self.opp_del_reads = 0

            def request(self, method: str, path: str, body: dict | None = None, query: dict | None = None, version: str = API_VERSION) -> dict:
                if method == "GET" and path == f"/locations/{self.location_id}/customValues":
                    if self.cv_mode == "initial":
                        return {"customValues": []}
                    self.cv_reads_after_write += 1
                    if self.cv_mode == "created":
                        if self.cv_reads_after_write < 3:
                            return {"customValues": []}
                        return {"customValues": [{"id": "cv_lag_12345678", "name": "canary", "fieldKey": "{{ custom_values.canary }}", "value": "val-1"}]}
                    if self.cv_mode == "updated":
                        if self.cv_reads_after_write < 3:
                            return {"customValues": [{"id": "cv_lag_12345678", "name": "canary", "fieldKey": "{{ custom_values.canary }}", "value": "val-1"}]}
                        return {"customValues": [{"id": "cv_lag_12345678", "name": "canary", "fieldKey": "{{ custom_values.canary }}", "value": "val-2"}]}
                    if self.cv_mode == "deleted":
                        if self.cv_reads_after_write < 3:
                            return {"customValues": [{"id": "cv_lag_12345678", "name": "canary", "fieldKey": "{{ custom_values.canary }}", "value": "val-2"}]}
                        return {"customValues": []}
                    if self.cv_mode == "stuck_deleted":
                        return {"customValues": [{"id": "cv_lag_12345678", "name": "canary", "fieldKey": "{{ custom_values.canary }}", "value": "val-2"}]}
                if method == "POST" and path == f"/locations/{self.location_id}/customValues":
                    self.cv_mode = "created"
                    self.cv_reads_after_write = 0
                    return {"customValue": {"id": "cv_lag_12345678", **(body or {})}}
                if method == "PUT" and path == f"/locations/{self.location_id}/customValues/cv_lag_12345678":
                    self.cv_mode = "updated"
                    self.cv_reads_after_write = 0
                    return {"customValue": {"id": "cv_lag_12345678", **(body or {})}}
                if method == "DELETE" and path == f"/locations/{self.location_id}/customValues/cv_lag_12345678":
                    self.cv_mode = "deleted" if self.cv_mode != "trigger_stuck" else "stuck_deleted"
                    self.cv_reads_after_write = 0
                    return {"succeeded": True}
                if method == "GET" and path == "/contacts/cnt_lag_12345678":
                    self.contact_del_reads += 1
                    if self.contact_del_reads <= 2:
                        return {"contact": {"id": "cnt_lag_12345678", "tags": []}}
                    raise HighLevelError("HighLevel HTTP 404", status_code=404)
                if method == "DELETE" and path == "/contacts/cnt_lag_12345678":
                    return {"succeeded": True}
                if method == "GET" and path == "/opportunities/opp_lag_12345678":
                    self.opp_del_reads += 1
                    if self.opp_del_reads <= 2:
                        return {"opportunity": {"id": "opp_lag_12345678", "name": "Deal", "status": "open"}}
                    raise HighLevelError("HighLevel HTTP 404", status_code=404)
                if method == "DELETE" and path == "/opportunities/opp_lag_12345678":
                    return {"succeeded": True}
                raise AssertionError(f"Unexpected call: {method} {path}")

        lag = LaggyClient()
        # 1. Create succeeds on attempt 3 after 2 stale list reads
        p_create = make_custom_value_plan(lag, name="canary", value="val-1")
        r_create = apply_custom_value_plan(
            lag,
            p_create,
            confirm_location=lag.location_id,
            confirm_plan=p_create["sha256"],
            readback_delays=[0, 0, 0, 0],
        )
        self.assertTrue(r_create["verified"])
        self.assertEqual(lag.cv_reads_after_write, 3)
        self.assertEqual(r_create["rate_limits"]["burst_remaining"], 90)

        # 2. Update succeeds on attempt 3 after 2 stale list reads
        p_upd = make_custom_value_plan(lag, name="canary", value="val-2")
        r_upd = apply_custom_value_plan(
            lag,
            p_upd,
            confirm_location=lag.location_id,
            confirm_plan=p_upd["sha256"],
            readback_delays=[0, 0, 0, 0],
        )
        self.assertTrue(r_upd["verified"])
        self.assertEqual(r_upd["readback"]["value"], "val-2")
        self.assertEqual(lag.cv_reads_after_write, 3)
        self.assertIn("rate_limits", r_upd)

        # 3. Delete succeeds on attempt 3 after 2 stale list reads
        p_del = make_custom_value_plan(lag, name="canary", custom_value_id="cv_lag_12345678", delete=True)
        r_del = apply_custom_value_plan(
            lag,
            p_del,
            confirm_location=lag.location_id,
            confirm_plan=p_del["sha256"],
            readback_delays=[0, 0, 0, 0],
        )
        self.assertTrue(r_del["verified"])
        self.assertEqual(lag.cv_reads_after_write, 3)
        self.assertIn("rate_limits", r_del)

        # 4. Exhausted retries still fail closed
        lag.cv_mode = "trigger_stuck"
        with self.assertRaises(HighLevelError) as ctx_stuck:
            apply_custom_value_plan(
                lag,
                p_del,
                confirm_location=lag.location_id,
                confirm_plan=p_del["sha256"],
                readback_delays=[0, 0],
            )
        self.assertIn("still present", str(ctx_stuck.exception))

        # 5. Contact & Opportunity delete readbacks tolerate brief lag
        cd_plan = make_contact_delete_plan(lag, contact_id="cnt_lag_12345678")
        cd_res = apply_contact_delete_plan(
            lag,
            cd_plan,
            confirm_location=lag.location_id,
            confirm_plan=cd_plan["sha256"],
            readback_delays=[0, 0, 0],
        )
        self.assertTrue(cd_res["verified"])

        od_plan = make_opportunity_delete_plan(lag, opportunity_id="opp_lag_12345678")
        od_res = apply_opportunity_delete_plan(
            lag,
            od_plan,
            confirm_location=lag.location_id,
            confirm_plan=od_plan["sha256"],
            readback_delays=[0, 0, 0],
        )
        self.assertTrue(od_res["verified"])

    def test_conversation_messages_pii_lean_default_vs_full(self) -> None:
        class MsgClient:
            location_id = "loc_msg_12345678"
            auth_kind = "pit"
            last_rate_limits = {}

            def request(self, method: str, path: str, body=None, query=None, version=API_VERSION):
                return {
                    "messages": {
                        "messages": [
                            {
                                "id": "msg_abc_12345678",
                                "type": "TYPE_EMAIL",
                                "direction": "inbound",
                                "status": "delivered",
                                "subject": "Secret Verification Code 999999",
                                "body": "Here is your private JWT token eyJhbGciOi...",
                                "dateAdded": "2026-11-29T10:00:00Z",
                            }
                        ],
                        "lastMessageId": "msg_abc_12345678",
                        "nextPage": False,
                    }
                }

        fake = MsgClient()
        lean = execute(
            parser().parse_args(["conversation-messages", "--conversation-id", "conv_12345678"]),
            client_factory=lambda: fake,
        )
        self.assertEqual(lean["pii_mode"], "lean")
        self.assertEqual(lean["count"], 1)
        m0 = lean["messages"][0]
        self.assertNotIn("body", m0)
        self.assertNotIn("subject", m0)
        self.assertTrue(m0["hasBody"])
        self.assertEqual(m0["bodyLength"], len("Here is your private JWT token eyJhbGciOi..."))

        full = execute(
            parser().parse_args(["conversation-messages", "--conversation-id", "conv_12345678", "--full"]),
            client_factory=lambda: fake,
        )
        self.assertEqual(full["pii_mode"], "full")
        self.assertEqual(full["messages"][0]["subject"], "Secret Verification Code 999999")
        self.assertEqual(full["messages"][0]["body"], "Here is your private JWT token eyJhbGciOi...")

    def test_opportunities_and_contacts_pagination_has_more_final_page(self) -> None:
        class PagClient:
            location_id = "loc_pag_12345678"
            auth_kind = "pit"
            last_rate_limits = {"burst_remaining": 95}

            def __init__(self) -> None:
                self.opp_resp: dict = {}
                self.contact_resp: dict = {}

            def request(self, method: str, path: str, body=None, query=None, version=API_VERSION):
                if path == "/opportunities/search":
                    return self.opp_resp
                if path in {"/contacts/", "/contacts/search"}:
                    return self.contact_resp
                raise AssertionError(f"Unexpected {method} {path}")

        pag = PagClient()
        # GHL echoes BOTH startAfterId AND nextPageUrl on final page while nextPage is ""
        pag.opp_resp = {
            "opportunities": [{"id": f"opp_{i}", "name": f"Deal {i}", "status": "open"} for i in range(4)],
            "meta": {
                "total": 4,
                "currentPage": 1,
                "nextPage": "",
                "nextPageUrl": "https://services.leadconnectorhq.com/opportunities/search?limit=5&startAfterId=opp_3",
                "startAfter": 1700000000,
                "startAfterId": "opp_3",
            },
        }
        res_final = execute(parser().parse_args(["opportunities", "--limit", "5"]), client_factory=lambda: pag)
        self.assertFalse(res_final["pagination"]["has_more"])

        # Page 2 of 2 with limit=1, echoed nextPageUrl, and empty nextPage
        pag.opp_resp = {
            "opportunities": [{"id": "opp_2", "name": "Deal 2", "status": "open"}],
            "meta": {
                "total": 2,
                "currentPage": 2,
                "nextPage": "",
                "nextPageUrl": "https://services.leadconnectorhq.com/opportunities/search?limit=1&page=2&startAfterId=opp_2",
                "startAfter": 1700000001,
                "startAfterId": "opp_2",
            },
        }
        res_p2 = execute(parser().parse_args(["opportunities", "--page", "2", "--limit", "1"]), client_factory=lambda: pag)
        self.assertFalse(res_p2["pagination"]["has_more"])

        # Page 1 of 2 with nextPage=2 -> has_more True
        pag.opp_resp = {
            "opportunities": [{"id": "opp_1", "name": "Deal 1", "status": "open"}],
            "meta": {
                "total": 2,
                "currentPage": 1,
                "nextPage": 2,
                "nextPageUrl": "https://services.leadconnectorhq.com/opportunities/search?limit=1&page=1&startAfterId=opp_1",
                "startAfter": 1700000000,
                "startAfterId": "opp_1",
            },
        }
        res_p1 = execute(parser().parse_args(["opportunities", "--page", "1", "--limit", "1"]), client_factory=lambda: pag)
        self.assertTrue(res_p1["pagination"]["has_more"])

        # Fallback when nextPage key is absent from meta
        pag.opp_resp = {
            "opportunities": [{"id": "opp_1", "name": "Deal 1"}, {"id": "opp_2", "name": "Deal 2"}],
            "meta": {"total": 2, "currentPage": 1, "startAfterId": "opp_2"},
        }
        res_exact = execute(parser().parse_args(["opportunities", "--limit", "2"]), client_factory=lambda: pag)
        self.assertFalse(res_exact["pagination"]["has_more"])

        # Contacts dual-cursor final short page (GHL still echoes nextPageUrl + nextPage: 2 + startAfterId)
        pag.contact_resp = {
            "contacts": [{"id": "cnt_1", "tags": []}],
            "meta": {
                "total": 124,
                "nextPage": 2,
                "nextPageUrl": "https://services.leadconnectorhq.com/contacts/?limit=5&startAfterId=cnt_1",
                "startAfterId": "cnt_1",
            },
        }
        c_get = execute(parser().parse_args(["contacts", "--limit", "5"]), client_factory=lambda: pag)
        self.assertFalse(c_get["pagination"]["has_more"])

        # Contacts POST /contacts/search final page where total == page * limit
        pag.contact_resp = {
            "contacts": [{"id": "cnt_1", "tags": []}, {"id": "cnt_2", "tags": []}],
            "total": 2,
        }
        c_post = execute(parser().parse_args(["contacts", "--page", "1", "--limit", "2"]), client_factory=lambda: pag)
        self.assertFalse(c_post["pagination"]["has_more"])

    def test_objects_system_defined_standard_flag_and_type(self) -> None:
        class ObjClient:
            location_id = "loc_obj_12345678"
            auth_kind = "pit"
            last_rate_limits = {"burst_remaining": 90}

            def request(self, method: str, path: str, body=None, query=None, version=API_VERSION):
                return {
                    "objects": [
                        {"id": "obj_bus", "key": "business", "type": "SYSTEM_DEFINED", "labels": {"singular": "Company"}},
                        {"id": "obj_opp", "key": "opportunity", "type": "SYSTEM_DEFINED", "labels": {"singular": "Opportunity"}},
                        {"id": "obj_cnt", "key": "contact", "type": "SYSTEM_DEFINED", "labels": {"singular": "Contact"}},
                        {"id": "obj_veh", "key": "custom_objects.vehicles", "type": "USER_DEFINED", "labels": {"singular": "Vehicle"}},
                    ]
                }

        res = execute(parser().parse_args(["objects"]), client_factory=lambda: ObjClient())
        by_key = {o["key"]: o for o in res["objects"]}
        for std_key in ("business", "opportunity", "contact"):
            self.assertTrue(by_key[std_key]["standard"])
            self.assertEqual(by_key[std_key]["type"], "SYSTEM_DEFINED")
        self.assertFalse(by_key["custom_objects.vehicles"]["standard"])
        self.assertEqual(by_key["custom_objects.vehicles"]["type"], "USER_DEFINED")

    def test_unknown_profile_raises_explicit_error_and_lists_available(self) -> None:
        from legends_gohighlevel.api import load_subaccount_config

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            cfg_file.write_text(
                json.dumps(
                    {
                        "default_profile": "alpha",
                        "profiles": {
                            "alpha": {"name": "Alpha", "location_id": "loc_alpha_123456", "pit": "pit-1234567890abcdef"},
                            "beta": {"name": "Beta", "location_id": "loc_beta_1234567", "pit": "pit-abcdef1234567890"},
                        },
                    }
                ),
                encoding="utf-8",
            )
            pit_file = Path(tmp) / "gamma.txt"
            pit_file.write_text("pit-us-valid-token-999999\n", encoding="utf-8")

            with patch.dict(os.environ, {"GHL_CONFIG_FILE": str(cfg_file)}, clear=False):
                os.environ.pop("GHL_PROFILE", None)
                # Unknown explicit profile fails immediately with available profiles list
                with self.assertRaises(HighLevelError) as ctx:
                    load_subaccount_config(profile="nonexistent_profile_xyz")
                self.assertIn("Unknown sub-account profile 'nonexistent_profile_xyz'", str(ctx.exception))
                self.assertIn("alpha, beta", str(ctx.exception))

                # Unknown GHL_PROFILE env var also fails explicitly
                with patch.dict(os.environ, {"GHL_PROFILE": "missing_env_prof"}, clear=False):
                    with self.assertRaises(HighLevelError) as ctx_env:
                        load_subaccount_config()
                    self.assertIn("Unknown sub-account profile 'missing_env_prof'", str(ctx_env.exception))

                # subaccount-config without --profile works cleanly
                cfg_ok = execute(parser().parse_args(["subaccount-config"]))
                self.assertEqual(cfg_ok["selected_profile"], "alpha")

                # subaccount-profile-set creating a brand new profile works cleanly
                created = execute(
                    parser().parse_args(
                        [
                            "subaccount-profile-set",
                            "--profile-name",
                            "gamma",
                            "--location-id",
                            "loc_gamma_123456",
                            "--pit",
                            f"@{pit_file}",
                        ]
                    )
                )
                self.assertEqual(created["profile"], "gamma")
                self.assertIn("gamma", created["config"]["profiles"])

    def test_get_errors_omit_failed_write_warning_while_writes_keep_it(self) -> None:
        from legends_gohighlevel.api import BackendClient

        client = Client(token="pit-valid-token-value-12345", location_id="loc_12345678")
        http_400_get = urllib.error.HTTPError(
            "https://services.leadconnectorhq.com/contacts/cnt_missing_1234",
            400,
            "Bad Request",
            {},
            io.BytesIO(b"{}"),
        )
        with patch.object(client.opener, "open", side_effect=http_400_get):
            with self.assertRaises(HighLevelError) as ctx_get:
                client.request("GET", "/contacts/cnt_missing_1234")
        self.assertNotIn("A failed write may have reached the service.", str(ctx_get.exception))

        with patch.object(client.opener, "open", side_effect=urllib.error.URLError("down")):
            with self.assertRaises(HighLevelError) as ctx_get_conn:
                client.request("GET", "/contacts/cnt_missing_1234")
        self.assertNotIn("repeating a write", str(ctx_get_conn.exception))

        http_400_post = urllib.error.HTTPError(
            "https://services.leadconnectorhq.com/contacts/upsert",
            400,
            "Bad Request",
            {},
            io.BytesIO(b'{"message":"invalid"}'),
        )
        with patch.object(client.opener, "open", side_effect=http_400_post):
            with self.assertRaises(HighLevelError) as ctx_post:
                client.request("POST", "/contacts/upsert", body={"locationId": client.location_id})
        self.assertIn("A failed write may have reached the service.", str(ctx_post.exception))

        bclient = BackendClient(token_id="tok-valid-backend-token-12345", company_id="cmp_12345678")
        b_err_get = urllib.error.HTTPError(
            "https://backend.leadconnectorhq.com/locations/search",
            400,
            "Bad Request",
            {},
            io.BytesIO(b"{}"),
        )
        with patch.object(bclient.opener, "open", side_effect=b_err_get):
            with self.assertRaises(HighLevelError) as ctx_bget:
                bclient.request("GET", "/locations/search")
        self.assertNotIn("A failed write may have reached the service.", str(ctx_bget.exception))

        with patch.object(bclient.opener, "open", side_effect=urllib.error.URLError("down")):
            with self.assertRaises(HighLevelError) as ctx_bget_conn:
                bclient.request("GET", "/locations/search")
        self.assertNotIn("repeating a write", str(ctx_bget_conn.exception))

        b_err_put = urllib.error.HTTPError(
            "https://backend.leadconnectorhq.com/locations/loc_12345678",
            400,
            "Bad Request",
            {},
            io.BytesIO(b"{}"),
        )
        with patch.object(bclient.opener, "open", side_effect=b_err_put):
            with self.assertRaises(HighLevelError) as ctx_bput:
                bclient.request("PUT", "/locations/loc_12345678", body={"name": "Test"})
        self.assertIn("A failed write may have reached the service.", str(ctx_bput.exception))

    def test_subaccount_update_and_rebrand_pit_warnings_and_lowercase_url_hostname(self) -> None:
        from legends_gohighlevel.crm import make_subaccount_rebrand_plan, make_subaccount_update_plan

        class RebrandClient:
            def __init__(self, auth_kind: str = "pit") -> None:
                self.location_id = "loc_reb_12345678"
                self.auth_kind = auth_kind
                self.last_rate_limits = {"burst_remaining": 95}

            def request(self, method: str, path: str, body=None, query=None, version=API_VERSION):
                if path == f"/locations/{self.location_id}":
                    return {
                        "location": {
                            "id": self.location_id,
                            "name": "Rankenstein HQ",
                            "website": "https://rankenstein.pro",
                            "logoUrl": "https://cdn.rankenstein.pro/BrandLogo.png",
                        }
                    }
                if path == f"/locations/{self.location_id}/customValues":
                    return {
                        "customValues": [
                            {"id": "cv_12345678", "name": "Booking Link", "fieldKey": "{{ custom_values.booking }}", "value": "https://rankenstein.pro/BookNow"},
                            {"id": "cv_22345678", "name": "Brand Name", "fieldKey": "{{ custom_values.brand }}", "value": "Rankenstein Pro"},
                        ]
                    }
                if path == "/links/":
                    return {"links": [{"id": "lnk_12345678", "name": "Rankenstein CTA", "redirectTo": "https://rankenstein.pro/OfferPage"}]}
                if path == "/calendars/":
                    return {"calendars": []}
                raise AssertionError(f"Unexpected {method} {path}")

        pit_cli = RebrandClient(auth_kind="pit")
        su_plan = make_subaccount_update_plan(pit_cli, name="Canary Brand")
        self.assertIn("warnings", su_plan)
        self.assertTrue(any("locations.write" in w and "403" in w for w in su_plan["warnings"]))

        reb_plan = make_subaccount_rebrand_plan(
            pit_cli,
            name="Canary Brand",
            replace_pairs=[("Rankenstein", "CanaryBrand")],
        )
        self.assertIn("warnings", reb_plan)
        self.assertTrue(any("locations.write" in w and "location-rebrand" in w for w in reb_plan["warnings"]))
        self.assertEqual(reb_plan["business_profile_update"]["after"]["website"], "https://canarybrand.pro")
        self.assertEqual(reb_plan["business_profile_update"]["after"]["logoUrl"], "https://cdn.canarybrand.pro/BrandLogo.png")
        cv_by_name = {m["name"]: m["after_value"] for m in reb_plan["custom_value_mutations"]}
        self.assertEqual(cv_by_name["Booking Link"], "https://canarybrand.pro/BookNow")
        self.assertEqual(cv_by_name["Brand Name"], "CanaryBrand Pro")
        self.assertEqual(reb_plan["trigger_link_mutations"][0]["after_redirect_to"], "https://canarybrand.pro/OfferPage")

        bearer_cli = RebrandClient(auth_kind="bearer")
        self.assertNotIn("warnings", make_subaccount_update_plan(bearer_cli, name="Canary Brand"))

    def test_ux_polish_rate_limits_voice_pagination_contact_before_calendar_slots_doctor_skipped_and_hints(self) -> None:
        from legends_gohighlevel.crm import (
            apply_contact_note_plan,
            apply_contact_tag_plan,
            apply_contact_upsert_plan,
            apply_opportunity_update_plan,
            apply_tag_plan,
            inspect_profiles_matrix,
            list_calendar_free_slots,
            list_voice_ai_calls,
            make_contact_note_plan,
            make_contact_tag_plan,
            make_contact_upsert_plan,
            make_invoice_send_plan,
            make_invoice_void_plan,
            make_opportunity_update_plan,
            make_tag_plan,
            probe_live_lanes,
        )
        from legends_gohighlevel.social import list_social_accounts, list_social_posts

        fake = V040ZeroFrictionSubaccountTests()._make_v040_client()

        # #8: rate_limits on social-accounts, social-posts, profiles-matrix, and older CRM apply handlers
        sa = list_social_accounts(fake)
        self.assertEqual(sa["rate_limits"]["burst_remaining"], 98)

        class SocialPostsFake:
            location_id = "loc_soc_12345678"
            last_rate_limits = {"burst_remaining": 97}

            def request(self, method, path, body=None, query=None, version=API_VERSION):
                return {"results": {"posts": []}}

        sp = list_social_posts(SocialPostsFake())
        self.assertEqual(sp["rate_limits"]["burst_remaining"], 97)

        mat = inspect_profiles_matrix(profiles=["alpha"], client_factory=lambda profile=None: fake)
        self.assertEqual(mat["profiles"][0]["rate_limits"]["burst_remaining"], 98)

        # #9: voice-ai-calls --page and pagination block
        class VoiceFake:
            location_id = "loc_vai_12345678"
            last_rate_limits = {"burst_remaining": 96}
            seen_query = None

            def request(self, method, path, body=None, query=None, version=API_VERSION):
                self.seen_query = query
                return {"callLogs": [{"id": f"call_{i}", "status": "completed"} for i in range(10)], "totalRecords": 25}

        vf = VoiceFake()
        vcalls = execute(parser().parse_args(["voice-ai-calls", "--page", "2", "--limit", "10"]), client_factory=lambda: vf)
        self.assertEqual(vf.seen_query["page"], 2)
        self.assertEqual(vcalls["pagination"], {"style": "page", "page": 2, "limit": 10, "total": 25, "has_more": True})
        vcalls_last = list_voice_ai_calls(vf, limit=10, page=3)
        self.assertFalse(vcalls_last["pagination"]["has_more"])

        # #10: contact-upsert --contact-id preview includes PII-lean before snapshot + changed fields
        cu_plan = make_contact_upsert_plan(fake, contact_id="cnt_12345678", company_name="Canary Updated")
        self.assertIn("before", cu_plan)
        self.assertEqual(cu_plan["before"]["id"], "cnt_12345678")
        self.assertEqual(cu_plan["before"]["companyName"], "Acme LLC")
        self.assertNotIn("email", cu_plan["before"])
        self.assertNotIn("phone", cu_plan["before"])
        cu_app = apply_contact_upsert_plan(fake, cu_plan, confirm_location=fake.location_id, confirm_plan=cu_plan["sha256"])
        self.assertIn("rate_limits", cu_app)

        # #8 continued: rate_limits on tag, contact-tag, contact-note, opportunity-update apply
        t_plan = make_tag_plan(fake, name="vip")
        t_app = apply_tag_plan(fake, t_plan, confirm_location=fake.location_id, confirm_plan=t_plan["sha256"])
        self.assertIn("rate_limits", t_app)

        orig_req = fake.request
        def _req_with_notes_tags(method, path, body=None, query=None, version=API_VERSION):
            if method == "POST" and path.endswith("/tags"):
                fake.contacts["cnt_12345678"]["tags"] = list(set(fake.contacts["cnt_12345678"]["tags"] + (body or {}).get("tags", [])))
                return {"tags": fake.contacts["cnt_12345678"]["tags"]}
            if method == "POST" and path.endswith("/notes"):
                return {"note": {"id": "note_new_123456", "body": (body or {}).get("body")}}
            return orig_req(method, path, body=body, query=query, version=version)

        fake.request = _req_with_notes_tags
        ct_plan = make_contact_tag_plan(fake, contact_id="cnt_12345678", tags=["stage4a"])
        ct_app = apply_contact_tag_plan(fake, ct_plan, confirm_location=fake.location_id, confirm_plan=ct_plan["sha256"], readback_delays=[0])
        self.assertIn("rate_limits", ct_app)

        cn_plan = make_contact_note_plan(fake, contact_id="cnt_12345678", body="Note check")
        cn_app = apply_contact_note_plan(fake, cn_plan, confirm_location=fake.location_id, confirm_plan=cn_plan["sha256"])
        self.assertIn("rate_limits", cn_app)

        ou_plan = make_opportunity_update_plan(fake, opportunity_id="opp_12345678", monetary_value=3000.0)
        ou_app = apply_opportunity_update_plan(fake, ou_plan, confirm_location=fake.location_id, confirm_plan=ou_plan["sha256"], readback_delays=[0])
        self.assertIn("rate_limits", ou_app)

        # #11: calendar-slots validates start_ms <= end_ms locally before any network call
        fake.calls.clear()
        with self.assertRaises(HighLevelError) as ctx_slots:
            list_calendar_free_slots(fake, calendar_id="cal_12345678", start_date="2026-12-10", end_date="2026-12-01")
        self.assertIn("must not be after", str(ctx_slots.exception))
        self.assertEqual(fake.calls, [])

        # #12: doctor --live --all-lanes tracks lanes_skipped separately from lanes_passed
        fake_no_cal = V040ZeroFrictionSubaccountTests()._make_v040_client()
        fake_no_cal.calendars = []
        probe = probe_live_lanes(fake_no_cal, all_lanes=True)
        self.assertTrue(probe["ok"])
        self.assertEqual(probe["lanes_skipped"], 1)
        self.assertEqual(probe["lanes_passed"], probe["lanes_total"] - 1)
        cal_ev_lane = next(l for l in probe["lanes"] if l["lane"] == "calendar_events")
        self.assertTrue(cal_ev_lane.get("skipped"))

        # #14: invoice-send / invoice-void preview surfaces 24-hex ObjectId hint on HTTP 500
        fake_inv = V040ZeroFrictionSubaccountTests()._make_v040_client()
        fake_inv.fail_paths[("GET", "/invoices/syntheticInv12345")] = HighLevelError("HighLevel HTTP 500 (Internal server error)", status_code=500)
        with self.assertRaises(HighLevelError) as ctx_isend:
            make_invoice_send_plan(fake_inv, invoice_id="syntheticInv12345", user_id="usr_12345678")
        self.assertIn("24-character hex", str(ctx_isend.exception))
        with self.assertRaises(HighLevelError) as ctx_ivoid:
            make_invoice_void_plan(fake_inv, invoice_id="syntheticInv12345")
        self.assertIn("24-character hex", str(ctx_ivoid.exception))

        # #15: contact-get on bare HTTP 400 surfaces clear not-found/invalid-ID detail
        fake_cnt = V040ZeroFrictionSubaccountTests()._make_v040_client()
        fake_cnt.fail_paths[("GET", "/contacts/ZZZZZZZZZZZZZZZZ9999")] = HighLevelError(
            "HighLevel HTTP 400; inspect token scopes, location ID, or service status. No automatic retry.",
            status_code=400,
            error_kind="validation_error",
        )
        with self.assertRaises(HighLevelError) as ctx_cget:
            execute(parser().parse_args(["contact-get", "--contact-id", "ZZZZZZZZZZZZZZZZ9999"]), client_factory=lambda: fake_cnt)
        self.assertIn("not found or invalid contact ID", str(ctx_cget.exception))
        self.assertNotIn("A failed write may have reached the service.", str(ctx_cget.exception))


class Stage4CCarbonPass1RemediationTests(unittest.TestCase):
    def test_high01_dot_segment_path_traversal_rejected(self) -> None:
        from legends_gohighlevel.api import (
            CONTAINER_RE,
            SSH_TARGET_RE,
            BackendClient,
            Client,
            save_subaccount_profile,
            valid_object_key,
        )

        self.assertEqual(valid_object_key("custom_objects.vehicles"), "custom_objects.vehicles")
        for bad_key in ("..", "a..b", ".abc", "abc.", "a"):
            with self.assertRaises(HighLevelError):
                valid_object_key(bad_key)

        c = Client(token="pit-1234567890abcdef", location_id="loc_12345678")
        self.assertTrue(c._allowed_path("/objects/custom_objects.vehicles"))
        self.assertTrue(c._allowed_write_path("/objects/custom_objects.vehicles/records"))
        for bad_path in (
            "/objects/..",
            "/objects/a..b",
            "/objects/../records",
            "/objects/../records/search",
            "/objects/../records/rec_12345678",
            "/associations/objectKey/..",
            "/associations/objectKey/a..b",
        ):
            self.assertFalse(c._allowed_path(bad_path), f"Expected _allowed_path to reject {bad_path}")
            self.assertFalse(c._allowed_write_path(bad_path), f"Expected _allowed_write_path to reject {bad_path}")

        b = BackendClient(token_id="tok_backend_12345678", company_id="cmp_12345678")
        self.assertTrue(b._allowed_path("/email-isv/feature/domain/mail.example.com"))
        self.assertTrue(b._allowed_write_path("/email-isv/feature/domain/set-default-headers/mail.example.com"))
        for bad_bpath in (
            "/email-isv/feature/domain/..",
            "/email-isv/feature/domain/a..b",
            "/email-isv/feature/domain/set-default-headers/..",
            "/email-isv/feature/domain/unset-default-headers/a..b",
        ):
            self.assertFalse(b._allowed_path(bad_bpath), f"Expected BackendClient _allowed_path to reject {bad_bpath}")
            self.assertFalse(b._allowed_write_path(bad_bpath), f"Expected BackendClient _allowed_write_path to reject {bad_bpath}")

        self.assertIsNotNone(CONTAINER_RE.fullmatch("ghl-worker.1"))
        self.assertIsNone(CONTAINER_RE.fullmatch(".."))
        self.assertIsNone(CONTAINER_RE.fullmatch("a..b"))
        self.assertIsNotNone(SSH_TARGET_RE.fullmatch("ubuntu@10.0.0.1"))
        self.assertIsNotNone(SSH_TARGET_RE.fullmatch("user.name@worker-1.example.com"))
        for bad_ssh in ("..@host", "user@..", "user@a..b", ".user@host", "user@.host", "user@host."):
            self.assertIsNone(SSH_TARGET_RE.fullmatch(bad_ssh), f"Expected SSH_TARGET_RE to reject {bad_ssh}")

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            with mock.patch.dict(os.environ, {"GHL_CONFIG_FILE": str(cfg_file)}, clear=False):
                with self.assertRaises(HighLevelError):
                    save_subaccount_profile(
                        profile="..",
                        location_id="loc_12345678",
                        pit="pit-1234567890abcdef",
                    )

    def test_high02_delete_last_profile_wipes_root_pit_and_handles_stale_ghl_profile(self) -> None:
        from legends_gohighlevel.api import delete_subaccount_profile, save_subaccount_profile

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            env = {
                "GHL_CONFIG_FILE": str(cfg_file),
                "GHL_PROFILE": "temp-client",
                "GHL_PIT": "",
                "GHL_ACCESS_TOKEN": "",
                "GHL_LOCATION_ID": "",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                save_subaccount_profile(
                    profile="temp-client",
                    location_id="loc_temp_12345",
                    pit="pit-1234567890abcdef",
                    set_default=True,
                )
                deleted = delete_subaccount_profile(profile="temp-client")
                self.assertEqual(deleted["deleted_profile"], "temp-client")
                self.assertIsNone(deleted["default_profile"])
                self.assertFalse(deleted["config"]["token_present"])
                self.assertEqual(deleted["config"]["location_id"], "")
                raw_disk = json.loads(cfg_file.read_text(encoding="utf-8"))
                self.assertNotIn("pit", raw_disk)
                self.assertNotIn("token", raw_disk)
                self.assertNotIn("location_id", raw_disk)
                self.assertEqual(raw_disk["profiles"], {})

    def test_high03_invoice_send_payload_and_plan_hash(self) -> None:
        from legends_gohighlevel.crm import make_invoice_send_plan

        fake = V040ZeroFrictionSubaccountTests()._make_v040_client()
        plan_email = make_invoice_send_plan(
            fake,
            invoice_id="inv_12345678",
            user_id="usr_12345678",
            action="sms_and_email",
            from_name="Billing Team",
            from_email="billing@example.com",
            live_mode=True,
        )
        payload = plan_email["proposed_request"]["payload"]
        self.assertEqual(payload["userId"], "usr_12345678")
        self.assertEqual(payload["action"], "sms_and_email")
        self.assertTrue(payload["liveMode"])
        self.assertEqual(payload["sentFrom"], {"fromName": "Billing Team", "fromEmail": "billing@example.com"})

        plan_manual = make_invoice_send_plan(
            fake,
            invoice_id="inv_12345678",
            user_id="usr_12345678",
            action="send_manually",
        )
        self.assertNotEqual(plan_email["sha256"], plan_manual["sha256"])

        with self.assertRaises(HighLevelError):
            make_invoice_send_plan(fake, invoice_id="inv_12345678", user_id="usr_12345678", action="carrier_pigeon")

        cli_prev = execute(
            parser().parse_args([
                "invoice-send",
                "--invoice-id",
                "inv_12345678",
                "--user-id",
                "usr_12345678",
                "--action",
                "sms",
                "--from-name",
                "Ops Desk",
                "--from-email",
                "ops@example.com",
            ]),
            client_factory=lambda: fake,
        )
        self.assertEqual(cli_prev["plan"]["proposed_request"]["payload"]["action"], "sms")
        self.assertEqual(cli_prev["plan"]["proposed_request"]["payload"]["userId"], "usr_12345678")
        self.assertEqual(cli_prev["plan"]["proposed_request"]["payload"]["sentFrom"]["fromEmail"], "ops@example.com")

    def test_medium01_delete_readbacks_reject_false_verified_on_429_5xx_403_and_network(self) -> None:
        from legends_gohighlevel.crm import (
            apply_contact_delete_plan,
            apply_object_record_delete_plan,
            apply_opportunity_delete_plan,
            make_contact_delete_plan,
            make_object_record_delete_plan,
            make_opportunity_delete_plan,
        )

        class ErrorReadbackClient:
            def __init__(self, readback_errors: list[HighLevelError]) -> None:
                self.location_id = "loc_12345678"
                self.auth_kind = "pit"
                self.last_rate_limits: dict[str, Any] = {}
                self.readback_errors = list(readback_errors)
                self.get_attempts = 0
                self.deleted = False

            def request(self, method: str, path: str, body=None, query=None, version="2021-07-28"):
                if method == "DELETE":
                    self.deleted = True
                    return {"succeded": True}
                if method == "GET" and not self.deleted:
                    if "/contacts/" in path:
                        return {"contact": {"id": "cnt_12345678", "tags": []}}
                    if "/opportunities/" in path:
                        return {"opportunity": {"id": "opp_12345678", "name": "Deal"}}
                    if "/objects/" in path:
                        return {"record": {"id": "rec_12345678", "properties": {}}}
                self.get_attempts += 1
                err = self.readback_errors[min(self.get_attempts - 1, len(self.readback_errors) - 1)]
                raise err

        # 403 must fail immediately without retries on all 3 delete readbacks
        for label, mk, ap, kw in (
            ("contact", make_contact_delete_plan, apply_contact_delete_plan, {"contact_id": "cnt_12345678"}),
            ("opp", make_opportunity_delete_plan, apply_opportunity_delete_plan, {"opportunity_id": "opp_12345678"}),
            ("obj", make_object_record_delete_plan, apply_object_record_delete_plan, {"object_key": "custom_objects.vehicles", "record_id": "rec_12345678"}),
        ):
            c403 = ErrorReadbackClient([HighLevelError("HighLevel HTTP 403 (missing_scope)", status_code=403, error_kind="missing_scope")])
            plan = mk(c403, **kw)
            with self.assertRaises(HighLevelError):
                ap(c403, plan, confirm_location=c403.location_id, confirm_plan=plan["sha256"], readback_delays=[0, 0])
            self.assertEqual(c403.get_attempts, 1, f"{label} should not retry 403")

            # Persistent 429 / 503 / network error must retry then raise, never claim verified=True
            for err in (
                HighLevelError("HighLevel HTTP 429 (rate_limited)", status_code=429),
                HighLevelError("HighLevel HTTP 503 (service unavailable)", status_code=503),
                HighLevelError("HighLevel connection failed. No automatic retry."),
            ):
                ct = ErrorReadbackClient([err])
                plan_t = mk(ct, **kw)
                with self.assertRaises(HighLevelError):
                    ap(ct, plan_t, confirm_location=ct.location_id, confirm_plan=plan_t["sha256"], readback_delays=[0, 0])
                self.assertEqual(ct.get_attempts, 3, f"{label} should retry transient readback error")

            # Transient 503 followed by 404 proves deletion cleanly
            crec = ErrorReadbackClient([
                HighLevelError("HighLevel HTTP 503", status_code=503),
                HighLevelError("HighLevel HTTP 404", status_code=404),
            ])
            plan_r = mk(crec, **kw)
            applied = ap(crec, plan_r, confirm_location=crec.location_id, confirm_plan=plan_r["sha256"], readback_delays=[0, 0])
            self.assertTrue(applied["verified"])
            self.assertEqual(crec.get_attempts, 2)

        # HTTP 400 on contact/object is accepted only when error_kind != missing_scope; HTTP 400 on opp raises
        c_cnt_400 = ErrorReadbackClient([HighLevelError("HighLevel HTTP 400 (Contact not found)", status_code=400, error_kind="validation_error")])
        p_cnt = make_contact_delete_plan(c_cnt_400, contact_id="cnt_12345678")
        self.assertTrue(apply_contact_delete_plan(c_cnt_400, p_cnt, confirm_location=c_cnt_400.location_id, confirm_plan=p_cnt["sha256"], readback_delays=[0])["verified"])

        c_opp_400 = ErrorReadbackClient([HighLevelError("HighLevel HTTP 400", status_code=400, error_kind="validation_error")])
        p_opp = make_opportunity_delete_plan(c_opp_400, opportunity_id="opp_12345678")
        with self.assertRaises(HighLevelError):
            apply_opportunity_delete_plan(c_opp_400, p_opp, confirm_location=c_opp_400.location_id, confirm_plan=p_opp["sha256"], readback_delays=[0])

    def test_medium02_normalize_custom_fields_dotless_keys_and_explicit_ids(self) -> None:
        from legends_gohighlevel.crm import _normalize_custom_fields

        normalized = _normalize_custom_fields(
            {
                "lead_score": "92",
                "deal-source": "partner",
                "contact.vat_number": "US123",
                "leadscorepriority": "high",
                "cf123456": "short",
                "6578278e879ad2646715ba9c": "oid_val",
                "AbCdEfGh1234567890Xy": "ghl_id_val",
            }
        )
        by_val = {entry["field_value"]: entry for entry in normalized}
        for val, expected_key in (
            ("92", "lead_score"),
            ("partner", "deal-source"),
            ("US123", "contact.vat_number"),
            ("high", "leadscorepriority"),
            ("short", "cf123456"),
        ):
            self.assertIn("key", by_val[val])
            self.assertNotIn("id", by_val[val])
            self.assertEqual(by_val[val]["key"], expected_key)
        self.assertEqual(by_val["oid_val"].get("id"), "6578278e879ad2646715ba9c")
        self.assertEqual(by_val["ghl_id_val"].get("id"), "AbCdEfGh1234567890Xy")

        explicit_list = _normalize_custom_fields([{"id": "custom_explicit_id", "field_value": "keep"}])
        self.assertEqual(explicit_list, [{"id": "custom_explicit_id", "field_value": "keep"}])

    def test_medium03_calendar_slots_timezone_boundaries_and_31_day_cap(self) -> None:
        from datetime import datetime, timedelta, timezone
        import zoneinfo
        from legends_gohighlevel.crm import _to_epoch_ms, list_calendar_free_slots

        # UTC end-of-day includes .999 ms
        utc_start = int(_to_epoch_ms("2026-12-01", end_of_day=False, tz_name="UTC"))
        utc_end = int(_to_epoch_ms("2026-12-01", end_of_day=True, tz_name="UTC"))
        self.assertEqual(utc_end - utc_start, 86400 * 1000 - 1)

        # Wall-clock timezone boundary computation (PST = UTC-8 -> +8h relative to UTC midnight)
        pst_tz = timezone(timedelta(hours=-8))
        with mock.patch("legends_gohighlevel.crm.zoneinfo.ZoneInfo", return_value=pst_tz):
            la_start = int(_to_epoch_ms("2026-12-01", end_of_day=False, tz_name="America/Los_Angeles"))
            la_end = int(_to_epoch_ms("2026-12-01", end_of_day=True, tz_name="America/Los_Angeles"))
            naive_iso = int(_to_epoch_ms("2026-12-01T09:30:00", end_of_day=False, tz_name="America/Los_Angeles"))
        self.assertEqual(la_start - utc_start, 8 * 3600 * 1000)
        self.assertEqual(la_end - utc_end, 8 * 3600 * 1000)
        expected_naive = int((datetime(2026, 12, 1, 17, 30, 0, tzinfo=timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds() * 1000)
        self.assertEqual(naive_iso, expected_naive)

        # Invalid IANA timezone raises when available_timezones() is non-empty, falls back to UTC when empty
        with mock.patch("legends_gohighlevel.crm.zoneinfo.ZoneInfo", side_effect=zoneinfo.ZoneInfoNotFoundError("No tz")):
            with mock.patch("legends_gohighlevel.crm.zoneinfo.available_timezones", return_value={"America/New_York"}):
                with self.assertRaises(HighLevelError) as ctx_tz:
                    _to_epoch_ms("2026-12-01", tz_name="Mars/Olympus_Mons")
                self.assertIn("Invalid IANA timezone", str(ctx_tz.exception))
            with mock.patch("legends_gohighlevel.crm.zoneinfo.available_timezones", return_value=set()):
                fallback_ms = int(_to_epoch_ms("2026-12-01", end_of_day=False, tz_name="America/Los_Angeles"))
                self.assertEqual(fallback_ms, utc_start)

        # Reject ranges exceeding 31 days before making any API call
        fake = V040ZeroFrictionSubaccountTests()._make_v040_client()
        fake.calls.clear()
        with self.assertRaises(HighLevelError) as ctx_cap:
            list_calendar_free_slots(
                fake,
                calendar_id="cal_12345678",
                start_date="2026-12-01",
                end_date="2027-01-05",
                timezone="UTC",
            )
        self.assertIn("31-day", str(ctx_cap.exception))
        self.assertEqual(fake.calls, [])

    def test_medium04_ghl_profile_precedence_incomplete_guard_and_profiles_matrix(self) -> None:
        from legends_gohighlevel.api import load_subaccount_config
        from legends_gohighlevel.crm import inspect_profiles_matrix

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            cfg_file.write_text(
                json.dumps(
                    {
                        "default_profile": "alpha",
                        "location_id": "loc_alpha_1234",
                        "pit": "pit-1234567890abcdef",
                        "profiles": {
                            "alpha": {"name": "Alpha", "location_id": "loc_alpha_1234", "pit": "pit-1234567890abcdef"},
                            "beta": {"name": "Beta", "location_id": "loc_beta_56789", "pit": "pit-abcdef1234567890"},
                            "broken": {"name": "Broken", "location_id": "loc_broken_123"},
                        },
                    }
                ),
                encoding="utf-8",
            )
            env_beta = {
                "GHL_CONFIG_FILE": str(cfg_file),
                "GHL_PROFILE": "beta",
                "GHL_PIT": "pit-valid-token-value-12345",
                "GHL_LOCATION_ID": "loc_env_99999999",
            }
            with mock.patch.dict(os.environ, env_beta, clear=False):
                loaded = load_subaccount_config()
                self.assertEqual(loaded["selected_profile"], "beta")
                self.assertEqual(loaded["location_id"], "loc_beta_56789")
                self.assertEqual(loaded["_resolved_token"], "pit-abcdef1234567890")
                self.assertFalse(loaded["env_override"])

            # Incomplete explicit profile raises instead of cross-wiring with root or env
            env_broken = {**env_beta, "GHL_PROFILE": "broken"}
            with mock.patch.dict(os.environ, env_broken, clear=False):
                with self.assertRaises(HighLevelError) as ctx_broken:
                    load_subaccount_config()
                self.assertIn("incomplete", str(ctx_broken.exception))
                self.assertIn("pit", str(ctx_broken.exception))

            # Stale GHL_PROFILE does not break inspect_profiles_matrix
            env_stale = {**env_beta, "GHL_PROFILE": "deleted-profile"}
            with mock.patch.dict(os.environ, env_stale, clear=False):
                fake = V040ZeroFrictionSubaccountTests()._make_v040_client()
                matrix = inspect_profiles_matrix(
                    profiles=["alpha", "beta"],
                    client_factory=lambda profile=None: fake,
                )
                self.assertTrue(matrix["ok"])
                self.assertEqual(matrix["profile_count"], 2)

    def test_medium05_product_upsert_preserves_existing_type_and_store_flag(self) -> None:
        fake = V040ZeroFrictionSubaccountTests()._make_v040_client()
        orig_request = fake.request

        def custom_request(method: str, path: str, body=None, query=None, version="2021-07-28"):
            if method == "GET" and path == "/products/prod_12345678":
                return {
                    "product": {
                        "_id": "prod_12345678",
                        "name": "Monthly Retainer",
                        "productType": "SERVICE",
                        "availableInStore": False,
                    }
                }
            return orig_request(method, path, body=body, query=query, version=version)

        fake.request = custom_request  # type: ignore[method-assign]

        # Update omitting --product-type and availability flags preserves SERVICE and availableInStore=False
        upd_prev = execute(
            parser().parse_args([
                "product-upsert",
                "--product-id",
                "prod_12345678",
                "--name",
                "Monthly Retainer",
                "--description",
                "Updated terms",
            ]),
            client_factory=lambda: fake,
        )
        upd_payload = upd_prev["plan"]["proposed_request"]["payload"]
        self.assertEqual(upd_payload["productType"], "SERVICE")
        self.assertFalse(upd_payload["availableInStore"])

        # Create omitting flags defaults to DIGITAL and True
        crt_prev = execute(
            parser().parse_args(["product-upsert", "--name", "Starter Pack"]),
            client_factory=lambda: fake,
        )
        crt_payload = crt_prev["plan"]["proposed_request"]["payload"]
        self.assertEqual(crt_payload["productType"], "DIGITAL")
        self.assertTrue(crt_payload["availableInStore"])

        # Passing both --available-in-store and --unavailable-in-store is rejected
        with self.assertRaises(HighLevelError):
            execute(
                parser().parse_args([
                    "product-upsert",
                    "--name",
                    "Conflict Product",
                    "--available-in-store",
                    "--unavailable-in-store",
                ]),
                client_factory=lambda: fake,
            )

    def test_low01_scrub_pii_fast_non_backtracking_and_compact_phone(self) -> None:
        import time
        from legends_gohighlevel.api import scrub_pii

        t0 = time.monotonic()
        _ = scrub_pii("a." * 20000)
        _ = scrub_pii(("a." * 20000) + "@notld")
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 0.5, f"scrub_pii took too long ({elapsed:.3f}s)")

        scrubbed = scrub_pii("Contact (512)555-0199 or test.user@example.com immediately")
        self.assertNotIn("512", scrubbed)
        self.assertNotIn("test.user@example.com", scrubbed)
        self.assertIn("[REDACTED_PHONE]", scrubbed)
        self.assertIn("[REDACTED_EMAIL]", scrubbed)

    def test_low02_partial_scope_403_degradation_audit_matrix_and_rebrand(self) -> None:
        from legends_gohighlevel.crm import (
            inspect_profiles_matrix,
            make_subaccount_rebrand_plan,
            subaccount_audit,
        )

        # subaccount_audit degrades location lane on 403 while probing remaining lanes
        fake = V040ZeroFrictionSubaccountTests()._make_v040_client()
        fake.fail_paths[("GET", f"/locations/{fake.location_id}")] = HighLevelError(
            "HighLevel HTTP 403 (missing_scope)", status_code=403, error_kind="missing_scope"
        )
        audit = subaccount_audit(fake)
        self.assertFalse(audit["ok"])
        self.assertTrue(audit["degraded"])
        self.assertIn("locations.readonly", audit["missing_scopes"])
        self.assertFalse(audit["lanes_status"]["location"]["ok"])
        self.assertTrue(audit["lanes_status"]["pipelines"]["ok"])
        self.assertEqual(audit["summary"]["pipelines"], 1)

        # inspect_profiles_matrix degrades location lane on 403 while probing remaining lanes
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            cfg_file.write_text(
                json.dumps({"profiles": {"p1": {"location_id": fake.location_id, "pit": "pit-1234567890abcdef"}}}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"GHL_CONFIG_FILE": str(cfg_file)}, clear=False):
                mat = inspect_profiles_matrix(profiles=["p1"], client_factory=lambda profile=None: fake)
                self.assertFalse(mat["ok"])
                row = mat["profiles"][0]
                self.assertFalse(row["ok"])
                self.assertTrue(row["degraded"])
                self.assertIn("locations.readonly", row["missing_scopes"])
                self.assertEqual(row["pipelines"], 1)

        # make_subaccount_rebrand_plan skips 403 on trigger links & calendars with warnings, propagates 503
        fake_rb = V040ZeroFrictionSubaccountTests()._make_v040_client()
        fake_rb.fail_paths[("GET", "/links/")] = HighLevelError("HighLevel HTTP 403", status_code=403)
        fake_rb.fail_paths[("GET", "/calendars/")] = HighLevelError("HighLevel HTTP 403", status_code=403)
        rb_plan = make_subaccount_rebrand_plan(fake_rb, replace_pairs=[("OldBrand", "NewBrand")])
        self.assertTrue(any("trigger link" in w.lower() for w in rb_plan.get("warnings", [])))
        self.assertTrue(any("calendar" in w.lower() for w in rb_plan.get("warnings", [])))

        fake_rb.fail_paths[("GET", "/calendars/")] = HighLevelError("HighLevel HTTP 503", status_code=503)
        with self.assertRaises(HighLevelError):
            make_subaccount_rebrand_plan(fake_rb, replace_pairs=[("OldBrand", "NewBrand")])

    def test_low03_social_post_media_mime_from_parsed_path_suffix(self) -> None:
        from legends_gohighlevel.social import make_social_post_create_plan

        fake = V040ZeroFrictionSubaccountTests()._make_v040_client()
        plan = make_social_post_create_plan(
            fake,
            account_ids=["acct_12345678"],
            user_id="usr_12345678",
            summary="Signed media test",
            media_urls=[
                "https://storage.googleapis.com/bucket/video.mp4?token=abc123",
                "https://storage.googleapis.com/bucket/clip.MOV?sig=xyz",
                "https://storage.googleapis.com/bucket/pic.png?v=2",
                "https://storage.googleapis.com/bucket/anim.gif",
                "https://storage.googleapis.com/bucket/hero.webp?w=800",
                "https://storage.googleapis.com/bucket/photo.jpg?q=90",
            ],
        )
        types = [item["type"] for item in plan["proposed_request"]["payload"]["media"]]
        self.assertEqual(
            types,
            ["video/mp4", "video/mp4", "image/png", "image/gif", "image/webp", "image/jpeg"],
        )

    def test_low04_subaccount_config_atomic_safe_write_and_cfa_guard(self) -> None:
        from legends_gohighlevel.api import save_subaccount_profile

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            with mock.patch.dict(os.environ, {"GHL_CONFIG_FILE": str(cfg_file)}, clear=False):
                save_subaccount_profile(
                    profile="atomic-prof",
                    location_id="loc_atomic_1234",
                    pit="pit-1234567890abcdef",
                    set_default=True,
                )
            self.assertTrue(cfg_file.is_file())
            leftover_tmps = [p for p in Path(tmp).iterdir() if ".tmp." in p.name]
            self.assertEqual(leftover_tmps, [])

            # Protected folder (Desktop) rejected by _safe_write_text CFA guard
            desktop_cfg = Path.home() / "Desktop" / "ghl_forbidden_test_config.json"
            with mock.patch.dict(os.environ, {"GHL_CONFIG_FILE": str(desktop_cfg)}, clear=False):
                with self.assertRaises(HighLevelError) as ctx_cfa:
                    save_subaccount_profile(
                        profile="cfa-prof",
                        location_id="loc_atomic_1234",
                        pit="pit-1234567890abcdef",
                    )
                self.assertIn("Controlled Folder Access", str(ctx_cfa.exception))

    def test_low05_search_contacts_rejects_mixed_pagination_and_partial_cursors(self) -> None:
        from legends_gohighlevel.crm import search_contacts

        fake = V040ZeroFrictionSubaccountTests()._make_v040_client()
        with self.assertRaises(HighLevelError):
            search_contacts(fake, page=2, start_after_id="cnt_12345678")
        with self.assertRaises(HighLevelError):
            search_contacts(fake, filters=[{"field": "tags", "operator": "contains", "value": "vip"}], start_after="1700000000000")
        with self.assertRaises(HighLevelError):
            search_contacts(fake, start_after_id="cnt_12345678")
        with self.assertRaises(HighLevelError):
            search_contacts(fake, start_after="1700000000000")

        # Complete dual cursor succeeds
        res = search_contacts(fake, start_after="1700000000000", start_after_id="cnt_12345678")
        self.assertIn("contacts", res)

    def test_nit03_apply_url_replacements_lowercases_schemeless_host_with_path(self) -> None:
        from legends_gohighlevel.crm import _apply_url_replacements

        self.assertEqual(
            _apply_url_replacements("Rankenstein.pro/BookNow", [("Rankenstein", "CanaryBrand")]),
            "canarybrand.pro/BookNow",
        )
        self.assertEqual(
            _apply_url_replacements("Rankenstein.pro", [("Rankenstein", "CanaryBrand")]),
            "canarybrand.pro",
        )
        self.assertEqual(
            _apply_url_replacements("Hello Rankenstein. Great team", [("Rankenstein", "CanaryBrand")]),
            "Hello CanaryBrand. Great team",
        )


if __name__ == "__main__":
    unittest.main()
