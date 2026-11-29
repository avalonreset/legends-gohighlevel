# CRM, Workflows v3, Agent Studio AI, and Custom Objects operations

Use the CLI for deterministic, PII-lean inspection and preview-first changes against Official HighLevel API v2 and Workflows API v3 (`https://services.leadconnectorhq.com`). Do not enable ambient HighLevel/LeadConnector MCP servers that flood agent context with hundreds of unreviewed tools and raw personal data.

## 1. Zero-friction sub-account onboarding, health audit, and read-only inspection

All read commands output structured JSON with an `observed_at` UTC timestamp, `rate_limits` metadata (including `daily_reset_ms`), and normalized `pagination` metadata on list/search endpoints. Use `--profile <name>` to select any named profile from `~/.config/legends-gohighlevel/config.json`:

```sh
legends-gohighlevel subaccount-profile-set --profile-name client-a --location-id LOCATION_ID --pit @/path/to/pit.txt --set-default --verify
legends-gohighlevel subaccount-profile-test --profile-name client-a --all-lanes
legends-gohighlevel subaccount-config
legends-gohighlevel subaccount-audit
legends-gohighlevel profiles-matrix
legends-gohighlevel location
legends-gohighlevel pipelines
legends-gohighlevel opportunities --status open --limit 20
legends-gohighlevel opportunity-get --opportunity-id OPP_ID
legends-gohighlevel calendars
legends-gohighlevel calendar-slots --calendar-id CALENDAR_ID --start-date 2026-12-01 --end-date 2026-12-03
legends-gohighlevel calendar-events --calendar-id CALENDAR_ID
legends-gohighlevel appointment-get --event-id EVENT_ID
legends-gohighlevel forms --limit 50
legends-gohighlevel form-submissions --form-id FORM_ID --limit 20
legends-gohighlevel surveys --limit 50
legends-gohighlevel survey-submissions --survey-id SURVEY_ID --limit 20
legends-gohighlevel funnels --include-redirects
legends-gohighlevel tags
legends-gohighlevel objects
legends-gohighlevel object-records --object-key custom_objects.vehicles --limit 20
legends-gohighlevel object-record-get --object-key custom_objects.vehicles --record-id RECORD_ID
legends-gohighlevel associations
legends-gohighlevel object-relations --record-id RECORD_ID
legends-gohighlevel custom-values
legends-gohighlevel custom-fields --model contact
```

- **Per-lane graceful degradation:** `subaccount-audit` and `profiles-matrix` never abort if a least-privilege PIT lacks optional scopes (such as `voice-ai-agents.readonly`, `conversation-ai.readonly`, or `funnels/redirect.readonly`). They return `lanes_status`, `degraded: true`, and a deduplicated `missing_scopes` checklist.
- **Calendar slots date normalization:** `calendar-slots` accepts either `YYYY-MM-DD`, full ISO-8601 timestamps, or raw epoch-millisecond integers, interprets date boundaries in `--timezone` when provided (defaulting to UTC), and enforces HighLevel's 31-day maximum window for `GET /calendars/{id}/free-slots`.

## 2. Agent Studio: Voice AI and Conversation AI inspection

Inspect Voice AI agents, PII-lean Voice AI call logs (omitting caller phone numbers and raw transcripts by default), and Conversation AI agents:

```sh
legends-gohighlevel voice-ai-agents
legends-gohighlevel voice-ai-calls --limit 20
legends-gohighlevel conversation-ai-agents
```

Note on `/conversation-ai/agents/search`: HighLevel's Conversation AI search endpoint infers the sub-account from the Private Integration Token (`GHL_PIT`) and rejects `?locationId=...` query parameters with `HTTP 422`. `legends-gohighlevel` handles this automatically.

## 3. Workflows API v2, Workflows API v3 (`Version: v3`), and beta fallback

List workflows via API v2 (`Version: 2021-07-28`), enroll/unenroll contacts on ANY sub-account via v2 (`contacts.write`), or inspect full workflow definitions and logs via Workflows API v3 (`Version: v3`):

```sh
legends-gohighlevel workflows
legends-gohighlevel contact-workflow-add --contact-id CONTACT_ID --workflow-id WORKFLOW_ID
legends-gohighlevel contact-workflow-remove --contact-id CONTACT_ID --workflow-id WORKFLOW_ID
legends-gohighlevel workflow-step-types
legends-gohighlevel workflow-inspect --workflow-id WORKFLOW_ID
legends-gohighlevel workflow-logs --workflow-id WORKFLOW_ID --limit 25
legends-gohighlevel workflow-validate --definition-json '{"name":"Welcome","steps":[]}'
```

