"""JSON CLI with offline doctor, sub-account CRM operations, live agency backend control, preview-first mutations, and governance audits."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from . import __version__
from .agency import (
    apply_a2p_trust_center_stage_plan,
    apply_location_batch_clone_plan,
    apply_location_create_plan,
    apply_location_full_unnerf_plan,
    apply_location_provision_plan,
    apply_location_rebrand_plan,
    apply_location_rename_plan,
    apply_location_unnerf_plan,
    apply_pit_create_plan,
    apply_pit_delete_plan,
    apply_rebilling_sync_plan,
    apply_saas_hold_release_plan,
    apply_smtp_unlock_plan,
    apply_snapshot_create_plan,
    apply_snapshot_push_plan,
    apply_snapshot_refresh_plan,
    apply_snapshot_share_link_plan,
    apply_unlock_dashboards_plan,
    apply_user_create_plan,
    apply_user_sync_locations_plan,
    apply_user_unnerf_plan,
    apply_workflow_bulk_status_plan,
    apply_workflow_steps_rebrand_plan,
    inspect_a2p_trust_center_status,
    inspect_agency_snapshot,
    inspect_agency_workflows_xray,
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
    make_a2p_trust_center_stage_plan,
    make_location_batch_clone_plan,
    make_location_create_plan,
    make_location_full_unnerf_plan,
    make_location_provision_plan,
    make_location_rebrand_plan,
    make_location_rename_plan,
    make_location_unnerf_plan,
    make_pit_create_plan,
    make_pit_delete_plan,
    make_rebilling_sync_plan,
    make_saas_hold_release_plan,
    make_smtp_unlock_plan,
    make_snapshot_create_plan,
    make_snapshot_push_plan,
    make_snapshot_refresh_plan,
    make_snapshot_share_link_plan,
    make_unlock_dashboards_plan,
    make_user_create_plan,
    make_user_sync_locations_plan,
    make_user_unnerf_plan,
    make_workflow_bulk_status_plan,
    make_workflow_steps_rebrand_plan,
)
from .api import (
    BackendClient,
    Client,
    HighLevelError,
    MAX_CONFIG_BYTES,
    _reject_symlink_chain,
    _safe_write_text,
    delete_subaccount_profile,
    load_agency_config,
    load_subaccount_config,
    record_subaccount_profile_verification,
    save_subaccount_profile,
    set_default_subaccount_profile,
    valid_id,
)
from .crm import (
    apply_appointment_create_plan,
    apply_appointment_delete_plan,
    apply_appointment_update_plan,
    apply_calendar_update_plan,
    apply_contact_delete_plan,
    apply_contact_note_delete_plan,
    apply_contact_note_plan,
    apply_contact_tag_plan,
    apply_contact_task_delete_plan,
    apply_contact_task_plan,
    apply_contact_upsert_plan,
    apply_contact_workflow_plan,
    apply_conversation_send_plan,
    apply_conversation_update_plan,
    apply_custom_field_plan,
    apply_custom_value_plan,
    apply_invoice_create_plan,
    apply_invoice_send_plan,
    apply_invoice_void_plan,
    apply_object_record_delete_plan,
    apply_object_record_upsert_plan,
    apply_object_relation_create_plan,
    apply_object_relation_delete_plan,
    apply_opportunity_create_plan,
    apply_opportunity_delete_plan,
    apply_opportunity_update_plan,
    apply_opportunity_upsert_plan,
    apply_product_delete_plan,
    apply_product_upsert_plan,
    apply_subaccount_rebrand_plan,
    apply_subaccount_update_plan,
    apply_tag_plan,
    apply_trigger_link_plan,
    apply_workflow_status_plan,
    get_appointment,
    get_contact,
    get_conversation_email,
    get_conversation_message,
    get_object_record,
    get_opportunity,
    inspect_profiles_matrix,
    inspect_workflow_definition,
    list_associations,
    list_blogs,
    list_calendar_events,
    list_calendar_free_slots,
    list_calendars,
    list_contact_notes,
    list_contact_tasks,
    list_conversation_ai_agents,
    list_conversation_messages,
    list_custom_fields,
    list_custom_values,
    list_email_templates,
    list_form_submissions,
    list_forms,
    list_funnels,
    list_invoices,
    list_media_files,
    list_object_relations,
    list_objects,
    list_pipelines,
    list_products,
    list_subaccount_users,
    list_survey_submissions,
    list_surveys,
    list_tags,
    list_transactions,
    list_trigger_links,
    list_voice_ai_agents,
    list_voice_ai_calls,
    list_workflow_logs,
    list_workflow_step_types,
    list_workflows,
    location_snapshot,
    make_appointment_create_plan,
    make_appointment_delete_plan,
    make_appointment_update_plan,
    make_calendar_update_plan,
    make_contact_delete_plan,
    make_contact_note_delete_plan,
    make_contact_note_plan,
    make_contact_tag_plan,
    make_contact_task_delete_plan,
    make_contact_task_plan,
    make_contact_upsert_plan,
    make_contact_workflow_plan,
    make_conversation_send_plan,
    make_conversation_update_plan,
    make_custom_field_plan,
    make_custom_value_plan,
    make_invoice_create_plan,
    make_invoice_send_plan,
    make_invoice_void_plan,
    make_object_record_delete_plan,
    make_object_record_upsert_plan,
    make_object_relation_create_plan,
    make_object_relation_delete_plan,
    make_opportunity_create_plan,
    make_opportunity_delete_plan,
    make_opportunity_update_plan,
    make_opportunity_upsert_plan,
    make_product_delete_plan,
    make_product_upsert_plan,
    make_subaccount_rebrand_plan,
    make_subaccount_update_plan,
    make_tag_plan,
    make_trigger_link_plan,
    make_workflow_status_plan,
    probe_live_lanes,
    search_contacts,
    search_object_records,
    search_opportunities,
    subaccount_audit,
    subaccount_rebrand_audit,
    triage_conversations,
    validate_workflow_definition,
)
from .governance import (
    a2p_campaign_pack,
    a2p_preflight,
    dashboard_permission_audit,
    rebilling_audit,
    scope_audit,
    smtp_audit,
)
from .social import (
    DEFAULT_CUTOFF_ISO,
    GhlXBridge,
    XOfficialClient,
    apply_social_post_create_plan,
    apply_social_post_delete_plan,
    list_social_accounts,
    list_social_posts,
    make_social_post_create_plan,
    make_social_post_delete_plan,
)


def _repo_root(anchor: Path | None = None) -> Path:
    here = (anchor or Path(__file__)).resolve().parent
    data_dir = here / "_data"
    if (data_dir / "docs" / "AGENT-RECIPE.md").is_file() and (data_dir / "knowledge" / "gohighlevel" / "pack.json").is_file():
        return data_dir
    return here.parent


def resolve_resources(anchor: Path | None = None) -> dict:
    here = (anchor or Path(__file__)).resolve().parent
    root = _repo_root(anchor=anchor)
    source = "package_data" if root == (here / "_data").resolve() else "checkout"
    candidates = {
        "agent_recipe": root / "docs" / "AGENT-RECIPE.md",
        "wiki_index": root / "wiki" / "index.md",
        "knowledge_pack": root / "knowledge" / "gohighlevel" / "pack.json",
        "sources": root / "references" / "sources.md",
        "routes": root / "routes.json",
    }
    complete = all(v.is_file() for v in candidates.values())
    return {
        "ok": complete,
        "module": "legends-gohighlevel",
        "version": __version__,
        "source": source,
        "root": str(root),
        "recipe": str(candidates["agent_recipe"]),
        "pack_manifest": str(candidates["knowledge_pack"]),
        "routes": str(candidates["routes"]),
        "complete": complete,
        "paths": {k: str(v) for k, v in candidates.items() if v.exists()},
    }


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--profile", help="Named sub-account profile from ~/.config/legends-gohighlevel/config.json.")
    sub = p.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="Offline runtime check; --live probes sub-account API v2 lanes.")
    doctor.add_argument("--live", action="store_true")
    doctor.add_argument("--all-lanes", action="store_true", help="Probe extended read lanes and report missing PIT scopes.")

    sub.add_parser("resources", help="Show local recipe, wiki, and knowledge-pack paths.")
    sub.add_parser("subaccount-config", help="Show resolved sub-account credentials (masked) and named profiles.")
    sub.add_parser("subaccount-audit", help="Run a comprehensive sub-account health, profile, workflow, and custom-value audit.")
    sub.add_parser("agency-config", help="Show resolved agency configuration and worker SSH settings.")
    sub.add_parser("location", help="Get sub-account metadata for GHL_LOCATION_ID.")
    sub.add_parser("custom-values", help="List sub-account custom values.")

    cf_list = sub.add_parser("custom-fields", help="List sub-account custom fields.")
    cf_list.add_argument("--model", choices=["contact", "opportunity", "all"], help="Optional custom-field model filter.")

    sub.add_parser("pipelines", help="List sub-account pipelines and stages.")
    sub.add_parser("calendars", help="List sub-account calendars.")

    cal_slots = sub.add_parser("calendar-slots", help="Query available appointment slots on a sub-account calendar.")
    cal_slots.add_argument("--calendar-id", required=True)
    cal_slots.add_argument("--start-date", required=True, help="Start epoch ms or YYYY-MM-DD.")
    cal_slots.add_argument("--end-date", required=True, help="End epoch ms or YYYY-MM-DD.")
    cal_slots.add_argument("--timezone", help="Optional IANA timezone (e.g. America/New_York).")

    sub.add_parser("workflows", help="List sub-account workflows.")

    forms = sub.add_parser("forms", help="List sub-account forms.")
    forms.add_argument("--limit", type=int, default=50)

    surveys = sub.add_parser("surveys", help="List sub-account surveys.")
    surveys.add_argument("--limit", type=int, default=50)

    sub.add_parser("tags", help="List sub-account tags.")

    funnels = sub.add_parser("funnels", help="List sub-account funnels and optional URL redirects.")
    funnels.add_argument("--limit", type=int, default=50)
    funnels.add_argument("--include-redirects", action="store_true")

    sub.add_parser("objects", help="List standard and custom CRM object schemas.")

    obj_rec = sub.add_parser("object-records", help="Search records for a custom or standard object schema.")
    obj_rec.add_argument("--object-key", required=True, help="Object key (e.g. business or custom_objects.vehicles).")
    obj_rec.add_argument("--query", default="")
    obj_rec.add_argument("--page", type=int, default=1)
    obj_rec.add_argument("--limit", type=int, default=20)

    sub.add_parser("associations", help="List CRM object associations.")
    sub.add_parser("voice-ai-agents", help="List Voice AI agents for GHL_LOCATION_ID.")

    voice_calls = sub.add_parser("voice-ai-calls", help="List Voice AI call logs (PII-lean metadata).")
    voice_calls.add_argument("--page", type=int, default=1)
    voice_calls.add_argument("--limit", type=int, default=20)

    sub.add_parser("conversation-ai-agents", help="List Conversation AI agents for GHL_LOCATION_ID.")
    sub.add_parser("workflow-step-types", help="List Workflows API v3 step types (requires v3 beta on location).")

    wf_insp = sub.add_parser("workflow-inspect", help="Inspect a workflow definition via Workflows API v3.")
    wf_insp.add_argument("--workflow-id", required=True)

    wf_logs = sub.add_parser("workflow-logs", help="List workflow execution logs via Workflows API v3.")
    wf_logs.add_argument("--workflow-id", required=True)
    wf_logs.add_argument("--limit", type=int, default=25)

    wf_val = sub.add_parser("workflow-validate", help="Validate a workflow definition JSON payload via Workflows API v3.")
    wf_val.add_argument("--definition-json", required=True)

    wf_stat = sub.add_parser("workflow-status", help="Preview or apply a workflow status change (published/draft) via Workflows API v3.")
    wf_stat.add_argument("--workflow-id", required=True)
    wf_stat.add_argument("--status", choices=["published", "draft"], required=True)
    wf_stat.add_argument("--apply", action="store_true")
    wf_stat.add_argument("--confirm-location")
    wf_stat.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    contacts = sub.add_parser("contacts", help="List or search contacts (PII-lean by default; --full includes contact fields).")
    contacts.add_argument("--query")
    contacts.add_argument("--limit", type=int, default=20)
    contacts.add_argument("--start-after", help="Legacy cursor epoch ms for GET /contacts/.")
    contacts.add_argument("--start-after-id", help="Legacy cursor ID for GET /contacts/.")
    contacts.add_argument("--page", type=int, help="1-based page number (routes to POST /contacts/search).")
    contacts.add_argument("--filters-json", help="JSON array (or file path) of search filters for POST /contacts/search.")
    contacts.add_argument("--full", action="store_true")

    c_get = sub.add_parser("contact-get", help="Get a single contact by ID (PII-lean by default; --full reveals customer details).")
    c_get.add_argument("--contact-id", required=True)
    c_get.add_argument("--full", action="store_true")

    c_del = sub.add_parser("contact-delete", help="Preview or apply deleting a sub-account contact with readback verification.")
    c_del.add_argument("--contact-id", required=True)
    c_del.add_argument("--apply", action="store_true")
    c_del.add_argument("--confirm-location")
    c_del.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    c_wf_add = sub.add_parser("contact-workflow-add", help="Preview or apply enrolling a contact in a workflow (works on all sub-accounts).")
    c_wf_add.add_argument("--contact-id", required=True)
    c_wf_add.add_argument("--workflow-id", required=True)
    c_wf_add.add_argument("--event-start-time", help="Optional ISO-8601 event start time.")
    c_wf_add.add_argument("--apply", action="store_true")
    c_wf_add.add_argument("--confirm-location")
    c_wf_add.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    c_wf_rem = sub.add_parser("contact-workflow-remove", help="Preview or apply removing a contact from a workflow.")
    c_wf_rem.add_argument("--contact-id", required=True)
    c_wf_rem.add_argument("--workflow-id", required=True)
    c_wf_rem.add_argument("--apply", action="store_true")
    c_wf_rem.add_argument("--confirm-location")
    c_wf_rem.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    c_ndel = sub.add_parser("contact-note-delete", help="Preview or apply deleting a note on a contact.")
    c_ndel.add_argument("--contact-id", required=True)
    c_ndel.add_argument("--note-id", required=True)
    c_ndel.add_argument("--apply", action="store_true")
    c_ndel.add_argument("--confirm-location")
    c_ndel.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    c_tdel = sub.add_parser("contact-task-delete", help="Preview or apply deleting a task on a contact.")
    c_tdel.add_argument("--contact-id", required=True)
    c_tdel.add_argument("--task-id", required=True)
    c_tdel.add_argument("--apply", action="store_true")
    c_tdel.add_argument("--confirm-location")
    c_tdel.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    opps = sub.add_parser("opportunities", help="Search sub-account opportunities.")
    opps.add_argument("--pipeline-id")
    opps.add_argument("--stage-id")
    opps.add_argument("--status", choices=["open", "won", "lost", "abandoned", "all"])
    opps.add_argument("--contact-id")
    opps.add_argument("--assigned-to")
    opps.add_argument("--query")
    opps.add_argument("--page", type=int)
    opps.add_argument("--start-after")
    opps.add_argument("--start-after-id")
    opps.add_argument("--limit", type=int, default=20)

    opp_get = sub.add_parser("opportunity-get", help="Get a single opportunity by ID.")
    opp_get.add_argument("--opportunity-id", required=True)

    opp_cr = sub.add_parser("opportunity-create", help="Preview or apply creating a new pipeline opportunity with readback.")
    opp_cr.add_argument("--pipeline-id", required=True)
    opp_cr.add_argument("--contact-id", required=True)
    opp_cr.add_argument("--title", required=True)
    opp_cr.add_argument("--stage-id")
    opp_cr.add_argument("--status", default="open", choices=["open", "won", "lost", "abandoned"])
    opp_cr.add_argument("--monetary-value", type=float)
    opp_cr.add_argument("--assigned-to")
    opp_cr.add_argument("--custom-fields-json", help="JSON object or array of customFields.")
    opp_cr.add_argument("--apply", action="store_true")
    opp_cr.add_argument("--confirm-location")
    opp_cr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    opp_ups = sub.add_parser("opportunity-upsert", help="Preview or apply upserting a pipeline opportunity via POST /opportunities/upsert.")
    opp_ups.add_argument("--pipeline-id", required=True)
    opp_ups.add_argument("--contact-id", required=True)
    opp_ups.add_argument("--title", required=True)
    opp_ups.add_argument("--stage-id")
    opp_ups.add_argument("--status", default="open", choices=["open", "won", "lost", "abandoned"])
    opp_ups.add_argument("--monetary-value", type=float)
    opp_ups.add_argument("--assigned-to")
    opp_ups.add_argument("--apply", action="store_true")
    opp_ups.add_argument("--confirm-location")
    opp_ups.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    opp_del = sub.add_parser("opportunity-delete", help="Preview or apply deleting an opportunity with readback verification.")
    opp_del.add_argument("--opportunity-id", required=True)
    opp_del.add_argument("--apply", action="store_true")
    opp_del.add_argument("--confirm-location")
    opp_del.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    convs = sub.add_parser("conversations", help="Triage recent conversations (PII-lean metadata).")
    convs.add_argument("--limit", type=int, default=20)
    convs.add_argument("--start-after-date", help="Cursor timestamp (epoch ms, YYYY-MM-DD, or ISO-8601).")
    convs.add_argument("--status", choices=["all", "read", "unread", "starred", "recents"])
    convs.add_argument("--query")

    for cmd in ("custom-value-upsert", "custom-value-delete"):
        op = sub.add_parser(cmd, help="Preview a custom-value change; explicit confirmation required to apply.")
        op.add_argument("--name", required=True)
        if cmd == "custom-value-upsert":
            op.add_argument("--value", required=True)
            op.add_argument("--custom-value-id")
        else:
            op.add_argument("--custom-value-id", required=True)
        op.add_argument("--apply", action="store_true")
        op.add_argument("--confirm-location")
        op.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    for tcmd in ("tag-upsert", "tag-delete"):
        tp = sub.add_parser(tcmd, help="Preview or apply a sub-account tag creation or deletion.")
        tp.add_argument("--name", required=True)
        if tcmd == "tag-delete":
            tp.add_argument("--tag-id", required=True)
        tp.add_argument("--apply", action="store_true")
        tp.add_argument("--confirm-location")
        tp.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    c_up = sub.add_parser("contact-upsert", help="Preview or apply a sub-account contact upsert or direct ID update with API readback.")
    c_up.add_argument("--contact-id", help="Optional existing contact ID (routes to PUT /contacts/{id}).")
    c_up.add_argument("--email")
    c_up.add_argument("--phone")
    c_up.add_argument("--first-name")
    c_up.add_argument("--last-name")
    c_up.add_argument("--name")
    c_up.add_argument("--company-name")
    c_up.add_argument("--address1")
    c_up.add_argument("--city")
    c_up.add_argument("--state")
    c_up.add_argument("--postal-code")
    c_up.add_argument("--country")
    c_up.add_argument("--website")
    c_up.add_argument("--timezone")
    c_up.add_argument("--source")
    c_up.add_argument("--dnd", action="store_true", help="Enable DND on the contact.")
    c_up.add_argument("--no-dnd", action="store_true", help="Disable DND on the contact.")
    c_up.add_argument("--assigned-to")
    c_up.add_argument("--custom-fields-json", help="JSON object or array of customFields.")
    c_up.add_argument("--tags", help="Comma-separated list of tags (replaces existing tags on upsert; use contact-tag to merge).")
    c_up.add_argument("--apply", action="store_true")
    c_up.add_argument("--confirm-location")
    c_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    c_tag = sub.add_parser("contact-tag", help="Preview or apply adding or removing tags on a contact.")
    c_tag.add_argument("--contact-id", required=True)
    c_tag.add_argument("--tags", required=True, help="Comma-separated list of tags.")
    c_tag.add_argument("--remove", action="store_true", help="Remove the specified tags instead of adding them.")
    c_tag.add_argument("--apply", action="store_true")
    c_tag.add_argument("--confirm-location")
    c_tag.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    c_note = sub.add_parser("contact-note", help="Preview or apply adding a note on a contact.")
    c_note.add_argument("--contact-id", required=True)
    c_note.add_argument("--body", required=True)
    c_note.add_argument("--apply", action="store_true")
    c_note.add_argument("--confirm-location")
    c_note.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    o_up = sub.add_parser("opportunity-update", help="Preview or apply updating an opportunity stage, status, lost reason, value, assignee, custom fields, or title.")
    o_up.add_argument("--opportunity-id", required=True)
    o_up.add_argument("--stage-id")
    o_up.add_argument("--status", choices=["open", "won", "lost", "abandoned"])
    o_up.add_argument("--lost-reason-id")
    o_up.add_argument("--monetary-value", type=float)
    o_up.add_argument("--assigned-to")
    o_up.add_argument("--custom-fields-json", help="JSON object or array of customFields.")
    o_up.add_argument("--title")
    o_up.add_argument("--apply", action="store_true")
    o_up.add_argument("--confirm-location")
    o_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    rebill = sub.add_parser("rebilling-audit", help="Calculate HighLevel rebilling multiplier, Stripe fee shield, and 4-store sync payloads.")
    rebill.add_argument("--wallet-topup", type=float, default=10.0)
    rebill.add_argument("--markup", type=int, default=5)
    rebill.add_argument("--location-id")

    scopes = sub.add_parser("scope-audit", help="Audit HighLevel V1 permissions, V2 scopes, mutual exclusions, and worker inheritance.")
    scopes.add_argument("--role", choices=["admin", "user"], default="admin")
    scopes.add_argument("--account-type", choices=["account", "agency"], default="account")
    scopes.add_argument("--current-scopes-json", help="JSON array of current V2 scopes on the user.")
    scopes.add_argument("--creator-scopes-json", help="JSON array of V2 scopes held by the Agency Admin creator.")

    smtp = sub.add_parser("smtp-audit", help="Generate two-level Custom SMTP (Add Service) unlock and verification payloads.")
    smtp.add_argument("--company-id")
    smtp.add_argument("--location-id")

    dash_audit = sub.add_parser("dashboard-audit", help="Generate Default Dashboard per-role RBAC unlock and verification payloads.")
    dash_audit.add_argument("--location-id")
    dash_audit.add_argument("--dashboard-id")
    dash_audit.add_argument("--current-permissions-json", help="JSON array of current {role, permission} objects.")

    ag_locs = sub.add_parser("agency-locations", help="List all sub-accounts in the agency or inspect one location via backend.leadconnectorhq.com.")
    ag_locs.add_argument("--company-id")
    ag_locs.add_argument("--location-id")

    loc_ren = sub.add_parser("location-rename", help="Preview or apply a sub-account name update via PUT /locations/:id.")
    loc_ren.add_argument("--location-id", required=True)
    loc_ren.add_argument("--name", required=True)
    loc_ren.add_argument("--company-id")
    loc_ren.add_argument("--apply", action="store_true")
    loc_ren.add_argument("--confirm-location")
    loc_ren.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    loc_un = sub.add_parser("location-unnerf", help="Preview or apply all 40 location feature flags across one or all locations.")
    loc_un.add_argument("--location-id")
    loc_un.add_argument("--all-locations", action="store_true")
    loc_un.add_argument("--company-id")
    loc_un.add_argument("--apply", action="store_true")
    loc_un.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    ag_users = sub.add_parser("agency-users", help="List all agency and sub-account users and check plus-alias location sync.")
    ag_users.add_argument("--company-id")

    u_inspect = sub.add_parser("user-inspect", help="Deep-inspect a user's V1 permissions, V2 scopes, catalog items, and Only Assigned Data flags.")
    u_inspect.add_argument("--user-id")
    u_inspect.add_argument("--email")
    u_inspect.add_argument("--company-id")

    u_sync = sub.add_parser("user-sync-locations", help="Preview or apply locationIds synchronization for a user via PUT /users/:id.")
    u_sync.add_argument("--user-id", required=True)
    u_sync.add_argument("--location-ids", help="Comma-separated list of locationIds to assign.")
    u_sync.add_argument("--from-user-id", help="Copy locationIds from another user record (e.g. a +ghl plus-alias).")
    u_sync.add_argument("--company-id")
    u_sync.add_argument("--apply", action="store_true")
    u_sync.add_argument("--confirm-user")
    u_sync.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    u_unnerf = sub.add_parser("user-unnerf", help="Preview or apply full V1 permissions and V2 scopes on a user via PUT /users/:id.")
    u_unnerf.add_argument("--user-id")
    u_unnerf.add_argument("--email")
    u_unnerf.add_argument("--company-id")
    u_unnerf.add_argument("--apply", action="store_true")
    u_unnerf.add_argument("--confirm-user")
    u_unnerf.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    u_create = sub.add_parser("user-create", help="Preview or apply creating an un-nerfed Account/Admin user via POST /users/ on backend.leadconnectorhq.com.")
    u_create.add_argument("--email", required=True)
    u_create.add_argument("--first-name")
    u_create.add_argument("--last-name")
    u_create.add_argument("--name")
    u_create.add_argument("--location-id", help="Single locationId to assign (merged with --location-ids).")
    u_create.add_argument("--location-ids", help="Comma-separated list of locationIds to assign.")
    u_create.add_argument(
        "--type",
        dest="user_type",
        choices=["account"],
        default="account",
        help="User type (restricted to 'account' for un-nerfed Account/Admin provisioning).",
    )
    u_create.add_argument(
        "--role",
        choices=["admin"],
        default="admin",
        help="User role (restricted to 'admin' for un-nerfed Account/Admin provisioning).",
    )
    u_create.add_argument("--allow-alias-fallback", action="store_true", help="Retry with local+<alias-tag>@domain if primary email hits cross-agency uniqueness conflict.")
    u_create.add_argument("--alias-tag", default="ghl", help="Configurable plus-alias tag used with --allow-alias-fallback (default: ghl).")
    u_create.add_argument("--attach-if-exists", action="store_true", help="Attach locationIds and un-nerf if an Account/Admin user with this email already exists.")
    u_create.add_argument("--company-id")
    u_create.add_argument("--apply", action="store_true")
    u_create.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    smtp_stat = sub.add_parser("smtp-status", help="Inspect live Custom SMTP (Add Service / blockAddSmtp) status on one or all locations.")
    smtp_stat.add_argument("--location-id")
    smtp_stat.add_argument("--all-locations", action="store_true")
    smtp_stat.add_argument("--company-id")

    smtp_unl = sub.add_parser("smtp-unlock", help="Preview or apply two-level Custom SMTP (Add Service) unlocking across one or all locations.")
    smtp_unl.add_argument("--location-id")
    smtp_unl.add_argument("--all-locations", action="store_true")
    smtp_unl.add_argument("--company-id")
    smtp_unl.add_argument("--apply", action="store_true")
    smtp_unl.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    dash_perms = sub.add_parser("dashboard-permissions", help="Inspect per-role RBAC across all dashboards on one location or all agency locations.")
    dash_perms.add_argument("--location-id")
    dash_perms.add_argument("--all-locations", action="store_true")
    dash_perms.add_argument("--company-id")

    unlock_dash = sub.add_parser("unlock-dashboards", help="Preview or apply full dashboard RBAC (account_admin: full, account_user: full) on all dashboards in one or all locations.")
    unlock_dash.add_argument("--location-id")
    unlock_dash.add_argument("--all-locations", action="store_true")
    unlock_dash.add_argument("--company-id")
    unlock_dash.add_argument("--apply", action="store_true")
    unlock_dash.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    reb_stat = sub.add_parser("rebilling-status", help="Inspect live 4-store rebilling and 14-product SaaS Billing v2 config across one or all locations.")
    reb_stat.add_argument("--location-id")
    reb_stat.add_argument("--all-locations", action="store_true")
    reb_stat.add_argument("--company-id")
    reb_stat.add_argument("--markup", type=int, default=5)
    reb_stat.add_argument("--exclude-location-ids", help="Comma-separated location IDs to flag as excluded from rebilling holds (merged with agency.json excluded_rebilling_location_ids).")

    reb_sync = sub.add_parser("rebilling-sync", help="Preview or apply live 4-store rebilling synchronization across one or all locations.")
    reb_sync.add_argument("--location-id")
    reb_sync.add_argument("--all-locations", action="store_true")
    reb_sync.add_argument("--company-id")
    reb_sync.add_argument("--markup", type=int, default=5)
    reb_sync.add_argument("--no-hold", action="store_true", help="Sync markups without enabling Stripe SaaS rebilling holds on not_activated locations.")
    reb_sync.add_argument("--enable-hold", action="store_true", help="Explicitly enable Stripe SaaS rebilling holds on non-excluded not_activated locations (required when --all-locations is used).")
    reb_sync.add_argument("--exclude-location-ids", help="Comma-separated location IDs excluded from rebilling sync and Stripe SaaS holds (merged with agency.json excluded_rebilling_location_ids).")
    reb_sync.add_argument("--apply", action="store_true")
    reb_sync.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    saas_rel = sub.add_parser("saas-hold-release", help="Preview or apply releasing a pending Stripe SaaS rebilling hold (setup_pending -> not_activated, paymentPendingReason: null) with readback verification.")
    saas_rel.add_argument("--location-id")
    saas_rel.add_argument("--location-ids", help="Comma-separated list of locationIds.")
    saas_rel.add_argument("--company-id")
    saas_rel.add_argument("--apply", action="store_true")
    saas_rel.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    pit_ls = sub.add_parser("pit-list", help="List Private Integration Tokens configured on a sub-account via backend.leadconnectorhq.com.")
    pit_ls.add_argument("--location-id", required=True)

    em_dom = sub.add_parser("email-domains", help="Inspect dedicated sending domains, Mailgun bucket, and LC Email status for a sub-account.")
    em_dom.add_argument("--location-id", required=True)
    em_dom.add_argument("--company-id")

    live_aud = sub.add_parser("live-audit", help="Run a comprehensive live 5-layer location permission, user scope/alias, dashboard RBAC, Custom SMTP, and rebilling audit across the agency.")
    live_aud.add_argument("--company-id")
    live_aud.add_argument("--markup", type=int, default=5)

    ag_wfs = sub.add_parser("agency-workflows", help="List workflows on any sub-account via backend.leadconnectorhq.com with published/draft counts and CAPI/webhook risk flags.")
    ag_wfs.add_argument("--location-id", required=True)
    ag_wfs.add_argument("--company-id")

    wf_bulk = sub.add_parser("workflow-bulk-status", help="Preview or apply bulk workflow status changes (draft/published) via PUT /workflow/:locationId/change-status.")
    wf_bulk.add_argument("--location-id")
    wf_bulk.add_argument("--location-ids", help="Comma-separated list of locationIds.")
    wf_bulk.add_argument("--workflow-ids", help="Comma-separated list of workflowIds (omit to target all workflows in the location).")
    wf_bulk.add_argument("--status", choices=["draft", "published"], required=True)
    wf_bulk.add_argument("--all", action="store_true", help="Include workflows already in the target status.")
    wf_bulk.add_argument("--company-id")
    wf_bulk.add_argument("--apply", action="store_true")
    wf_bulk.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    snaps_ls = sub.add_parser("snapshots-list", help="List agency snapshots via GET /snapshots/v2/:companyId.")
    snaps_ls.add_argument("--company-id")
    snaps_ls.add_argument("--type", choices=["own", "imported", "shared"], default="own")
    snaps_ls.add_argument("--limit", type=int, default=50)

    snap_insp = sub.add_parser("snapshot-inspect", help="Inspect a snapshot's 16-category asset inventory, dehydration state, and push batches.")
    snap_insp.add_argument("--snapshot-id", required=True)
    snap_insp.add_argument("--company-id")
    snap_insp.add_argument("--type", choices=["own", "imported", "shared"], default="own")

    snap_cr = sub.add_parser("snapshot-create", help="Preview or apply creating a new V2 agency snapshot from a source sub-account.")
    snap_cr.add_argument("--name", required=True)
    snap_cr.add_argument("--location-id", required=True)
    snap_cr.add_argument("--company-id")
    snap_cr.add_argument("--wait", action="store_true", help="Wait for snapshot dehydration to complete.")
    snap_cr.add_argument("--timeout-seconds", type=int, default=90)
    snap_cr.add_argument("--apply", action="store_true")
    snap_cr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    snap_ref = sub.add_parser("snapshot-refresh", help="Preview or apply refreshing an existing V2 agency snapshot from its linked source sub-account.")
    snap_ref.add_argument("--snapshot-id", required=True)
    snap_ref.add_argument("--company-id")
    snap_ref.add_argument("--wait", action="store_true", help="Wait for snapshot refresh dehydration to complete.")
    snap_ref.add_argument("--timeout-seconds", type=int, default=90)
    snap_ref.add_argument("--apply", action="store_true")
    snap_ref.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    snap_push = sub.add_parser("snapshot-push", help="Preview or apply pushing an agency V2 snapshot into one or more sub-accounts with optional post-push workflow drafting and dashboard unlocking.")
    snap_push.add_argument("--snapshot-id", required=True)
    snap_push.add_argument("--location-id")
    snap_push.add_argument("--location-ids", help="Comma-separated list of target locationIds.")
    snap_push.add_argument("--company-id")
    snap_push.add_argument("--skip-conflicts", action="store_true", help="Skip conflicting assets instead of overwriting conflicts.")
    snap_push.add_argument("--keep-workflow-status", action="store_true", help="Do not automatically bulk-switch target workflows to draft after push.")
    snap_push.add_argument("--skip-unlock-dashboards", action="store_true", help="Do not automatically unlock target dashboards RBAC after push.")
    snap_push.add_argument("--no-wait", action="store_true", help="Return immediately without polling push batch completion.")
    snap_push.add_argument("--timeout-seconds", type=int, default=120)
    snap_push.add_argument("--apply", action="store_true")
    snap_push.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    loc_full = sub.add_parser("location-full-unnerf", help="Preview or apply a single 5-layer governance un-nerf (40 location flags, user scopes + alias, dashboards RBAC, Custom SMTP, and 4-store rebilling).")
    loc_full.add_argument("--location-id")
    loc_full.add_argument("--location-ids", help="Comma-separated list of locationIds.")
    loc_full.add_argument("--user-id")
    loc_full.add_argument("--email")
    loc_full.add_argument("--company-id")
    loc_full.add_argument("--markup", type=int, default=5)
    loc_full.add_argument("--no-hold", action="store_true", help="Skip Stripe SaaS rebilling hold activation during Layer 5 rebilling sync.")
    loc_full.add_argument("--exclude-location-ids", help="Comma-separated location IDs excluded from rebilling holds/sync (merged with agency.json excluded_rebilling_location_ids).")
    loc_full.add_argument("--apply", action="store_true")
    loc_full.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    loc_clone_aud = sub.add_parser("location-clone-audit", help="Deep-audit a cloned or existing sub-account via backend.leadconnectorhq.com for asset parity, workflow draft safety, governance health, and brand-term leaks.")
    loc_clone_aud.add_argument("--location-id", required=True)
    loc_clone_aud.add_argument("--company-id")
    loc_clone_aud.add_argument("--brand-terms", help="Comma-separated list of source brand terms to scan for (e.g. webmakelij,intake).")

    em_tmps = sub.add_parser("email-templates", help="List sub-account Email Builder templates via Official API v2.")
    em_tmps.add_argument("--limit", type=int, default=100)

    trig_lnks = sub.add_parser("trigger-links", help="List sub-account trigger links via Official API v2.")

    sub_reb_aud = sub.add_parser("subaccount-rebrand-audit", help="Audit a sub-account via Official API v2 (GHL_PIT) for workflow draft state, integration risk workflows, empty custom values, and source brand terms.")
    sub_reb_aud.add_argument("--brand-terms", help="Comma-separated list of source brand terms to scan for.")

    prof_mat = sub.add_parser("profiles-matrix", help="Compare asset and workflow status across multiple configured sub-account profiles in ~/.config/legends-gohighlevel/config.json.")
    prof_mat.add_argument("--profiles", help="Optional comma-separated list of profile names.")

    prof_set = sub.add_parser("subaccount-profile-set", help="Save or update a named sub-account profile (location_id + PIT) in ~/.config/legends-gohighlevel/config.json.")
    prof_set.add_argument("--profile-name", required=True, help="Profile key (e.g. client-a or test-2).")
    prof_set.add_argument("--location-id", required=True)
    prof_set.add_argument("--pit", help="Path reference (@/path/to/pit.txt) for sub-account PIT (or set GHL_PIT / --pit-file / --pit-stdin; raw token literals on argv are refused).")
    prof_set.add_argument("--pit-file", help="File path containing the sub-account Private Integration Token.")
    prof_set.add_argument("--pit-stdin", action="store_true", help="Read the sub-account Private Integration Token from standard input.")
    prof_set.add_argument("--name", help="Human-readable workspace label.")
    prof_set.add_argument("--set-default", action="store_true", help="Make this profile the default sub-account profile.")
    prof_set.add_argument("--verify", action="store_true", help="Run a live read-only probe immediately after saving and persist verification metadata.")

    prof_test = sub.add_parser("subaccount-profile-test", help="Run a live read-only probe against a configured sub-account profile and report missing PIT scopes.")
    prof_test.add_argument("--profile-name", help="Optional profile key to test (defaults to --profile / default profile).")
    prof_test.add_argument("--all-lanes", action="store_true", help="Probe extended read lanes in addition to core lanes.")

    prof_use = sub.add_parser("subaccount-profile-use", help="Switch the default sub-account profile in ~/.config/legends-gohighlevel/config.json.")
    prof_use.add_argument("--profile-name", required=True)

    prof_del = sub.add_parser("subaccount-profile-delete", help="Remove a named sub-account profile from ~/.config/legends-gohighlevel/config.json.")
    prof_del.add_argument("--profile-name", required=True)

    sub_up = sub.add_parser("subaccount-update", help="Preview or apply a sub-account Business Profile update via Official API v2 (PUT /locations/:id).")
    sub_up.add_argument("--name")
    sub_up.add_argument("--email")
    sub_up.add_argument("--phone")
    sub_up.add_argument("--website")
    sub_up.add_argument("--address")
    sub_up.add_argument("--city")
    sub_up.add_argument("--state")
    sub_up.add_argument("--postal-code")
    sub_up.add_argument("--country")
    sub_up.add_argument("--timezone")
    sub_up.add_argument("--logo-url")
    sub_up.add_argument("--apply", action="store_true")
    sub_up.add_argument("--confirm-location")
    sub_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    sub_reb = sub.add_parser("subaccount-rebrand", help="Preview or apply an atomic sub-account rebrand (Business Profile, Custom Values, Trigger Links, Calendars) via Official API v2 (GHL_PIT).")
    sub_reb.add_argument("--name")
    sub_reb.add_argument("--email")
    sub_reb.add_argument("--phone")
    sub_reb.add_argument("--website")
    sub_reb.add_argument("--address")
    sub_reb.add_argument("--city")
    sub_reb.add_argument("--state")
    sub_reb.add_argument("--postal-code")
    sub_reb.add_argument("--country")
    sub_reb.add_argument("--timezone")
    sub_reb.add_argument("--logo-url")
    sub_reb.add_argument("--replace-from", help="Comma-separated list of old brand terms/URLs to replace.")
    sub_reb.add_argument("--replace-to", help="Comma-separated list of new brand terms/URLs (1-to-1 with --replace-from).")
    sub_reb.add_argument("--custom-values-json", help="JSON object of explicit Custom Value names/keys to values.")
    sub_reb.add_argument("--apply", action="store_true")
    sub_reb.add_argument("--confirm-location")
    sub_reb.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    for cf_cmd in ("custom-field-upsert", "custom-field-delete"):
        cfp = sub.add_parser(cf_cmd, help="Preview or apply a sub-account Custom Field creation, update, or deletion.")
        cfp.add_argument("--name", required=True)
        if cf_cmd == "custom-field-upsert":
            cfp.add_argument("--data-type", default="TEXT", help="Field dataType (e.g. TEXT, LARGE_TEXT, NUMERICAL, PHONE, MONETORY, SINGLE_OPTIONS, MULTIPLE_OPTIONS, DATE).")
            cfp.add_argument("--model", default="contact", choices=["contact", "opportunity"])
            cfp.add_argument("--placeholder")
            cfp.add_argument("--options", help="Comma-separated options for SINGLE_OPTIONS or MULTIPLE_OPTIONS.")
            cfp.add_argument("--custom-field-id")
        else:
            cfp.add_argument("--custom-field-id")
        cfp.add_argument("--apply", action="store_true")
        cfp.add_argument("--confirm-location")
        cfp.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    for tl_cmd in ("trigger-link-upsert", "trigger-link-delete"):
        tlp = sub.add_parser(tl_cmd, help="Preview or apply a sub-account Trigger Link creation, update, or deletion.")
        tlp.add_argument("--name", required=True)
        if tl_cmd == "trigger-link-upsert":
            tlp.add_argument("--redirect-to", required=True)
            tlp.add_argument("--link-id")
        else:
            tlp.add_argument("--link-id")
        tlp.add_argument("--apply", action="store_true")
        tlp.add_argument("--confirm-location")
        tlp.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    cal_up = sub.add_parser("calendar-update", help="Preview or apply updating a sub-account Calendar name, slug, description, or active state.")
    cal_up.add_argument("--calendar-id", required=True)
    cal_up.add_argument("--name")
    cal_up.add_argument("--slug")
    cal_up.add_argument("--description")
    cal_up.add_argument("--active", action="store_true", help="Set calendar isActive=true.")
    cal_up.add_argument("--inactive", action="store_true", help="Set calendar isActive=false.")
    cal_up.add_argument("--apply", action="store_true")
    cal_up.add_argument("--confirm-location")
    cal_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    conv_msgs = sub.add_parser("conversation-messages", help="List messages inside a sub-account conversation thread (PII-lean by default; --full reveals body and subject).")
    conv_msgs.add_argument("--conversation-id", required=True)
    conv_msgs.add_argument("--limit", type=int, default=20)
    conv_msgs.add_argument("--last-message-id", help="Cursor message ID for loading older messages.")
    conv_msgs.add_argument("--full", action="store_true", help="Include raw message body and subject (PII-full).")

    conv_up = sub.add_parser("conversation-update", help="Preview or apply updating a conversation's unread count or starred status.")
    conv_up.add_argument("--conversation-id", required=True)
    conv_up.add_argument("--unread-count", type=int)
    conv_up.add_argument("--starred", action="store_true")
    conv_up.add_argument("--unstarred", action="store_true")
    conv_up.add_argument("--apply", action="store_true")
    conv_up.add_argument("--confirm-location")
    conv_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    conv_mget = sub.add_parser("conversation-message-get", help="Get a single conversation message by ID (PII-lean by default; --full reveals body).")
    conv_mget.add_argument("--message-id", required=True)
    conv_mget.add_argument("--full", action="store_true")

    conv_eget = sub.add_parser("conversation-email-get", help="Get a single email message by ID (PII-lean by default; --full reveals body and HTML).")
    conv_eget.add_argument("--email-id", required=True)
    conv_eget.add_argument("--full", action="store_true")

    conv_send = sub.add_parser("conversation-send", help="Preview or apply sending an outbound message (SMS, Email, WhatsApp, Live_Chat) to a contact.")
    conv_send.add_argument("--contact-id", required=True)
    conv_send.add_argument("--type", default="SMS", choices=["SMS", "Email", "WhatsApp", "Live_Chat", "IG", "FB"])
    conv_send.add_argument("--message")
    conv_send.add_argument("--subject")
    conv_send.add_argument("--html")
    conv_send.add_argument("--apply", action="store_true")
    conv_send.add_argument("--confirm-location")
    conv_send.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    pit_cr = sub.add_parser("pit-create", help="Preview or apply creating a full-scope Private Integration Token (pit-...) on a sub-account via backend.leadconnectorhq.com.")
    pit_cr.add_argument("--location-id", required=True)
    pit_cr.add_argument("--name", required=True)
    pit_cr.add_argument("--description", default="")
    pit_cr.add_argument("--save-profile", help="Automatically save the new PIT into ~/.config/legends-gohighlevel/config.json under this profile name.")
    pit_cr.add_argument("--set-default-profile", action="store_true", help="Set --save-profile as the default sub-account profile.")
    pit_cr.add_argument("--company-id")
    pit_cr.add_argument("--apply", action="store_true")
    pit_cr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    pit_del = sub.add_parser("pit-delete", help="Preview or apply deleting a Private Integration on a sub-account via backend.leadconnectorhq.com.")
    pit_del.add_argument("--location-id", required=True)
    pit_del.add_argument("--integration-id", required=True)
    pit_del.add_argument("--company-id")
    pit_del.add_argument("--apply", action="store_true")
    pit_del.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    loc_cr = sub.add_parser("location-create", help="Preview or apply creating a new sub-account via POST /locations/ on backend.leadconnectorhq.com.")
    loc_cr.add_argument("--name", required=True)
    loc_cr.add_argument("--from-location-id", help="Inherit country, timezone, and contact defaults from an existing sub-account.")
    loc_cr.add_argument("--email")
    loc_cr.add_argument("--phone")
    loc_cr.add_argument("--website")
    loc_cr.add_argument("--address")
    loc_cr.add_argument("--city")
    loc_cr.add_argument("--state")
    loc_cr.add_argument("--postal-code")
    loc_cr.add_argument("--country")
    loc_cr.add_argument("--timezone")
    loc_cr.add_argument("--company-id")
    loc_cr.add_argument("--apply", action="store_true")
    loc_cr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    loc_prov = sub.add_parser("location-provision", help="1-command preview-first blank sub-account provisioning: POST /locations/ (no firstName/lastName) -> optional Stripe hold -> Account/Admin user -> 5-layer un-nerf -> optional PIT -> multi-layer readback.")
    loc_prov.add_argument("--name", required=True)
    loc_prov.add_argument("--from-location-id", help="Inherit country, timezone, and contact defaults from an existing sub-account.")
    loc_prov.add_argument("--email")
    loc_prov.add_argument("--phone")
    loc_prov.add_argument("--website")
    loc_prov.add_argument("--address")
    loc_prov.add_argument("--city")
    loc_prov.add_argument("--state")
    loc_prov.add_argument("--postal-code")
    loc_prov.add_argument("--country")
    loc_prov.add_argument("--timezone")
    loc_prov.add_argument("--owner-email", help="Account/Admin user email to create or attach and un-nerf.")
    loc_prov.add_argument("--owner-first-name", help="Account/Admin user first name (for new users).")
    loc_prov.add_argument("--owner-last-name", help="Account/Admin user last name (for new users).")
    loc_prov.add_argument("--owner-name", help="Account/Admin user full name (alternative to first/last name).")
    loc_prov.add_argument("--allow-alias-fallback", action="store_true", help="Retry owner user creation with local+<alias-tag>@domain on cross-agency email conflict.")
    loc_prov.add_argument("--alias-tag", default="ghl", help="Configurable plus-alias tag used with --allow-alias-fallback (default: ghl).")
    loc_prov.add_argument("--no-hold", action="store_true", help="Skip Stripe SaaS rebilling hold (keep saasMode=not_activated).")
    loc_prov.add_argument("--exclude-location-ids", help="Comma-separated location IDs excluded from rebilling holds/sync (merged with agency.json excluded_rebilling_location_ids).")
    loc_prov.add_argument("--markup", type=int, default=5)
    loc_prov.add_argument("--create-pit", action="store_true", help="Mint a 180-scope Private Integration Token on the provisioned sub-account.")
    loc_prov.add_argument("--pit-name", help="Name for the minted Private Integration Token.")
    loc_prov.add_argument("--pit-description", default="", help="Description for the minted Private Integration Token.")
    loc_prov.add_argument("--save-profile", help="Save the minted PIT into ~/.config/legends-gohighlevel/config.json under this profile name.")
    loc_prov.add_argument("--set-default-profile", action="store_true", help="Set --save-profile as the default sub-account profile.")
    loc_prov.add_argument("--company-id")
    loc_prov.add_argument("--apply", action="store_true")
    loc_prov.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    loc_bclone = sub.add_parser("location-batch-clone", help="1-command multi-sub-account batch cloner: creates N sub-accounts, pushes a V2 snapshot in 1 batch, drafts all workflows, runs 5-layer governance un-nerf + optional Stripe hold, and audits all clones.")
    loc_bclone.add_argument("--source-location-id", required=True)
    loc_bclone.add_argument("--names", required=True, help="Comma-separated list of target sub-account names to provision and clone.")
    loc_bclone.add_argument("--snapshot-id", help="Existing V2 snapshot ID to push (if omitted, creates a fresh snapshot from --source-location-id).")
    loc_bclone.add_argument("--assign-email", help="Assign all cloned sub-accounts to this user email (plus plus-alias siblings).")
    loc_bclone.add_argument("--assign-user-id", help="Assign all cloned sub-accounts to this user ID.")
    loc_bclone.add_argument("--keep-workflow-status", action="store_true", help="Do not bulk-switch cloned workflows to draft.")
    loc_bclone.add_argument("--skip-unnerf", action="store_true", help="Skip the 5-layer governance un-nerf and Stripe rebilling hold step.")
    loc_bclone.add_argument("--no-hold", action="store_true", help="Skip Stripe SaaS rebilling hold activation during Layer 5 rebilling sync.")
    loc_bclone.add_argument("--exclude-location-ids", help="Comma-separated location IDs excluded from rebilling holds/sync (merged with agency.json excluded_rebilling_location_ids).")
    loc_bclone.add_argument("--create-pits", action="store_true", help="Automatically mint a 180-scope Private Integration Token on each cloned sub-account.")
    loc_bclone.add_argument("--markup", type=int, default=5)
    loc_bclone.add_argument("--timeout-seconds", type=int, default=180)
    loc_bclone.add_argument("--company-id")
    loc_bclone.add_argument("--apply", action="store_true")
    loc_bclone.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    loc_reb = sub.add_parser("location-rebrand", help="Preview or apply an agency-level atomic sub-account rebrand (Business Profile, Custom Values, Trigger Links, Calendars, and optional internal Workflow Steps) via backend.leadconnectorhq.com.")
    loc_reb.add_argument("--location-id", required=True)
    loc_reb.add_argument("--name")
    loc_reb.add_argument("--email")
    loc_reb.add_argument("--phone")
    loc_reb.add_argument("--website")
    loc_reb.add_argument("--address")
    loc_reb.add_argument("--city")
    loc_reb.add_argument("--state")
    loc_reb.add_argument("--postal-code")
    loc_reb.add_argument("--country")
    loc_reb.add_argument("--timezone")
    loc_reb.add_argument("--logo-url")
    loc_reb.add_argument("--replace-from", help="Comma-separated list of old brand terms/URLs to replace.")
    loc_reb.add_argument("--replace-to", help="Comma-separated list of new brand terms/URLs (1-to-1 with --replace-from).")
    loc_reb.add_argument("--custom-values-json", help="JSON object of explicit Custom Value names/keys to values.")
    loc_reb.add_argument("--include-workflow-steps", action="store_true", help="Also apply --replace-from/--replace-to inside internal workflow action steps.")
    loc_reb.add_argument("--workflow-from-name", help="Rewrite email step from_name across workflows.")
    loc_reb.add_argument("--workflow-from-email", help="Rewrite email step from_email across workflows.")
    loc_reb.add_argument("--workflow-pixel-id", help="Rewrite Meta CAPI step pixel_id across workflows.")
    loc_reb.add_argument("--workflow-capi-token", help="Rewrite Meta CAPI step access_token across workflows.")
    loc_reb.add_argument("--company-id")
    loc_reb.add_argument("--apply", action="store_true")
    loc_reb.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    wf_xray = sub.add_parser("agency-workflow-xray", help="Deep-inspect internal workflow action steps (email senders/preheaders, Meta CAPI pixels, webhook URLs, and brand-term leaks) via GET /workflow/:locationId/:workflowId.")
    wf_xray.add_argument("--location-id", required=True)
    wf_xray.add_argument("--workflow-id", help="Inspect a single workflow ID (omit to x-ray all workflows in the location).")
    wf_xray.add_argument("--brand-terms", help="Comma-separated list of source brand terms to scan for inside workflow steps.")
    wf_xray.add_argument("--company-id")

    wf_sreb = sub.add_parser("workflow-steps-rebrand", help="Preview or apply bulk rebranding of internal workflow steps (email from_name/from_email/subject/preHeader, webhook URLs, Meta CAPI pixel_id/access_token) via PUT /workflow/:locationId/:workflowId.")
    wf_sreb.add_argument("--location-id", required=True)
    wf_sreb.add_argument("--workflow-ids", help="Comma-separated list of workflow IDs (omit to scan all workflows in the location).")
    wf_sreb.add_argument("--replace-from", help="Comma-separated list of old brand terms/URLs to replace inside workflow steps.")
    wf_sreb.add_argument("--replace-to", help="Comma-separated list of new brand terms/URLs (1-to-1 with --replace-from).")
    wf_sreb.add_argument("--from-name", help="Explicitly set email step from_name across matching steps.")
    wf_sreb.add_argument("--from-email", help="Explicitly set email step from_email across matching steps.")
    wf_sreb.add_argument("--templatize-senders", action="store_true", help="Convert hardcoded email step from_name/from_email to {{location.name}} and {{location.email}}.")
    wf_sreb.add_argument("--pixel-id", help="Explicitly set Meta CAPI step pixel_id across matching steps.")
    wf_sreb.add_argument("--capi-access-token", help="Explicitly set Meta CAPI step access_token across matching steps.")
    wf_sreb.add_argument("--company-id")
    wf_sreb.add_argument("--apply", action="store_true")
    wf_sreb.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    snap_sh = sub.add_parser("snapshot-share-link", help="Preview or apply generating a shareable snapshot link via POST /snapshots/share/v2/link.")
    snap_sh.add_argument("--snapshot-id", required=True)
    snap_sh.add_argument("--share-type", default="link", choices=["link", "permanent_link", "agency_restricted", "location_restricted"])
    snap_sh.add_argument("--relationship-number", help="Required if --share-type is agency_restricted.")
    snap_sh.add_argument("--share-location-id", help="Required if --share-type is location_restricted.")
    snap_sh.add_argument("--company-id")
    snap_sh.add_argument("--apply", action="store_true")
    snap_sh.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    sub.add_parser("subaccount-users", help="List users assigned to the sub-account via Official API v2 (GET /users/?locationId=...).")

    c_notes = sub.add_parser("contact-notes", help="List notes on a contact via Official API v2.")
    c_notes.add_argument("--contact-id", required=True)

    c_tasks = sub.add_parser("contact-tasks", help="List tasks on a contact via Official API v2.")
    c_tasks.add_argument("--contact-id", required=True)

    c_task_up = sub.add_parser("contact-task-upsert", help="Preview or apply creating or updating a task on a contact via Official API v2.")
    c_task_up.add_argument("--contact-id", required=True)
    c_task_up.add_argument("--title", required=True)
    c_task_up.add_argument("--body")
    c_task_up.add_argument("--due-date", help="ISO-8601 due date (e.g. 2026-12-31T17:00:00Z).")
    c_task_up.add_argument("--completed", action="store_true")
    c_task_up.add_argument("--assigned-to", help="User ID to assign the task to.")
    c_task_up.add_argument("--task-id", help="Task ID to update (omit to create a new task).")
    c_task_up.add_argument("--apply", action="store_true")
    c_task_up.add_argument("--confirm-location")
    c_task_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    cal_evs = sub.add_parser("calendar-events", help="List calendar events/appointments in the sub-account via Official API v2.")
    cal_evs.add_argument("--calendar-id", help="Calendar ID (defaults to first sub-account calendar if omitted).")
    cal_evs.add_argument("--user-id")
    cal_evs.add_argument("--group-id")
    cal_evs.add_argument("--start-time", help="Epoch ms start time (defaults to 30 days ago).")
    cal_evs.add_argument("--end-time", help="Epoch ms end time (defaults to 60 days ahead).")

    appt_cr = sub.add_parser("appointment-create", help="Preview or apply booking a calendar appointment via Official API v2.")
    appt_cr.add_argument("--calendar-id", required=True)
    appt_cr.add_argument("--contact-id", required=True)
    appt_cr.add_argument("--start-time", required=True, help="ISO-8601 start time (e.g. 2026-12-01T10:00:00-05:00).")
    appt_cr.add_argument("--end-time", help="ISO-8601 end time.")
    appt_cr.add_argument("--title")
    appt_cr.add_argument("--status", default="confirmed", choices=["confirmed", "new", "cancelled", "showed", "noshow", "invalid"])
    appt_cr.add_argument("--assigned-user-id")
    appt_cr.add_argument("--address")
    appt_cr.add_argument("--apply", action="store_true")
    appt_cr.add_argument("--confirm-location")
    appt_cr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    appt_get = sub.add_parser("appointment-get", help="Get a single calendar appointment by event ID.")
    appt_get.add_argument("--event-id", required=True)

    appt_up = sub.add_parser("appointment-update", help="Preview or apply updating an existing calendar appointment.")
    appt_up.add_argument("--event-id", required=True)
    appt_up.add_argument("--calendar-id")
    appt_up.add_argument("--start-time")
    appt_up.add_argument("--end-time")
    appt_up.add_argument("--title")
    appt_up.add_argument("--status", choices=["new", "confirmed", "cancelled", "showed", "noshow", "invalid", "completed", "active"])
    appt_up.add_argument("--assigned-user-id")
    appt_up.add_argument("--address")
    appt_up.add_argument("--notes")
    appt_up.add_argument("--ignore-free-slot-validation", action="store_true")
    appt_up.add_argument("--to-notify", action="store_true")
    appt_up.add_argument("--no-notify", action="store_true")
    appt_up.add_argument("--apply", action="store_true")
    appt_up.add_argument("--confirm-location")
    appt_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    appt_del = sub.add_parser("appointment-delete", help="Preview or apply deleting a calendar appointment (DELETE /calendars/events/{eventId}).")
    appt_del.add_argument("--event-id", required=True)
    appt_del.add_argument("--apply", action="store_true")
    appt_del.add_argument("--confirm-location")
    appt_del.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    form_subs = sub.add_parser("form-submissions", help="List form submissions (PII-lean by default; --full reveals customer details).")
    form_subs.add_argument("--form-id")
    form_subs.add_argument("--query")
    form_subs.add_argument("--start-at", help="Start date YYYY-MM-DD.")
    form_subs.add_argument("--end-at", help="End date YYYY-MM-DD.")
    form_subs.add_argument("--page", type=int, default=1)
    form_subs.add_argument("--limit", type=int, default=20)
    form_subs.add_argument("--full", action="store_true")

    surv_subs = sub.add_parser("survey-submissions", help="List survey submissions (PII-lean by default; --full reveals customer details).")
    surv_subs.add_argument("--survey-id")
    surv_subs.add_argument("--query")
    surv_subs.add_argument("--start-at", help="Start date YYYY-MM-DD.")
    surv_subs.add_argument("--end-at", help="End date YYYY-MM-DD.")
    surv_subs.add_argument("--page", type=int, default=1)
    surv_subs.add_argument("--limit", type=int, default=20)
    surv_subs.add_argument("--full", action="store_true")

    obj_get = sub.add_parser("object-record-get", help="Get a single Custom Object v2 record by object key and record ID.")
    obj_get.add_argument("--object-key", required=True)
    obj_get.add_argument("--record-id", required=True)

    obj_up = sub.add_parser("object-record-upsert", help="Preview or apply creating or updating a Custom Object v2 record.")
    obj_up.add_argument("--object-key", required=True)
    obj_up.add_argument("--record-id", help="Optional existing record ID to update (omit to create).")
    obj_up.add_argument("--properties-json", required=True, help="JSON object (or file path) of record properties.")
    obj_up.add_argument("--apply", action="store_true")
    obj_up.add_argument("--confirm-location")
    obj_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    obj_del = sub.add_parser("object-record-delete", help="Preview or apply deleting a Custom Object v2 record.")
    obj_del.add_argument("--object-key", required=True)
    obj_del.add_argument("--record-id", required=True)
    obj_del.add_argument("--apply", action="store_true")
    obj_del.add_argument("--confirm-location")
    obj_del.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    obj_rels = sub.add_parser("object-relations", help="List association relations for a CRM or Custom Object record.")
    obj_rels.add_argument("--record-id", required=True)
    obj_rels.add_argument("--skip", type=int, default=0)
    obj_rels.add_argument("--limit", type=int, default=20)

    obj_rcr = sub.add_parser("object-relation-create", help="Preview or apply creating an association relation between two records.")
    obj_rcr.add_argument("--association-id", required=True)
    obj_rcr.add_argument("--first-record-id", required=True)
    obj_rcr.add_argument("--second-record-id", required=True)
    obj_rcr.add_argument("--apply", action="store_true")
    obj_rcr.add_argument("--confirm-location")
    obj_rcr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    obj_rdel = sub.add_parser("object-relation-delete", help="Preview or apply deleting an association relation by ID.")
    obj_rdel.add_argument("--relation-id", required=True)
    obj_rdel.add_argument("--apply", action="store_true")
    obj_rdel.add_argument("--confirm-location")
    obj_rdel.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    medias_cmd = sub.add_parser("medias", help="List files in the sub-account Media Library via Official API v2.")
    medias_cmd.add_argument("--limit", type=int, default=50)
    medias_cmd.add_argument("--query", help="Optional filename search query.")

    prods_cmd = sub.add_parser("products", help="List products in the sub-account via Official API v2.")
    prods_cmd.add_argument("--limit", type=int, default=50)

    prod_up = sub.add_parser("product-upsert", help="Preview or apply creating or updating a sub-account product.")
    prod_up.add_argument("--name", required=True)
    prod_up.add_argument("--product-id", help="Optional existing product ID to update.")
    prod_up.add_argument("--product-type", default=None, choices=["DIGITAL", "PHYSICAL", "SERVICE"])
    prod_up.add_argument("--description")
    prod_up.add_argument("--available-in-store", action="store_true", default=False)
    prod_up.add_argument("--unavailable-in-store", action="store_true", default=False)
    prod_up.add_argument("--apply", action="store_true")
    prod_up.add_argument("--confirm-location")
    prod_up.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    prod_del = sub.add_parser("product-delete", help="Preview or apply deleting a sub-account product.")
    prod_del.add_argument("--product-id", required=True)
    prod_del.add_argument("--apply", action="store_true")
    prod_del.add_argument("--confirm-location")
    prod_del.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    invs_cmd = sub.add_parser("invoices", help="List invoices in the sub-account via Official API v2.")
    invs_cmd.add_argument("--limit", type=int, default=50)
    invs_cmd.add_argument("--offset", type=int, default=0)

    inv_cr = sub.add_parser("invoice-create", help="Preview or apply creating a sub-account invoice from a JSON payload.")
    inv_cr.add_argument("--invoice-json", required=True, help="JSON object or file path for POST /invoices/.")
    inv_cr.add_argument("--apply", action="store_true")
    inv_cr.add_argument("--confirm-location")
    inv_cr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    inv_snd = sub.add_parser("invoice-send", help="Preview or apply sending a sub-account invoice.")
    inv_snd.add_argument("--invoice-id", required=True)
    inv_snd.add_argument("--user-id", required=True, help="HighLevel user ID sending the invoice.")
    inv_snd.add_argument(
        "--action",
        default="email",
        choices=["email", "sms", "sms_and_email", "send_manually"],
        help="Delivery channel for POST /invoices/{invoiceId}/send (default: email).",
    )
    inv_snd.add_argument("--from-name", help="Optional sender display name for sentFrom.fromName.")
    inv_snd.add_argument("--from-email", help="Optional sender email address for sentFrom.fromEmail.")
    inv_snd.add_argument("--live-mode", action="store_true")
    inv_snd.add_argument("--apply", action="store_true")
    inv_snd.add_argument("--confirm-location")
    inv_snd.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    inv_void = sub.add_parser("invoice-void", help="Preview or apply voiding a sub-account invoice.")
    inv_void.add_argument("--invoice-id", required=True)
    inv_void.add_argument("--apply", action="store_true")
    inv_void.add_argument("--confirm-location")
    inv_void.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    txs_cmd = sub.add_parser("transactions", help="List payment transactions in the sub-account via Official API v2.")
    txs_cmd.add_argument("--limit", type=int, default=50)
    txs_cmd.add_argument("--offset", type=int, default=0)

    blogs_cmd = sub.add_parser("blogs", help="List blog sites in the sub-account via Official API v2.")
    blogs_cmd.add_argument("--limit", type=int, default=20)
    blogs_cmd.add_argument("--skip", type=int, default=0)

    sub.add_parser("social-accounts", help="List connected Social Planner accounts for GHL_LOCATION_ID.")

    soc_posts = sub.add_parser("social-posts", help="List Social Planner posts for GHL_LOCATION_ID.")
    soc_posts.add_argument("--limit", type=int, default=25)

    soc_cr = sub.add_parser("social-post-create", help="Preview or apply creating a Social Planner draft or scheduled post.")
    soc_cr.add_argument("--account-ids", required=True, help="Comma-separated Social Planner account IDs.")
    soc_cr.add_argument("--user-id", required=True, help="Sub-account user ID (obtain via subaccount-users).")
    soc_cr.add_argument("--summary", required=True, help="Post caption/body text.")
    soc_cr.add_argument("--type", default="post", choices=["post", "story", "reel"])
    soc_cr.add_argument("--media-urls", help="Optional comma-separated HTTPS media URLs.")
    soc_cr.add_argument("--schedule-date", help="Optional ISO-8601 schedule timestamp.")
    soc_cr.add_argument("--status", default="draft", choices=["draft", "scheduled"])
    soc_cr.add_argument("--apply", action="store_true")
    soc_cr.add_argument("--confirm-location")
    soc_cr.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    soc_del = sub.add_parser("social-post-delete", help="Preview or apply deleting a Social Planner post.")
    soc_del.add_argument("--post-id", required=True)
    soc_del.add_argument("--apply", action="store_true")
    soc_del.add_argument("--confirm-location")
    soc_del.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    sub.add_parser("x-bridge-status", help="Verify Official X API OAuth 1.0a connection and inspect SQLite X bridge jobs.")

    xb_sync = sub.add_parser("x-bridge-sync", help="Preview or apply syncing of 16:9 GoHighLevel Social Planner video posts to Official X API.")
    xb_sync.add_argument("--apply", action="store_true")
    xb_sync.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")
    xb_sync.add_argument("--cutoff-iso", default=DEFAULT_CUTOFF_ISO)
    xb_sync.add_argument("--reuse-media-id", help="Reuse an already uploaded X media_id_string.")
    xb_sync.add_argument("--local-media", help="Local MP4 path override to avoid re-downloading from CDN.")

    a2p_pf = sub.add_parser(
        "a2p-preflight",
        help="Audit GHL location profile and live website DOM for TCR/Twilio A2P 10DLC and LC Phone readiness.",
    )
    a2p_pf.add_argument("--location-id", help="Target GoHighLevel location ID.")
    a2p_pf.add_argument("--brand-name", required=True, help="Target canonical brand name.")
    a2p_pf.add_argument("--legal-name", help="Registered umbrella legal entity name (e.g. Example Holdings LLC) to verify DBA bridge on /privacy-policy and /terms-of-service.")
    a2p_pf.add_argument("--website", required=True, help="Target canonical website URL (must return 200 OK, not a 301 redirect pipe).")
    a2p_pf.add_argument("--email", help="Target canonical brand email.")
    a2p_pf.add_argument("--phone", help="Target LC Phone number in E.164 format (non-555).")
    a2p_pf.add_argument("--current-name", help="Current GHL location name override.")
    a2p_pf.add_argument("--current-website", help="Current GHL location website override.")
    a2p_pf.add_argument("--current-email", help="Current GHL location email override.")
    a2p_pf.add_argument("--current-phone", help="Current GHL location phone override.")
    a2p_pf.add_argument("--location-profile-json", help="JSON string or file path containing current GHL location profile.")
    a2p_pf.add_argument("--live-location", action="store_true", help="Fetch current GHL location profile via live API/backend.")
    a2p_pf.add_argument("--dom-json", help="JSON string or file path mapping root/privacy/terms keys to HTML strings for offline DOM auditing.")
    a2p_pf.add_argument("--skip-http", action="store_true", help="Skip live HTTP probing and run offline checks only.")
    a2p_pf.add_argument("--company-id", help="Optional GoHighLevel company ID override for live location lookup.")

    a2p_pack = sub.add_parser(
        "a2p-campaign-pack",
        help="Generate a complete, copy-paste and API-ready A2P 10DLC Campaign Registration JSON/Markdown bundle.",
    )
    a2p_pack.add_argument("--location-id", help="Target GoHighLevel location ID.")
    a2p_pack.add_argument("--brand-name", required=True, help="Target public brand name.")
    a2p_pack.add_argument("--legal-name", help="Registered legal entity name (defaults to --brand-name).")
    a2p_pack.add_argument("--website", required=True, help="Canonical live website root URL.")
    a2p_pack.add_argument("--email", required=True, help="Canonical support/dispatch email on the website domain.")
    a2p_pack.add_argument("--phone", help="Provisioned LC Phone number in E.164 format.")
    a2p_pack.add_argument("--address", help="Street address.")
    a2p_pack.add_argument("--city", help="City.")
    a2p_pack.add_argument("--state", help="State or province code.")
    a2p_pack.add_argument("--postal-code", help="Postal/ZIP code.")
    a2p_pack.add_argument("--country", default="US", help="2-letter ISO country code.")
    a2p_pack.add_argument("--timezone", default="America/Chicago", help="IANA timezone.")
    a2p_pack.add_argument("--use-case", default="LOW_VOLUME_MIXED", help="TCR campaign use case.")
    a2p_pack.add_argument("--vertical", default="CONSTRUCTION_MATERIALS", help="TCR business vertical.")
    a2p_pack.add_argument("--form-url", help="Full public URL where the SMS opt-in form is hosted.")
    a2p_pack.add_argument("--form-selector", default="form#quoteForm input#tcpaConsent", help="DOM selector for the opt-in form and checkbox.")
    a2p_pack.add_argument("--privacy-url", help="Full URL to the Privacy Policy page.")
    a2p_pack.add_argument("--terms-url", help="Full URL to the Terms of Service page.")
    a2p_pack.add_argument("--service-summary", help="Summary of the transactional/estimating use case.")
    a2p_pack.add_argument("--replace-from", help="Comma-separated legacy brand/domain strings to replace during GHL rebrand.")
    a2p_pack.add_argument("--output-markdown", help="Optional file path to write the rendered Markdown registration dossier.")
    a2p_pack.add_argument("--overwrite", action="store_true", help="Allow overwriting an existing --output-markdown file.")
    a2p_pack.add_argument("--allow-protected-folder", action="store_true", help="Allow writing inside Windows Controlled Folder Access directories.")

    a2p_tc_stat = sub.add_parser(
        "a2p-trust-center-status",
        help="Inspect live LC Phone sub-account, A2P Trust Center campaign draft, Persona KYC status, and available phone numbers.",
    )
    a2p_tc_stat.add_argument("--location-id", required=True, help="Target GoHighLevel location ID.")
    a2p_tc_stat.add_argument("--area-code", help="Optional 3-digit US area code (e.g. 512) to preview available LC Phone local numbers.")
    a2p_tc_stat.add_argument("--company-id", help="Optional GoHighLevel company ID override.")

    a2p_tc_stage = sub.add_parser(
        "a2p-trust-center-stage",
        help="Preview or apply enabling LC Phone and staging all GHL A2P 10DLC Trust Center fields (Business Profile, EIN, Authorized Rep, and Campaign Draft).",
    )
    a2p_tc_stage.add_argument("--location-id", required=True, help="Target GoHighLevel location ID.")
    a2p_tc_stage.add_argument("--brand-name", required=True, help="Public DBA / brand name.")
    a2p_tc_stage.add_argument("--legal-name", required=True, help="IRS-registered legal entity name (e.g. Example Concrete LLC).")
    a2p_tc_stage.add_argument("--ein", required=True, help="9-digit US EIN (e.g. 12-3456789).")
    a2p_tc_stage.add_argument("--website", required=True, help="Canonical live website root URL.")
    a2p_tc_stage.add_argument("--email", required=True, help="Canonical business email on the website domain.")
    a2p_tc_stage.add_argument("--phone", required=True, help="Valid E.164 business phone number.")
    a2p_tc_stage.add_argument("--address", required=True, help="IRS-registered street address.")
    a2p_tc_stage.add_argument("--city", required=True, help="IRS-registered city.")
    a2p_tc_stage.add_argument("--state", required=True, help="IRS-registered state code.")
    a2p_tc_stage.add_argument("--postal-code", required=True, help="IRS-registered postal/ZIP code.")
    a2p_tc_stage.add_argument("--country", default="US", help="2-letter ISO country code.")
    a2p_tc_stage.add_argument("--timezone", default="America/Chicago", help="IANA timezone.")
    a2p_tc_stage.add_argument("--rep-first-name", required=True, help="Authorized representative first name.")
    a2p_tc_stage.add_argument("--rep-last-name", required=True, help="Authorized representative last name.")
    a2p_tc_stage.add_argument("--rep-email", required=True, help="Authorized representative email.")
    a2p_tc_stage.add_argument("--rep-phone", required=True, help="Authorized representative E.164 phone number.")
    a2p_tc_stage.add_argument("--rep-position", default="Executive", help="Authorized representative position.")
    a2p_tc_stage.add_argument("--rep-title", default="CEO", help="Authorized representative job title.")
    a2p_tc_stage.add_argument("--industry", default="CONSTRUCTION", help="Trust Center business industry.")
    a2p_tc_stage.add_argument("--entity-type", default="Limited Liability Corporation", help="Trust Center legal entity type.")
    a2p_tc_stage.add_argument("--company-id", help="Optional GoHighLevel company ID override.")
    a2p_tc_stage.add_argument("--apply", action="store_true")
    a2p_tc_stage.add_argument("--confirm-plan", help="SHA-256 from the reviewed preview.")

    return p


def _load_json_or_path(raw: str | None, *, expect_type: type | tuple[type, ...] = dict):
    if not raw:
        return {} if expect_type is dict else []
    text = raw.strip()
    if not text.startswith(("{", "[")):
        p = Path(text).expanduser()
        _reject_symlink_chain(p)
        if p.is_file():
            if p.stat().st_size > MAX_CONFIG_BYTES:
                raise HighLevelError(f"JSON input file exceeds 1 MB limit: {p}")
            text = p.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise HighLevelError("Expected valid JSON input.") from exc
    if not isinstance(data, expect_type):
        if expect_type is list:
            expected_label = "JSON array"
        elif expect_type is dict:
            expected_label = "JSON object"
        else:
            expected_label = "JSON object or array"
        raise HighLevelError(f"Expected a {expected_label}.")
    return data


def _resolve_secret_input(
    raw_arg: str | None,
    *,
    flag_name: str,
    file_path: str | None = None,
    use_stdin: bool = False,
    env_var: str | None = None,
    required: bool = False,
) -> str | None:
    """Resolve a secret from @file, --*-file, --*-stdin, or environment while rejecting raw argv literals (CWE-214)."""
    if raw_arg is not None:
        cleaned = raw_arg.strip()
        if not cleaned.startswith("@"):
            raise HighLevelError(
                f"Refusing raw secret on {flag_name} (CWE-214). Pass {flag_name} @<path>, a file/stdin flag, or set {env_var or 'the secret'} in the environment."
            )
        p = Path(cleaned[1:]).expanduser()
        _reject_symlink_chain(p)
        if not p.is_file():
            raise HighLevelError(f"Secret file not found: {p}")
        if p.stat().st_size > MAX_CONFIG_BYTES:
            raise HighLevelError("Secret file exceeds size limit.")
        return p.read_text(encoding="utf-8").strip()
    if file_path:
        p = Path(file_path).expanduser()
        _reject_symlink_chain(p)
        if not p.is_file():
            raise HighLevelError(f"Secret file not found: {p}")
        if p.stat().st_size > MAX_CONFIG_BYTES:
            raise HighLevelError("Secret file exceeds size limit.")
        return p.read_text(encoding="utf-8").strip()
    if use_stdin:
        return sys.stdin.read().strip()
    if env_var:
        env_val = (os.environ.get(env_var) or "").strip()
        if env_val:
            return env_val
    if required:
        raise HighLevelError(
            f"Missing secret for {flag_name}; set {env_var or 'the secret'} in the environment or pass {flag_name} @<path>."
        )
    return None


def _parse_replace_pairs(replace_from: str | None, replace_to: str | None) -> list[tuple[str, str]]:
    if not replace_from and not replace_to:
        return []
    if not replace_from or replace_to is None:
        raise HighLevelError("Provide both --replace-from and --replace-to (comma-separated 1-to-1 pairs).")
    from_items = [x.strip() for x in replace_from.split(",") if x.strip()]
    to_items = [x.strip() for x in replace_to.split(",")]
    if len(from_items) != len(to_items):
        raise HighLevelError("--replace-from and --replace-to must have the same number of comma-separated items.")
    return list(zip(from_items, to_items))


def execute(args, client_factory=Client, backend_factory=BackendClient) -> dict:
    if args.command == "doctor" and not args.live:
        return {
            "module": "legends-gohighlevel",
            "version": __version__,
            "ok": True,
            "mode": "offline",
            "live_access": "not_checked",
        }
    if args.command == "resources":
        return resolve_resources()
    if args.command == "subaccount-config":
        cfg = dict(load_subaccount_config(profile=getattr(args, "profile", None)))
        cfg.pop("_resolved_token", None)
        return cfg
    if args.command == "subaccount-profile-set":
        resolved_pit = _resolve_secret_input(
            args.pit,
            flag_name="--pit",
            file_path=getattr(args, "pit_file", None),
            use_stdin=bool(getattr(args, "pit_stdin", False)),
            env_var="GHL_PIT",
            required=True,
        )
        saved = save_subaccount_profile(
            profile=args.profile_name,
            location_id=args.location_id,
            pit=str(resolved_pit),
            name=args.name,
            set_default=bool(args.set_default),
        )
        if getattr(args, "verify", False):
            verify_client = (
                client_factory(profile=args.profile_name)
                if client_factory is Client
                else client_factory()
            )
            probe = probe_live_lanes(verify_client, all_lanes=False)
            now_iso = datetime.now(timezone.utc).isoformat()
            record_subaccount_profile_verification(
                profile=args.profile_name,
                verified_at=now_iso,
                location_name=probe.get("location_name"),
                lanes_summary={
                    "lanes_passed": probe["lanes_passed"],
                    "lanes_skipped": probe.get("lanes_skipped", 0),
                    "lanes_total": probe["lanes_total"],
                    "missing_scopes": probe["missing_scopes"],
                },
            )
            refreshed = load_subaccount_config(profile=args.profile_name)
            refreshed.pop("_resolved_token", None)
            saved["config"] = refreshed
            saved["verification"] = probe
        return saved
    if args.command == "subaccount-profile-test":
        target_prof = getattr(args, "profile_name", None) or getattr(args, "profile", None)
        test_client = (
            client_factory(profile=target_prof)
            if (client_factory is Client and target_prof)
            else client_factory()
        )
        probe = probe_live_lanes(test_client, all_lanes=bool(getattr(args, "all_lanes", False)))
        cfg_now = load_subaccount_config(profile=target_prof)
        prof_key = target_prof or cfg_now.get("selected_profile")
        if prof_key and prof_key in (cfg_now.get("profiles") or {}):
            record_subaccount_profile_verification(
                profile=str(prof_key),
                verified_at=datetime.now(timezone.utc).isoformat(),
                location_name=probe.get("location_name"),
                lanes_summary={
                    "lanes_passed": probe["lanes_passed"],
                    "lanes_skipped": probe.get("lanes_skipped", 0),
                    "lanes_total": probe["lanes_total"],
                    "missing_scopes": probe["missing_scopes"],
                },
            )
        probe["profile"] = prof_key
        return probe
    if args.command == "subaccount-profile-use":
        return set_default_subaccount_profile(profile=args.profile_name)
    if args.command == "subaccount-profile-delete":
        return delete_subaccount_profile(profile=args.profile_name)
    if args.command == "agency-config":
        return load_agency_config()
    if args.command == "rebilling-audit":
        return rebilling_audit(
            wallet_topup_usd=args.wallet_topup,
            markup=args.markup,
            location_id=args.location_id,
        )
    if args.command == "scope-audit":
        cur = _load_json_or_path(args.current_scopes_json, expect_type=list) if args.current_scopes_json else None
        creator = _load_json_or_path(args.creator_scopes_json, expect_type=list) if args.creator_scopes_json else None
        return scope_audit(
            role=args.role,
            account_type=args.account_type,
            current_scopes=cur,
            creator_scopes=creator,
        )
    if args.command == "smtp-audit":
        return smtp_audit(company_id=args.company_id, location_id=args.location_id)
    if args.command == "dashboard-audit":
        cur_perms = (
            _load_json_or_path(args.current_permissions_json, expect_type=list)
            if args.current_permissions_json
            else None
        )
        return dashboard_permission_audit(
            location_id=args.location_id,
            dashboard_id=args.dashboard_id,
            current_permissions=cur_perms,
        )
    if args.command == "a2p-preflight":
        profile_data: dict = {}
        if args.location_profile_json:
            profile_data.update(_load_json_or_path(args.location_profile_json))
        if args.live_location:
            if args.location_id and args.company_id:
                backend = backend_factory(company_id=args.company_id)
                loc_resp = backend.request("GET", f"/locations/{valid_id(args.location_id)}")
            elif args.location_id:
                try:
                    backend = backend_factory(company_id=args.company_id)
                    loc_resp = backend.request("GET", f"/locations/{valid_id(args.location_id)}")
                except HighLevelError:
                    client = client_factory(location_id=args.location_id, profile=getattr(args, "profile", None))
                    loc_resp = client.request("GET", f"/locations/{client.location_id}")
            else:
                client = client_factory(profile=getattr(args, "profile", None))
                loc_resp = client.request("GET", f"/locations/{client.location_id}")
            loc_inner = loc_resp.get("location") if isinstance(loc_resp.get("location"), dict) else loc_resp
            if isinstance(loc_inner, dict):
                profile_data.update(loc_inner)
        if args.current_name is not None:
            profile_data["name"] = args.current_name
        if args.current_website is not None:
            profile_data["website"] = args.current_website
        if args.current_email is not None:
            profile_data["email"] = args.current_email
        if args.current_phone is not None:
            profile_data["phone"] = args.current_phone
        dom_map = _load_json_or_path(args.dom_json) if args.dom_json else None
        return a2p_preflight(
            brand_name=args.brand_name,
            website=args.website,
            email=args.email,
            phone=args.phone,
            location_id=args.location_id,
            legal_name=args.legal_name,
            current_profile=profile_data if profile_data else None,
            dom_fixtures=dom_map,
            skip_http=bool(args.skip_http),
        )
    if args.command == "a2p-campaign-pack":
        replace_from_list = (
            [x.strip() for x in args.replace_from.split(",") if x.strip()]
            if args.replace_from
            else None
        )
        res = a2p_campaign_pack(
            brand_name=args.brand_name,
            website=args.website,
            email=args.email,
            phone=args.phone,
            location_id=args.location_id,
            legal_name=args.legal_name,
            address=args.address,
            city=args.city,
            state=args.state,
            postal_code=args.postal_code,
            country=args.country,
            timezone=args.timezone,
            use_case=args.use_case,
            vertical=args.vertical,
            form_url=args.form_url,
            form_selector=args.form_selector,
            privacy_url=args.privacy_url,
            terms_url=args.terms_url,
            service_summary=args.service_summary,
            old_brand_terms=replace_from_list,
        )
        if args.output_markdown:
            out_path = _safe_write_text(
                Path(args.output_markdown),
                res["markdown"],
                overwrite=bool(getattr(args, "overwrite", False)),
                allow_protected_folder=bool(getattr(args, "allow_protected_folder", False)),
            )
            res["output_markdown_path"] = str(out_path)
        return res

    if args.command == "profiles-matrix":
        prof_list = [x.strip() for x in args.profiles.split(",") if x.strip()] if args.profiles else None
        return inspect_profiles_matrix(profiles=prof_list, client_factory=client_factory)

    # Internal backend commands
    if args.command in {
        "agency-locations",
        "location-create",
        "location-provision",
        "location-batch-clone",
        "location-rebrand",
        "location-rename",
        "location-unnerf",
        "location-full-unnerf",
        "location-clone-audit",
        "agency-users",
        "user-inspect",
        "user-create",
        "user-sync-locations",
        "user-unnerf",
        "smtp-status",
        "smtp-unlock",
        "dashboard-permissions",
        "unlock-dashboards",
        "rebilling-status",
        "rebilling-sync",
        "saas-hold-release",
        "pit-list",
        "pit-create",
        "pit-delete",
        "email-domains",
        "live-audit",
        "agency-workflows",
        "agency-workflow-xray",
        "workflow-bulk-status",
        "workflow-steps-rebrand",
        "snapshots-list",
        "snapshot-inspect",
        "snapshot-create",
        "snapshot-refresh",
        "snapshot-push",
        "snapshot-share-link",
        "a2p-trust-center-status",
        "a2p-trust-center-stage",
    }:
        if args.command == "location-rename":
            has_conf = bool(args.confirm_location or args.confirm_plan)
            if args.apply and not (args.confirm_location and args.confirm_plan):
                raise HighLevelError("--apply requires --confirm-location and --confirm-plan.")
            if has_conf and not args.apply:
                raise HighLevelError("Confirmation flags require --apply.")
        if args.command in {"user-sync-locations", "user-unnerf"}:
            has_conf = bool(args.confirm_user or args.confirm_plan)
            if args.apply and not (args.confirm_user and args.confirm_plan):
                raise HighLevelError("--apply requires --confirm-user and --confirm-plan.")
            if has_conf and not args.apply:
                raise HighLevelError("Confirmation flags require --apply.")
        if args.command in {
            "unlock-dashboards",
            "smtp-unlock",
            "location-create",
            "location-provision",
            "location-batch-clone",
            "location-rebrand",
            "location-unnerf",
            "location-full-unnerf",
            "user-create",
            "rebilling-sync",
            "saas-hold-release",
            "pit-create",
            "pit-delete",
            "workflow-bulk-status",
            "workflow-steps-rebrand",
            "snapshot-create",
            "snapshot-refresh",
            "snapshot-push",
            "snapshot-share-link",
            "a2p-trust-center-stage",
        }:
            if args.apply and not args.confirm_plan:
                raise HighLevelError("--apply requires --confirm-plan.")
            if args.confirm_plan and not args.apply:
                raise HighLevelError("--confirm-plan requires --apply.")

        backend = backend_factory(company_id=getattr(args, "company_id", None))
        if args.command == "agency-locations":
            return list_agency_locations(
                backend,
                company_id=args.company_id,
                location_id=args.location_id,
            )
        if args.command == "location-rename":
            plan = make_location_rename_plan(
                backend,
                location_id=args.location_id,
                name=args.name,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_location_rename_plan(
                backend,
                plan,
                confirm_location=args.confirm_location,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "location-unnerf":
            plan = make_location_unnerf_plan(
                backend,
                location_id=args.location_id,
                all_locations=args.all_locations,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_location_unnerf_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "agency-users":
            return list_agency_users(backend, company_id=args.company_id)
        if args.command == "user-inspect":
            return inspect_user(
                backend,
                user_id=args.user_id,
                email=args.email,
                company_id=args.company_id,
            )
        if args.command == "user-sync-locations":
            loc_list = (
                [x.strip() for x in args.location_ids.split(",") if x.strip()]
                if args.location_ids
                else None
            )
            plan = make_user_sync_locations_plan(
                backend,
                user_id=args.user_id,
                location_ids=loc_list,
                from_user_id=args.from_user_id,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_user_sync_locations_plan(
                backend,
                plan,
                confirm_user=args.confirm_user,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "user-unnerf":
            plan = make_user_unnerf_plan(
                backend,
                user_id=args.user_id,
                email=args.email,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_user_unnerf_plan(
                backend,
                plan,
                confirm_user=args.confirm_user,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "user-create":
            loc_list = (
                [x.strip() for x in args.location_ids.split(",") if x.strip()]
                if args.location_ids
                else []
            )
            if args.location_id and args.location_id.strip():
                if args.location_id.strip() not in loc_list:
                    loc_list.append(args.location_id.strip())
            plan = make_user_create_plan(
                backend,
                email=args.email,
                first_name=args.first_name,
                last_name=args.last_name,
                name=args.name,
                location_ids=loc_list or None,
                user_type=args.user_type,
                role=args.role,
                allow_alias_fallback=bool(args.allow_alias_fallback),
                alias_tag=args.alias_tag,
                attach_if_exists=bool(args.attach_if_exists),
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_user_create_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "smtp-status":
            return inspect_smtp_status(
                backend,
                location_id=args.location_id,
                all_locations=args.all_locations,
                company_id=args.company_id,
            )
        if args.command == "smtp-unlock":
            plan = make_smtp_unlock_plan(
                backend,
                location_id=args.location_id,
                all_locations=args.all_locations,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_smtp_unlock_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "dashboard-permissions":
            return inspect_dashboard_permissions(
                backend,
                location_id=args.location_id,
                all_locations=args.all_locations,
                company_id=args.company_id,
            )
        if args.command == "unlock-dashboards":
            plan = make_unlock_dashboards_plan(
                backend,
                location_id=args.location_id,
                all_locations=args.all_locations,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_unlock_dashboards_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "rebilling-status":
            excl_list = (
                [x.strip() for x in args.exclude_location_ids.split(",") if x.strip()]
                if args.exclude_location_ids
                else None
            )
            return inspect_rebilling_status(
                backend,
                location_id=args.location_id,
                all_locations=args.all_locations,
                company_id=args.company_id,
                markup=args.markup,
                exclude_location_ids=excl_list,
            )
        if args.command == "rebilling-sync":
            excl_list = (
                [x.strip() for x in args.exclude_location_ids.split(",") if x.strip()]
                if args.exclude_location_ids
                else None
            )
            enable_hold_arg: bool | None = True if args.enable_hold else (False if args.no_hold else None)
            plan = make_rebilling_sync_plan(
                backend,
                location_id=args.location_id,
                all_locations=args.all_locations,
                company_id=args.company_id,
                markup=args.markup,
                enable_hold_if_needed=enable_hold_arg,
                no_hold=bool(args.no_hold),
                exclude_location_ids=excl_list,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_rebilling_sync_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "saas-hold-release":
            loc_list = (
                [x.strip() for x in args.location_ids.split(",") if x.strip()]
                if args.location_ids
                else None
            )
            plan = make_saas_hold_release_plan(
                backend,
                location_id=args.location_id,
                location_ids=loc_list,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_saas_hold_release_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "pit-list":
            return list_private_integrations(backend, location_id=args.location_id)
        if args.command == "email-domains":
            return inspect_email_domains(
                backend,
                location_id=args.location_id,
                company_id=args.company_id,
            )
        if args.command == "live-audit":
            return live_agency_audit(backend, company_id=args.company_id, markup=args.markup)
        if args.command == "agency-workflows":
            return list_location_workflows_backend(backend, location_id=args.location_id)
        if args.command == "workflow-bulk-status":
            loc_list = (
                [x.strip() for x in args.location_ids.split(",") if x.strip()]
                if args.location_ids
                else None
            )
            wf_list = (
                [x.strip() for x in args.workflow_ids.split(",") if x.strip()]
                if args.workflow_ids
                else None
            )
            plan = make_workflow_bulk_status_plan(
                backend,
                status=args.status,
                location_id=args.location_id,
                location_ids=loc_list,
                workflow_ids=wf_list,
                only_changed=not bool(args.all),
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_workflow_bulk_status_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "snapshots-list":
            return list_agency_snapshots(
                backend,
                company_id=args.company_id,
                snapshot_type=args.type,
                limit=args.limit,
            )
        if args.command == "snapshot-inspect":
            return inspect_agency_snapshot(
                backend,
                snapshot_id=args.snapshot_id,
                company_id=args.company_id,
                snapshot_type=args.type,
            )
        if args.command == "snapshot-create":
            plan = make_snapshot_create_plan(
                backend,
                name=args.name,
                location_id=args.location_id,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_snapshot_create_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
                wait=bool(args.wait),
                timeout_seconds=args.timeout_seconds,
            )
        if args.command == "snapshot-refresh":
            plan = make_snapshot_refresh_plan(
                backend,
                snapshot_id=args.snapshot_id,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_snapshot_refresh_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
                wait=bool(args.wait),
                timeout_seconds=args.timeout_seconds,
            )
        if args.command == "snapshot-push":
            loc_list = (
                [x.strip() for x in args.location_ids.split(",") if x.strip()]
                if args.location_ids
                else []
            )
            if args.location_id and args.location_id.strip():
                if args.location_id.strip() not in loc_list:
                    loc_list.append(args.location_id.strip())
            plan = make_snapshot_push_plan(
                backend,
                snapshot_id=args.snapshot_id,
                location_ids=loc_list,
                company_id=args.company_id,
                overwrite_conflicts=not bool(args.skip_conflicts),
                draft_workflows=not bool(args.keep_workflow_status),
                unlock_dashboards=not bool(args.skip_unlock_dashboards),
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_snapshot_push_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
                wait=not bool(args.no_wait),
                timeout_seconds=args.timeout_seconds,
            )
        if args.command == "location-full-unnerf":
            loc_list = (
                [x.strip() for x in args.location_ids.split(",") if x.strip()]
                if args.location_ids
                else None
            )
            excl_list = (
                [x.strip() for x in args.exclude_location_ids.split(",") if x.strip()]
                if args.exclude_location_ids
                else None
            )
            plan = make_location_full_unnerf_plan(
                backend,
                location_id=args.location_id,
                location_ids=loc_list,
                user_id=args.user_id,
                email=args.email,
                company_id=args.company_id,
                markup=args.markup,
                no_hold=bool(args.no_hold),
                exclude_location_ids=excl_list,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_location_full_unnerf_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "location-clone-audit":
            terms = (
                [x.strip() for x in args.brand_terms.split(",") if x.strip()]
                if args.brand_terms
                else None
            )
            return inspect_location_clone_audit(
                backend,
                location_id=args.location_id,
                company_id=args.company_id,
                brand_terms=terms,
            )
        if args.command == "pit-create":
            plan = make_pit_create_plan(
                backend,
                location_id=args.location_id,
                name=args.name,
                description=args.description,
                save_profile=args.save_profile,
                set_default_profile=bool(args.set_default_profile),
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_pit_create_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "pit-delete":
            plan = make_pit_delete_plan(
                backend,
                location_id=args.location_id,
                integration_id=args.integration_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_pit_delete_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "location-create":
            plan = make_location_create_plan(
                backend,
                name=args.name,
                from_location_id=args.from_location_id,
                email=args.email,
                phone=args.phone,
                website=args.website,
                address=args.address,
                city=args.city,
                state=args.state,
                postal_code=args.postal_code,
                country=args.country,
                timezone=args.timezone,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_location_create_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "location-provision":
            excl_list = (
                [x.strip() for x in args.exclude_location_ids.split(",") if x.strip()]
                if args.exclude_location_ids
                else None
            )
            plan = make_location_provision_plan(
                backend,
                name=args.name,
                from_location_id=args.from_location_id,
                email=args.email,
                phone=args.phone,
                website=args.website,
                address=args.address,
                city=args.city,
                state=args.state,
                postal_code=args.postal_code,
                country=args.country,
                timezone=args.timezone,
                owner_email=args.owner_email,
                owner_first_name=args.owner_first_name,
                owner_last_name=args.owner_last_name,
                owner_name=args.owner_name,
                allow_alias_fallback=bool(args.allow_alias_fallback),
                alias_tag=args.alias_tag,
                no_hold=bool(args.no_hold),
                exclude_location_ids=excl_list,
                markup=args.markup,
                create_pit=bool(args.create_pit),
                pit_name=args.pit_name,
                pit_description=args.pit_description,
                save_profile=args.save_profile,
                set_default_profile=bool(args.set_default_profile),
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_location_provision_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "location-batch-clone":
            target_names = [x.strip() for x in args.names.split(",") if x.strip()]
            excl_list = (
                [x.strip() for x in args.exclude_location_ids.split(",") if x.strip()]
                if args.exclude_location_ids
                else None
            )
            plan = make_location_batch_clone_plan(
                backend,
                source_location_id=args.source_location_id,
                names=target_names,
                snapshot_id=args.snapshot_id,
                assign_email=args.assign_email,
                assign_user_id=args.assign_user_id,
                draft_workflows=not bool(args.keep_workflow_status),
                full_unnerf=not bool(args.skip_unnerf),
                markup=args.markup,
                no_hold=bool(args.no_hold),
                exclude_location_ids=excl_list,
                create_pits=bool(args.create_pits),
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_location_batch_clone_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
                timeout_seconds=args.timeout_seconds,
            )
        if args.command == "location-rebrand":
            pairs = _parse_replace_pairs(args.replace_from, args.replace_to)
            cv_map = _load_json_or_path(args.custom_values_json, expect_type=dict) if args.custom_values_json else None
            wf_capi = _resolve_secret_input(
                args.workflow_capi_token,
                flag_name="--workflow-capi-token",
                env_var="META_CAPI_ACCESS_TOKEN",
            )
            plan = make_location_rebrand_plan(
                backend,
                location_id=args.location_id,
                company_id=args.company_id,
                name=args.name,
                email=args.email,
                phone=args.phone,
                website=args.website,
                address=args.address,
                city=args.city,
                state=args.state,
                postal_code=args.postal_code,
                country=args.country,
                timezone=args.timezone,
                logo_url=args.logo_url,
                replace_pairs=pairs,
                custom_values_override=cv_map,
                include_workflow_steps=bool(args.include_workflow_steps),
                workflow_from_name=args.workflow_from_name,
                workflow_from_email=args.workflow_from_email,
                workflow_pixel_id=args.workflow_pixel_id,
                workflow_capi_token=wf_capi,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_location_rebrand_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "agency-workflow-xray":
            terms = (
                [x.strip() for x in args.brand_terms.split(",") if x.strip()]
                if args.brand_terms
                else None
            )
            return inspect_agency_workflows_xray(
                backend,
                location_id=args.location_id,
                workflow_id=args.workflow_id,
                brand_terms=terms,
            )
        if args.command == "workflow-steps-rebrand":
            pairs = _parse_replace_pairs(args.replace_from, args.replace_to)
            wf_ids = (
                [x.strip() for x in args.workflow_ids.split(",") if x.strip()]
                if args.workflow_ids
                else None
            )
            capi_tok = _resolve_secret_input(
                args.capi_access_token,
                flag_name="--capi-access-token",
                env_var="META_CAPI_ACCESS_TOKEN",
            )
            plan = make_workflow_steps_rebrand_plan(
                backend,
                location_id=args.location_id,
                workflow_ids=wf_ids,
                replace_pairs=pairs,
                from_name=args.from_name,
                from_email=args.from_email,
                pixel_id=args.pixel_id,
                capi_access_token=capi_tok,
                templatize_senders=bool(args.templatize_senders),
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_workflow_steps_rebrand_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "snapshot-share-link":
            plan = make_snapshot_share_link_plan(
                backend,
                snapshot_id=args.snapshot_id,
                share_type=args.share_type,
                company_id=args.company_id,
                relationship_number=args.relationship_number,
                share_location_id=args.share_location_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_snapshot_share_link_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )
        if args.command == "a2p-trust-center-status":
            return inspect_a2p_trust_center_status(
                backend,
                location_id=args.location_id,
                area_code=args.area_code,
            )
        if args.command == "a2p-trust-center-stage":
            plan = make_a2p_trust_center_stage_plan(
                backend,
                location_id=args.location_id,
                brand_name=args.brand_name,
                legal_name=args.legal_name,
                ein=args.ein,
                website=args.website,
                email=args.email,
                phone=args.phone,
                address=args.address,
                city=args.city,
                state=args.state,
                postal_code=args.postal_code,
                country=args.country,
                timezone=args.timezone,
                rep_first_name=args.rep_first_name,
                rep_last_name=args.rep_last_name,
                rep_email=args.rep_email,
                rep_phone=args.rep_phone,
                rep_position=args.rep_position,
                rep_title=args.rep_title,
                industry=args.industry,
                entity_type=args.entity_type,
                company_id=args.company_id,
            )
            if not args.apply:
                return {"mode": "preview", "plan": plan, "writes_sent": 0}
            return apply_a2p_trust_center_stage_plan(
                backend,
                plan,
                confirm_plan=args.confirm_plan,
            )

    if args.command in {
        "custom-value-upsert",
        "custom-value-delete",
        "custom-field-upsert",
        "custom-field-delete",
        "trigger-link-upsert",
        "trigger-link-delete",
        "calendar-update",
        "appointment-create",
        "appointment-update",
        "appointment-delete",
        "conversation-send",
        "conversation-update",
        "subaccount-update",
        "subaccount-rebrand",
        "workflow-status",
        "tag-upsert",
        "tag-delete",
        "contact-upsert",
        "contact-delete",
        "contact-tag",
        "contact-note",
        "contact-note-delete",
        "contact-task-upsert",
        "contact-task-delete",
        "contact-workflow-add",
        "contact-workflow-remove",
        "opportunity-create",
        "opportunity-upsert",
        "opportunity-update",
        "opportunity-delete",
        "object-record-upsert",
        "object-record-delete",
        "object-relation-create",
        "object-relation-delete",
        "social-post-create",
        "social-post-delete",
        "product-upsert",
        "product-delete",
        "invoice-create",
        "invoice-send",
        "invoice-void",
    }:
        confirmations = bool(args.confirm_location or args.confirm_plan)
        if args.apply and not (args.confirm_location and args.confirm_plan):
            raise HighLevelError("--apply requires --confirm-location and --confirm-plan.")
        if confirmations and not args.apply:
            raise HighLevelError("Confirmation flags require --apply.")

    prof = getattr(args, "profile", None)
    client = client_factory(profile=prof) if (client_factory is Client and prof) else client_factory()
    if args.command == "doctor":
        return probe_live_lanes(client, all_lanes=bool(getattr(args, "all_lanes", False)))
    if args.command == "subaccount-audit":
        return subaccount_audit(client)
    if args.command == "subaccount-rebrand-audit":
        terms = (
            [x.strip() for x in args.brand_terms.split(",") if x.strip()]
            if args.brand_terms
            else None
        )
        return subaccount_rebrand_audit(client, brand_terms=terms)
    if args.command == "subaccount-update":
        su_plan = make_subaccount_update_plan(
            client,
            name=args.name,
            email=args.email,
            phone=args.phone,
            website=args.website,
            address=args.address,
            city=args.city,
            state=args.state,
            postal_code=args.postal_code,
            country=args.country,
            timezone=args.timezone,
            logo_url=args.logo_url,
        )
        if not args.apply:
            return {"mode": "preview", "plan": su_plan, "writes_sent": 0}
        return apply_subaccount_update_plan(
            client,
            su_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "subaccount-rebrand":
        pairs = _parse_replace_pairs(args.replace_from, args.replace_to)
        cv_map = _load_json_or_path(args.custom_values_json, expect_type=dict) if args.custom_values_json else None
        sr_plan = make_subaccount_rebrand_plan(
            client,
            name=args.name,
            email=args.email,
            phone=args.phone,
            website=args.website,
            address=args.address,
            city=args.city,
            state=args.state,
            postal_code=args.postal_code,
            country=args.country,
            timezone=args.timezone,
            logo_url=args.logo_url,
            replace_pairs=pairs,
            custom_values_override=cv_map,
        )
        if not args.apply:
            return {"mode": "preview", "plan": sr_plan, "writes_sent": 0}
        return apply_subaccount_rebrand_plan(
            client,
            sr_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command in {"custom-field-upsert", "custom-field-delete"}:
        cf_action = "delete" if args.command == "custom-field-delete" else "upsert"
        opts = [x.strip() for x in args.options.split(",") if x.strip()] if getattr(args, "options", None) else None
        cf_plan = make_custom_field_plan(
            client,
            action=cf_action,
            name=args.name,
            data_type=getattr(args, "data_type", "TEXT"),
            model=getattr(args, "model", "contact"),
            placeholder=getattr(args, "placeholder", None),
            options=opts,
            custom_field_id=getattr(args, "custom_field_id", None),
        )
        if not args.apply:
            return {"mode": "preview", "plan": cf_plan, "writes_sent": 0}
        return apply_custom_field_plan(
            client,
            cf_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command in {"trigger-link-upsert", "trigger-link-delete"}:
        tl_action = "delete" if args.command == "trigger-link-delete" else "upsert"
        tl_plan = make_trigger_link_plan(
            client,
            action=tl_action,
            name=args.name,
            redirect_to=getattr(args, "redirect_to", None),
            link_id=getattr(args, "link_id", None),
        )
        if not args.apply:
            return {"mode": "preview", "plan": tl_plan, "writes_sent": 0}
        return apply_trigger_link_plan(
            client,
            tl_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "calendar-update":
        if args.active and args.inactive:
            raise HighLevelError("Pass either --active or --inactive, not both.")
        is_act = True if args.active else (False if args.inactive else None)
        cal_plan = make_calendar_update_plan(
            client,
            calendar_id=args.calendar_id,
            name=args.name,
            slug=args.slug,
            description=args.description,
            is_active=is_act,
        )
        if not args.apply:
            return {"mode": "preview", "plan": cal_plan, "writes_sent": 0}
        return apply_calendar_update_plan(
            client,
            cal_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "conversation-messages":
        return list_conversation_messages(
            client,
            conversation_id=args.conversation_id,
            limit=args.limit,
            last_message_id=getattr(args, "last_message_id", None),
            full=bool(getattr(args, "full", False)),
        )
    if args.command == "conversation-update":
        if args.starred and args.unstarred:
            raise HighLevelError("Pass either --starred or --unstarred, not both.")
        starred_val = True if args.starred else (False if args.unstarred else None)
        cu_plan = make_conversation_update_plan(
            client,
            conversation_id=args.conversation_id,
            unread_count=args.unread_count,
            starred=starred_val,
        )
        if not args.apply:
            return {"mode": "preview", "plan": cu_plan, "writes_sent": 0}
        return apply_conversation_update_plan(
            client,
            cu_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "conversation-message-get":
        return get_conversation_message(
            client,
            message_id=args.message_id,
            full=bool(args.full),
        )
    if args.command == "conversation-email-get":
        return get_conversation_email(
            client,
            email_id=args.email_id,
            full=bool(args.full),
        )
    if args.command == "conversation-send":
        cs_plan = make_conversation_send_plan(
            client,
            contact_id=args.contact_id,
            message_type=args.type,
            message=args.message,
            subject=args.subject,
            html=args.html,
        )
        if not args.apply:
            return {"mode": "preview", "plan": cs_plan, "writes_sent": 0}
        return apply_conversation_send_plan(
            client,
            cs_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "email-templates":
        return list_email_templates(client, limit=args.limit)
    if args.command == "trigger-links":
        return list_trigger_links(client)
    if args.command == "subaccount-users":
        return list_subaccount_users(client)
    if args.command == "contact-get":
        return get_contact(client, contact_id=args.contact_id, full=bool(args.full))
    if args.command == "contact-delete":
        cd_plan = make_contact_delete_plan(client, contact_id=args.contact_id)
        if not args.apply:
            return {"mode": "preview", "plan": cd_plan, "writes_sent": 0}
        return apply_contact_delete_plan(
            client,
            cd_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command in {"contact-workflow-add", "contact-workflow-remove"}:
        cw_plan = make_contact_workflow_plan(
            client,
            contact_id=args.contact_id,
            workflow_id=args.workflow_id,
            remove=(args.command == "contact-workflow-remove"),
            event_start_time=getattr(args, "event_start_time", None),
        )
        if not args.apply:
            return {"mode": "preview", "plan": cw_plan, "writes_sent": 0}
        return apply_contact_workflow_plan(
            client,
            cw_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "contact-notes":
        return list_contact_notes(client, contact_id=args.contact_id)
    if args.command == "contact-note-delete":
        cnd_plan = make_contact_note_delete_plan(
            client,
            contact_id=args.contact_id,
            note_id=args.note_id,
        )
        if not args.apply:
            return {"mode": "preview", "plan": cnd_plan, "writes_sent": 0}
        return apply_contact_note_delete_plan(
            client,
            cnd_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "contact-tasks":
        return list_contact_tasks(client, contact_id=args.contact_id)
    if args.command == "contact-task-upsert":
        ctk_plan = make_contact_task_plan(
            client,
            contact_id=args.contact_id,
            title=args.title,
            body=args.body,
            due_date=args.due_date,
            completed=bool(args.completed),
            assigned_to=args.assigned_to,
            task_id=args.task_id,
        )
        if not args.apply:
            return {"mode": "preview", "plan": ctk_plan, "writes_sent": 0}
        return apply_contact_task_plan(
            client,
            ctk_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "contact-task-delete":
        ctd_plan = make_contact_task_delete_plan(
            client,
            contact_id=args.contact_id,
            task_id=args.task_id,
        )
        if not args.apply:
            return {"mode": "preview", "plan": ctd_plan, "writes_sent": 0}
        return apply_contact_task_delete_plan(
            client,
            ctd_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "calendar-events":
        return list_calendar_events(
            client,
            calendar_id=args.calendar_id,
            user_id=args.user_id,
            group_id=args.group_id,
            start_time=args.start_time,
            end_time=args.end_time,
        )
    if args.command == "appointment-get":
        return get_appointment(client, event_id=args.event_id)
    if args.command == "appointment-create":
        ap_plan = make_appointment_create_plan(
            client,
            calendar_id=args.calendar_id,
            contact_id=args.contact_id,
            start_time=args.start_time,
            end_time=args.end_time,
            title=args.title,
            appointment_status=args.status,
            assigned_user_id=args.assigned_user_id,
            address=args.address,
        )
        if not args.apply:
            return {"mode": "preview", "plan": ap_plan, "writes_sent": 0}
        return apply_appointment_create_plan(
            client,
            ap_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "appointment-update":
        if args.to_notify and args.no_notify:
            raise HighLevelError("Pass either --to-notify or --no-notify, not both.")
        notify_val = True if args.to_notify else (False if args.no_notify else None)
        au_plan = make_appointment_update_plan(
            client,
            event_id=args.event_id,
            calendar_id=args.calendar_id,
            start_time=args.start_time,
            end_time=args.end_time,
            title=args.title,
            appointment_status=args.status,
            assigned_user_id=args.assigned_user_id,
            address=args.address,
            notes=args.notes,
            ignore_free_slot_validation=bool(args.ignore_free_slot_validation),
            to_notify=notify_val,
        )
        if not args.apply:
            return {"mode": "preview", "plan": au_plan, "writes_sent": 0}
        return apply_appointment_update_plan(
            client,
            au_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "appointment-delete":
        ad_plan = make_appointment_delete_plan(client, event_id=args.event_id)
        if not args.apply:
            return {"mode": "preview", "plan": ad_plan, "writes_sent": 0}
        return apply_appointment_delete_plan(
            client,
            ad_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "form-submissions":
        return list_form_submissions(
            client,
            form_id=args.form_id,
            query=args.query,
            start_at=args.start_at,
            end_at=args.end_at,
            page=args.page,
            limit=args.limit,
            full=bool(args.full),
        )
    if args.command == "survey-submissions":
        return list_survey_submissions(
            client,
            survey_id=args.survey_id,
            query=args.query,
            start_at=args.start_at,
            end_at=args.end_at,
            page=args.page,
            limit=args.limit,
            full=bool(args.full),
        )
    if args.command == "object-record-get":
        return get_object_record(client, object_key=args.object_key, record_id=args.record_id)
    if args.command == "object-record-upsert":
        props = _load_json_or_path(args.properties_json, expect_type=dict)
        oru_plan = make_object_record_upsert_plan(
            client,
            object_key=args.object_key,
            properties=props,
            record_id=args.record_id,
        )
        if not args.apply:
            return {"mode": "preview", "plan": oru_plan, "writes_sent": 0}
        return apply_object_record_upsert_plan(
            client,
            oru_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "object-record-delete":
        ord_plan = make_object_record_delete_plan(
            client,
            object_key=args.object_key,
            record_id=args.record_id,
        )
        if not args.apply:
            return {"mode": "preview", "plan": ord_plan, "writes_sent": 0}
        return apply_object_record_delete_plan(
            client,
            ord_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "object-relations":
        return list_object_relations(
            client,
            record_id=args.record_id,
            skip=args.skip,
            limit=args.limit,
        )
    if args.command == "object-relation-create":
        orc_plan = make_object_relation_create_plan(
            client,
            association_id=args.association_id,
            first_record_id=args.first_record_id,
            second_record_id=args.second_record_id,
        )
        if not args.apply:
            return {"mode": "preview", "plan": orc_plan, "writes_sent": 0}
        return apply_object_relation_create_plan(
            client,
            orc_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "object-relation-delete":
        oreld_plan = make_object_relation_delete_plan(client, relation_id=args.relation_id)
        if not args.apply:
            return {"mode": "preview", "plan": oreld_plan, "writes_sent": 0}
        return apply_object_relation_delete_plan(
            client,
            oreld_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "medias":
        return list_media_files(client, limit=args.limit, query_str=args.query)
    if args.command == "products":
        return list_products(client, limit=args.limit)
    if args.command == "product-upsert":
        if getattr(args, "available_in_store", False) and getattr(args, "unavailable_in_store", False):
            raise HighLevelError("Cannot pass both --available-in-store and --unavailable-in-store.")
        if getattr(args, "unavailable_in_store", False):
            avail: bool | None = False
        elif getattr(args, "available_in_store", False):
            avail = True
        else:
            avail = None
        pu_plan = make_product_upsert_plan(
            client,
            name=args.name,
            product_id=args.product_id,
            product_type=args.product_type,
            description=args.description,
            available_in_store=avail,
        )
        if not args.apply:
            return {"mode": "preview", "plan": pu_plan, "writes_sent": 0}
        return apply_product_upsert_plan(
            client,
            pu_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "product-delete":
        pd_plan = make_product_delete_plan(client, product_id=args.product_id)
        if not args.apply:
            return {"mode": "preview", "plan": pd_plan, "writes_sent": 0}
        return apply_product_delete_plan(
            client,
            pd_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "invoices":
        return list_invoices(client, limit=args.limit, offset=args.offset)
    if args.command == "invoice-create":
        inv_payload = _load_json_or_path(args.invoice_json, expect_type=dict)
        ic_plan = make_invoice_create_plan(client, invoice_payload=inv_payload)
        if not args.apply:
            return {"mode": "preview", "plan": ic_plan, "writes_sent": 0}
        return apply_invoice_create_plan(
            client,
            ic_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "invoice-send":
        is_plan = make_invoice_send_plan(
            client,
            invoice_id=args.invoice_id,
            user_id=args.user_id,
            action=args.action,
            from_name=args.from_name,
            from_email=args.from_email,
            live_mode=bool(args.live_mode),
        )
        if not args.apply:
            return {"mode": "preview", "plan": is_plan, "writes_sent": 0}
        return apply_invoice_send_plan(
            client,
            is_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "invoice-void":
        iv_plan = make_invoice_void_plan(client, invoice_id=args.invoice_id)
        if not args.apply:
            return {"mode": "preview", "plan": iv_plan, "writes_sent": 0}
        return apply_invoice_void_plan(
            client,
            iv_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "transactions":
        return list_transactions(client, limit=args.limit, offset=args.offset)
    if args.command == "blogs":
        return list_blogs(client, limit=args.limit, skip=args.skip)
    if args.command == "location":
        return location_snapshot(client)
    if args.command == "custom-values":
        return list_custom_values(client)
    if args.command == "custom-fields":
        return list_custom_fields(client, model=getattr(args, "model", None))
    if args.command == "pipelines":
        return list_pipelines(client)
    if args.command == "calendars":
        return list_calendars(client)
    if args.command == "calendar-slots":
        return list_calendar_free_slots(
            client,
            calendar_id=args.calendar_id,
            start_date=args.start_date,
            end_date=args.end_date,
            timezone=args.timezone,
        )
    if args.command == "workflows":
        return list_workflows(client)
    if args.command == "forms":
        return list_forms(client, limit=args.limit)
    if args.command == "surveys":
        return list_surveys(client, limit=args.limit)
    if args.command == "tags":
        return list_tags(client)
    if args.command == "funnels":
        return list_funnels(client, limit=args.limit, include_redirects=args.include_redirects)
    if args.command == "objects":
        return list_objects(client)
    if args.command == "object-records":
        return search_object_records(
            client,
            object_key=args.object_key,
            query=args.query,
            page=args.page,
            page_limit=args.limit,
        )
    if args.command == "associations":
        return list_associations(client)
    if args.command == "voice-ai-agents":
        return list_voice_ai_agents(client)
    if args.command == "voice-ai-calls":
        return list_voice_ai_calls(client, limit=args.limit, page=getattr(args, "page", 1))
    if args.command == "conversation-ai-agents":
        return list_conversation_ai_agents(client)
    if args.command == "workflow-step-types":
        return list_workflow_step_types(client)
    if args.command == "workflow-inspect":
        return inspect_workflow_definition(client, workflow_id=args.workflow_id)
    if args.command == "workflow-logs":
        return list_workflow_logs(client, workflow_id=args.workflow_id, limit=args.limit)
    if args.command == "workflow-validate":
        defn = _load_json_or_path(args.definition_json, expect_type=dict)
        return validate_workflow_definition(client, definition=defn)
    if args.command == "workflow-status":
        wf_plan = make_workflow_status_plan(
            client,
            workflow_id=args.workflow_id,
            status=args.status,
        )
        if not args.apply:
            return {"mode": "preview", "plan": wf_plan, "writes_sent": 0}
        return apply_workflow_status_plan(
            client,
            wf_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "contacts":
        filters_val = (
            _load_json_or_path(args.filters_json, expect_type=list)
            if getattr(args, "filters_json", None)
            else None
        )
        return search_contacts(
            client,
            query=args.query,
            limit=args.limit,
            full=args.full,
            start_after=getattr(args, "start_after", None),
            start_after_id=getattr(args, "start_after_id", None),
            page=getattr(args, "page", None),
            filters=filters_val,
        )
    if args.command == "opportunities":
        return search_opportunities(
            client,
            pipeline_id=args.pipeline_id,
            stage_id=args.stage_id,
            status=args.status,
            limit=args.limit,
            page=getattr(args, "page", None),
            start_after=getattr(args, "start_after", None),
            start_after_id=getattr(args, "start_after_id", None),
            contact_id=getattr(args, "contact_id", None),
            assigned_to=getattr(args, "assigned_to", None),
            query=getattr(args, "query", None),
        )
    if args.command == "opportunity-get":
        return get_opportunity(client, opportunity_id=args.opportunity_id)
    if args.command == "opportunity-create":
        cf_val = (
            _load_json_or_path(args.custom_fields_json, expect_type=(dict, list))
            if getattr(args, "custom_fields_json", None)
            else None
        )
        oc_plan = make_opportunity_create_plan(
            client,
            pipeline_id=args.pipeline_id,
            contact_id=args.contact_id,
            title=args.title,
            stage_id=args.stage_id,
            status=args.status,
            monetary_value=args.monetary_value,
            assigned_to=args.assigned_to,
            custom_fields=cf_val,
        )
        if not args.apply:
            return {"mode": "preview", "plan": oc_plan, "writes_sent": 0}
        return apply_opportunity_create_plan(
            client,
            oc_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "opportunity-upsert":
        ou_plan = make_opportunity_upsert_plan(
            client,
            pipeline_id=args.pipeline_id,
            contact_id=args.contact_id,
            title=args.title,
            stage_id=args.stage_id,
            status=args.status,
            monetary_value=args.monetary_value,
            assigned_to=args.assigned_to,
        )
        if not args.apply:
            return {"mode": "preview", "plan": ou_plan, "writes_sent": 0}
        return apply_opportunity_upsert_plan(
            client,
            ou_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "opportunity-delete":
        od_plan = make_opportunity_delete_plan(client, opportunity_id=args.opportunity_id)
        if not args.apply:
            return {"mode": "preview", "plan": od_plan, "writes_sent": 0}
        return apply_opportunity_delete_plan(
            client,
            od_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "conversations":
        return triage_conversations(
            client,
            limit=args.limit,
            start_after_date=getattr(args, "start_after_date", None),
            status=getattr(args, "status", None),
            query=getattr(args, "query", None),
        )
    if args.command == "social-accounts":
        return list_social_accounts(client)
    if args.command == "social-posts":
        return list_social_posts(client, limit=args.limit)
    if args.command == "social-post-create":
        acct_list = [x.strip() for x in args.account_ids.split(",") if x.strip()]
        media_list = (
            [x.strip() for x in args.media_urls.split(",") if x.strip()]
            if getattr(args, "media_urls", None)
            else None
        )
        spc_plan = make_social_post_create_plan(
            client,
            account_ids=acct_list,
            user_id=args.user_id,
            summary=args.summary,
            post_type=args.type,
            media_urls=media_list,
            schedule_date=args.schedule_date,
            status=args.status,
        )
        if not args.apply:
            return {"mode": "preview", "plan": spc_plan, "writes_sent": 0}
        return apply_social_post_create_plan(
            client,
            spc_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "social-post-delete":
        spd_plan = make_social_post_delete_plan(client, post_id=args.post_id)
        if not args.apply:
            return {"mode": "preview", "plan": spd_plan, "writes_sent": 0}
        return apply_social_post_delete_plan(
            client,
            spd_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )
    if args.command == "x-bridge-status":
        x_client = XOfficialClient()
        bridge = GhlXBridge()
        return {
            "x_user": x_client.verify_user(),
            "db_path": str(bridge.db_path),
            "jobs": bridge.list_jobs(),
        }
    if args.command == "x-bridge-sync":
        if args.apply and not getattr(args, "confirm_plan", None):
            raise HighLevelError("--apply requires --confirm-plan from the reviewed x-bridge-sync preview.")
        if getattr(args, "confirm_plan", None) and not args.apply:
            raise HighLevelError("--confirm-plan requires --apply.")
        bridge = GhlXBridge()
        local_override = Path(args.local_media).expanduser() if getattr(args, "local_media", None) else None
        if local_override is not None:
            _reject_symlink_chain(local_override)
        return bridge.sync(
            client,
            apply=bool(args.apply),
            confirm_plan=getattr(args, "confirm_plan", None),
            cutoff_iso=args.cutoff_iso,
            reuse_media_id=getattr(args, "reuse_media_id", None),
            local_media_override=local_override,
        )

    if args.command in {"tag-upsert", "tag-delete"}:
        t_delete = args.command == "tag-delete"
        t_plan = make_tag_plan(
            client,
            name=args.name,
            tag_id=getattr(args, "tag_id", None),
            delete=t_delete,
        )
        if not args.apply:
            return {"mode": "preview", "plan": t_plan, "writes_sent": 0}
        return apply_tag_plan(
            client,
            t_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )

    if args.command == "contact-upsert":
        if getattr(args, "dnd", False) and getattr(args, "no_dnd", False):
            raise HighLevelError("Pass either --dnd or --no-dnd, not both.")
        dnd_val = True if getattr(args, "dnd", False) else (False if getattr(args, "no_dnd", False) else None)
        tag_list = [x.strip() for x in args.tags.split(",") if x.strip()] if args.tags else None
        cf_val = (
            _load_json_or_path(args.custom_fields_json, expect_type=(dict, list))
            if getattr(args, "custom_fields_json", None)
            else None
        )
        c_plan = make_contact_upsert_plan(
            client,
            contact_id=getattr(args, "contact_id", None),
            email=args.email,
            phone=args.phone,
            first_name=args.first_name,
            last_name=args.last_name,
            name=args.name,
            tags=tag_list,
            company_name=getattr(args, "company_name", None),
            address1=getattr(args, "address1", None),
            city=getattr(args, "city", None),
            state=getattr(args, "state", None),
            postal_code=getattr(args, "postal_code", None),
            country=getattr(args, "country", None),
            website=getattr(args, "website", None),
            timezone_str=getattr(args, "timezone", None),
            source=getattr(args, "source", None),
            dnd=dnd_val,
            assigned_to=getattr(args, "assigned_to", None),
            custom_fields=cf_val,
        )
        if not args.apply:
            return {"mode": "preview", "plan": c_plan, "writes_sent": 0}
        return apply_contact_upsert_plan(
            client,
            c_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )

    if args.command == "contact-tag":
        tag_list = [x.strip() for x in args.tags.split(",") if x.strip()]
        ct_plan = make_contact_tag_plan(
            client,
            contact_id=args.contact_id,
            tags=tag_list,
            remove=args.remove,
        )
        if not args.apply:
            return {"mode": "preview", "plan": ct_plan, "writes_sent": 0}
        return apply_contact_tag_plan(
            client,
            ct_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )

    if args.command == "contact-note":
        cn_plan = make_contact_note_plan(
            client,
            contact_id=args.contact_id,
            body=args.body,
        )
        if not args.apply:
            return {"mode": "preview", "plan": cn_plan, "writes_sent": 0}
        return apply_contact_note_plan(
            client,
            cn_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )

    if args.command == "opportunity-update":
        cf_val = (
            _load_json_or_path(args.custom_fields_json, expect_type=(dict, list))
            if getattr(args, "custom_fields_json", None)
            else None
        )
        o_plan = make_opportunity_update_plan(
            client,
            opportunity_id=args.opportunity_id,
            pipeline_stage_id=args.stage_id,
            status=args.status,
            monetary_value=args.monetary_value,
            title=args.title,
            lost_reason_id=getattr(args, "lost_reason_id", None),
            assigned_to=getattr(args, "assigned_to", None),
            custom_fields=cf_val,
        )
        if not args.apply:
            return {"mode": "preview", "plan": o_plan, "writes_sent": 0}
        return apply_opportunity_update_plan(
            client,
            o_plan,
            confirm_location=args.confirm_location,
            confirm_plan=args.confirm_plan,
        )

    delete = args.command == "custom-value-delete"
    plan = make_custom_value_plan(
        client,
        name=args.name,
        value=None if delete else args.value,
        custom_value_id=args.custom_value_id,
        delete=delete,
    )
    if not args.apply:
        return {"mode": "preview", "plan": plan, "writes_sent": 0}
    return apply_custom_value_plan(
        client,
        plan,
        confirm_location=args.confirm_location,
        confirm_plan=args.confirm_plan,
    )


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        result = execute(args)
        result["observed_at"] = datetime.now(timezone.utc).isoformat()
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    except HighLevelError as exc:
        err_payload: dict[str, object] = {"ok": False, "error": str(exc)}
        if getattr(exc, "status_code", None) is not None:
            err_payload["status_code"] = getattr(exc, "status_code")
        if getattr(exc, "error_code", None) is not None:
            err_payload["error_code"] = getattr(exc, "error_code")
        if getattr(exc, "error_kind", None) is not None:
            err_payload["error_kind"] = getattr(exc, "error_kind")
        if hasattr(exc, "location_id") and getattr(exc, "location_id") is not None:
            err_payload["location_id"] = getattr(exc, "location_id")
        if hasattr(exc, "user_id") and getattr(exc, "user_id") is not None:
            err_payload["user_id"] = getattr(exc, "user_id")
        if hasattr(exc, "completed_steps"):
            err_payload["completed_steps"] = list(getattr(exc, "completed_steps") or [])
        print(json.dumps(err_payload), file=sys.stderr)
        return 1
    except (ValueError, TypeError, KeyError):
        print(
            json.dumps({"ok": False, "error": "Unexpected API or input data; inspect state before retrying."}),
            file=sys.stderr,
        )
        return 1
