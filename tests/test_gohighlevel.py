"""Offline unit test suite for legends-gohighlevel."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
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
        self.assertFalse(client._allowed_write_path("/products/"))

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


if __name__ == "__main__":
    unittest.main()