**Workflows v3 beta fallback rule:** If HighLevel returns `HTTP 403 WORKFLOW_API_NOT_ENABLED_FOR_LOCATION`, v3 beta is not enabled on that sub-account yet:
1. Use `contact-workflow-add` and `contact-workflow-remove` (`POST/DELETE /contacts/{contactId}/workflow/{workflowId}`) for contact enrollment on any sub-account.
2. If you are also the Agency Owner, use Track B commands `agency-workflow-xray` and `workflow-bulk-status` (`backend.leadconnectorhq.com`), which work on all locations with zero beta gate.

## 4. PII-lean inspection and pagination rules

By default, `contacts`, `contact-get`, `conversations`, `conversation-messages`, `conversation-message-get`, `conversation-email-get`, `voice-ai-calls`, `form-submissions`, and `survey-submissions` omit personal names, email addresses, phone numbers, and message bodies/subjects so agents can inspect counts, tags, and metadata without leaking unnecessary customer PII into context:

```sh
legends-gohighlevel contacts --limit 20
legends-gohighlevel contacts --page 2 --filters-json '[{"field":"tags","operator":"contains","value":"vip"}]'
legends-gohighlevel contact-get --contact-id CONTACT_ID
legends-gohighlevel form-submissions --form-id FORM_ID --start-at 2026-11-01 --end-at 2026-11-29
legends-gohighlevel survey-submissions --survey-id SURVEY_ID --limit 20
legends-gohighlevel conversations --status unread --limit 20
legends-gohighlevel conversation-messages --conversation-id CONVERSATION_ID --last-message-id LAST_MSG_ID
legends-gohighlevel conversation-message-get --message-id MSG_ID
legends-gohighlevel conversation-email-get --email-id EMAIL_ID
```

Pass `--full` ONLY when the task explicitly requires customer PII (contact details, unmasked submission fields, or full message/email body):

```sh
legends-gohighlevel contact-get --contact-id CONTACT_ID --full
legends-gohighlevel conversation-messages --conversation-id CONVERSATION_ID --full
legends-gohighlevel form-submissions --form-id FORM_ID --full
```

**Pagination styles:**
- **Dual-cursor (`startAfter` + `startAfterId`):** `contacts` (GET), `opportunities`.
- **Deep-search (`page` + `filters-json`):** `contacts --page` / `--filters-json` routes automatically to `POST /contacts/search`; `object-records` uses `POST /objects/{key}/records/search`.
- **1-based `page` + `limit`:** `form-submissions`, `survey-submissions`, `voice-ai-calls`.
- **Thread / Date cursors:** `conversations --start-after-date`, `conversation-messages --last-message-id`.

## 5. Preview-first CRM, Pipeline, Calendar, Custom Object, and Commerce mutations

Every write command runs in **preview mode** by default (`writes_sent: 0`). It reads current sub-account state, computes a canonical `sha256` plan hash, and applies ONLY when repeated with `--apply --confirm-location <locationId> --confirm-plan <sha256>`, followed by API readback verification.

### Contacts, Notes, Tasks & Workflows

```sh
# Upsert by email/phone OR update directly by --contact-id (PUT /contacts/{id})
legends-gohighlevel contact-upsert --email "jane@example.com" --first-name "Jane" --company-name "Acme LLC" \
  --custom-fields-json '{"contact.lead_score": "92"}'
legends-gohighlevel contact-upsert --contact-id CONTACT_ID --dnd --assigned-to USER_ID
legends-gohighlevel contact-delete --contact-id CONTACT_ID
legends-gohighlevel contact-tag --contact-id CONTACT_ID --tags "booked-call"
legends-gohighlevel contact-tag --contact-id CONTACT_ID --tags "cold-lead" --remove
legends-gohighlevel contact-workflow-add --contact-id CONTACT_ID --workflow-id WORKFLOW_ID
legends-gohighlevel contact-workflow-remove --contact-id CONTACT_ID --workflow-id WORKFLOW_ID
legends-gohighlevel contact-note --contact-id CONTACT_ID --body "Completed discovery call."
legends-gohighlevel contact-note-delete --contact-id CONTACT_ID --note-id NOTE_ID
legends-gohighlevel contact-task-upsert --contact-id CONTACT_ID --title "Send proposal"
legends-gohighlevel contact-task-delete --contact-id CONTACT_ID --task-id TASK_ID
```

- **Tag replacement warning:** HighLevel's `POST /contacts/upsert` overwrites the full `tags` array on existing contacts. `contact-upsert` emits an explicit preview warning whenever `--tags` is passed; prefer `contact-tag` to add or remove individual tags safely.
- **Custom fields format:** `--custom-fields-json` accepts either a simple JSON object (`{"field_id_or_key": "value"}`) or an array (`[{"id": "...", "field_value": "..."}]`) and normalizes it automatically into GHL's `customFields` schema.

### Opportunities, Appointments & Conversations

```sh
legends-gohighlevel opportunity-create --pipeline-id PIPELINE_ID --contact-id CONTACT_ID --title "Enterprise Deal" --monetary-value 5000
legends-gohighlevel opportunity-upsert --pipeline-id PIPELINE_ID --contact-id CONTACT_ID --title "Enterprise Deal" --stage-id STAGE_ID
legends-gohighlevel opportunity-update --opportunity-id OPP_ID --status lost --lost-reason-id REASON_ID
legends-gohighlevel opportunity-delete --opportunity-id OPP_ID

legends-gohighlevel appointment-create --calendar-id CALENDAR_ID --contact-id CONTACT_ID --start-time "2026-12-01T14:00:00Z" --title "Strategy Call"
legends-gohighlevel appointment-update --event-id EVENT_ID --status confirmed --notes "Confirmed agenda" --to-notify
legends-gohighlevel appointment-delete --event-id EVENT_ID

legends-gohighlevel conversation-update --conversation-id CONVERSATION_ID --unread-count 0 --starred
legends-gohighlevel conversation-send --contact-id CONTACT_ID --type SMS --message "Looking forward to our call!"
```

- **Appointment delete path rule:** Per GoHighLevel OpenAPI, appointment deletion uses `DELETE /calendars/events/{eventId}` (not `/appointments/{eventId}`). `appointment-delete` targets that exact path.
- **Opportunity lost-reason routing:** When `opportunity-update` updates status with `--lost-reason-id` only, it routes cleanly to `PUT /opportunities/{id}/status`.

### Custom Values, Custom Fields, Trigger Links, Custom Objects v2 & Rebranding

```sh
legends-gohighlevel custom-value-upsert --name "Support Email" --value "help@example.com"
legends-gohighlevel custom-value-delete --name "Support Email" --custom-value-id EXACT_ID
legends-gohighlevel custom-field-upsert --name "VAT Number" --data-type TEXT --model contact
legends-gohighlevel trigger-link-upsert --name "Intake Link" --redirect-to "https://newbrand.com/intake"
legends-gohighlevel calendar-update --calendar-id CALENDAR_ID --name "Strategy Call" --active
legends-gohighlevel tag-upsert --name "vip-client"

legends-gohighlevel object-record-upsert --object-key custom_objects.vehicles --properties-json '{"make":"Ford","year":2026}'
legends-gohighlevel object-record-upsert --object-key custom_objects.vehicles --record-id REC_ID --properties-json '{"year":2027}'
legends-gohighlevel object-record-delete --object-key custom_objects.vehicles --record-id REC_ID
legends-gohighlevel object-relation-create --association-id ASSOC_ID --first-record-id CONTACT_ID --second-record-id REC_ID
legends-gohighlevel object-relation-delete --relation-id REL_ID

legends-gohighlevel subaccount-rebrand --name "New Brand LLC" \
  --replace-from "OldBrand,oldbrand.com" --replace-to "NewBrand,newbrand.com" \
  --custom-values-json '{"Support Email": "hello@newbrand.com"}'
```

### Social Planner, Products & Invoices (P2 Preview-First Writes)

```sh
legends-gohighlevel social-post-create --account-ids ACCT_1,ACCT_2 --user-id USER_ID --summary "Launch update" --status draft
legends-gohighlevel social-post-delete --post-id POST_ID

legends-gohighlevel product-upsert --name "Onboarding Retainer" --product-type SERVICE --description "Monthly ops retainer"
legends-gohighlevel product-delete --product-id PROD_ID

legends-gohighlevel invoice-create --invoice-json ./invoice-payload.json
legends-gohighlevel invoice-send --invoice-id INV_ID --user-id USER_ID --action email
legends-gohighlevel invoice-void --invoice-id INV_ID
```

- **Invoice send parameters:** `invoice-send` requires `--user-id` (the sending HighLevel user ID) and accepts `--action` (`email`, `sms`, `sms_and_email`, or `send_manually`; default `email`) plus optional `--from-name` and `--from-email` (`sentFrom`) overrides.
- **Product upsert preservation:** When updating an existing product via `product-upsert --product-id PROD_ID`, omitting `--product-type` or `--available-in-store`/`--unavailable-in-store` preserves the existing product's `productType` and `availableInStore` values.
