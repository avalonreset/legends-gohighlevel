# Authentication and user scopes

## 1. Sub-account API authentication (`GHL_PIT` vs. OAuth 2.0)

Official HighLevel API v2 (`https://services.leadconnectorhq.com`, `Version: 2021-07-28`, `2021-04-15`, and `v3`) supports two authentication models:

| Model | Best for | Lifecycle | Environment variables |
|---|---|---|---|
| **Private Integration Token (PIT)** | Internal agent and CLI automation targeting one or more sub-accounts (`locationId`). Created inside each sub-account under **Settings > Private Integrations**. | Static bearer token (`pit-...`). Does not auto-refresh; rotate approximately every 90 days. Strictly isolated to the issuing sub-account (returns `HTTP 403` on any other location). | `GHL_PIT`, `GHL_LOCATION_ID` (or named profiles in `~/.config/legends-gohighlevel/config.json`) |
| **OAuth 2.0 Bearer Token** | Multi-location Marketplace apps, webhooks, custom providers, and delegated installs. | Access token expires after roughly 24 hours; refresh token lasts up to 1 year and rotates on each refresh. | `GHL_ACCESS_TOKEN`, `GHL_LOCATION_ID` |

Never pass raw token literals on the command line (`argv`), commit them to `.env` files, or paste them into Markdown notes. Save named sub-account profiles using `@file`, `--pit-file`, `--pit-stdin`, or environment variables, and verify immediately:

```sh
legends-gohighlevel subaccount-profile-set --profile-name client-a --location-id LOCATION_ID --pit @/path/to/pit.txt --set-default --verify
legends-gohighlevel subaccount-profile-test --profile-name client-a --all-lanes
legends-gohighlevel doctor --live --all-lanes
```

- `subaccount-config` reports `env_override: true` and an explicit warning when shell environment variables (`GHL_PIT`, `GHL_ACCESS_TOKEN`, `GHL_LOCATION_ID`) override `default_profile`. Pass `--profile <name>` to target a saved profile explicitly.
- `doctor --live` probes the 8 core read lanes (`location`, `contacts`, `pipelines`, `calendars`, `conversations`, `custom_values`, `workflows`, `forms`). Pass `--all-lanes` to probe all 20 sub-account read lanes and output a deduplicated `missing_scopes` checklist.
- **Rate Limits & Shared Daily PIT Counter:** HighLevel enforces `100 requests / 10 seconds` burst per Private Integration per location (`X-RateLimit-Max`, `X-RateLimit-Remaining`, `X-RateLimit-Interval-Milliseconds`) and `200,000 requests / 24 hours` daily (`X-RateLimit-Limit-Daily`, `X-RateLimit-Daily-Remaining`, `X-RateLimit-Daily-Reset` surfaced as `daily_reset_ms`). **All Private Integration tokens on the same location share one daily 200,000-request counter**, whereas OAuth apps each receive an independent daily quota.

## 2. Canonical sub-account command-to-PIT-scope table

Grant only the scopes needed for your workflow in **Settings > Private Integrations**:

| Command(s) | Mode | HTTP Method & Path | Required Read PIT Scope(s) | Required Write PIT Scope(s) |
|---|---|---|---|---|
| `location`, `subaccount-audit` | Read | `GET /locations/{locationId}` | `locations.readonly` | - |
| `subaccount-update` | Write | `PUT /locations/{locationId}` | `locations.readonly` | **`locations.write` (Agency-only!)** |
| `subaccount-rebrand` | Write | `PUT /locations/{loc}` (optional) + Custom Values + Links + Calendars | `locations.readonly`, `locations/customValues.readonly`, `links.readonly`, `calendars.readonly` | `locations/customValues.write`, `links.write`, `calendars.write` (+ Agency `locations.write` if updating Business Profile) |
| `custom-values`, `custom-value-upsert`/`delete` | Read / Write | `GET/POST/PUT/DELETE /locations/{loc}/customValues` | `locations/customValues.readonly` | `locations/customValues.write` |
| `custom-fields`, `custom-field-upsert`/`delete` | Read / Write | `GET/POST/PUT/DELETE /locations/{loc}/customFields` | `locations/customFields.readonly` | `locations/customFields.write` |
| `tags`, `tag-upsert`/`delete` | Read / Write | `GET/POST/DELETE /locations/{loc}/tags` | `locations/tags.readonly` | `locations/tags.write` |
| `subaccount-users` | Read | `GET /users/?locationId={loc}` | `users.readonly` | - |
| `contacts`, `contact-get`, `contact-notes`, `contact-tasks` | Read | `GET /contacts/`, `POST /contacts/search`, `GET /contacts/{id}` | `contacts.readonly` | - |
| `contact-upsert`, `contact-delete`, `contact-tag`, `contact-note`, `contact-note-delete`, `contact-task-upsert`, `contact-task-delete`, `contact-workflow-add`, `contact-workflow-remove` | Write | `POST /contacts/upsert`, `PUT/DELETE /contacts/{id}`, `POST/DELETE /contacts/{id}/tags`, `POST/DELETE /contacts/{id}/notes`, `POST/PUT/DELETE /contacts/{id}/tasks`, `POST/DELETE /contacts/{id}/workflow/{wfId}` | `contacts.readonly` | `contacts.write` |
| `pipelines`, `opportunities`, `opportunity-get` | Read | `GET /opportunities/pipelines`, `GET /opportunities/search`, `GET /opportunities/{id}` | `opportunities.readonly` | - |
| `opportunity-create`, `opportunity-upsert`, `opportunity-update`, `opportunity-delete` | Write | `POST /opportunities/`, `POST /opportunities/upsert`, `PUT /opportunities/{id}`, `PUT /opportunities/{id}/status`, `DELETE /opportunities/{id}` | `opportunities.readonly` | `opportunities.write` |
| `calendars`, `calendar-slots`, `calendar-update` | Read / Write | `GET/PUT /calendars/{id}`, `GET /calendars/{id}/free-slots` | `calendars.readonly` | `calendars.write` |
| `calendar-events`, `appointment-get`, `appointment-create`, `appointment-update`, `appointment-delete` | Read / Write | `GET /calendars/events`, `GET/POST/PUT /calendars/events/appointments`, `DELETE /calendars/events/{eventId}` | `calendars/events.readonly` (+ `calendars.readonly` if auto-picking calendar) | `calendars/events.write` |
| `conversations`, `conversation-update` | Read / Write | `GET /conversations/search`, `GET/PUT /conversations/{id}` | `conversations.readonly` | `conversations.write` |
| `conversation-messages`, `conversation-message-get`, `conversation-email-get`, `conversation-send` | Read / Write | `GET /conversations/{id}/messages`, `GET /conversations/messages/{id}`, `GET /conversations/messages/email/{id}`, `POST /conversations/messages` | `conversations/message.readonly` | `conversations/message.write` |
| `trigger-links`, `trigger-link-upsert`/`delete` | Read / Write | `GET/POST/PUT/DELETE /links/` | `links.readonly` | `links.write` |
| `workflows` | Read | `GET /workflows/` | `workflows.readonly` | - |
| `workflow-step-types`, `workflow-inspect`, `workflow-logs`, `workflow-validate`, `workflow-status` | Read / Write (v3) | `GET/POST/PUT /workflows/*` (`Version: v3`, per-location beta gate) | `workflows.readonly` (+ `workflows.logs`) | `workflows.write` / `workflows.publish` |
| `forms`, `form-submissions` | Read | `GET /forms/`, `GET /forms/submissions` | `forms.readonly` | - |
| `surveys`, `survey-submissions` | Read | `GET /surveys/`, `GET /surveys/submissions` | `surveys.readonly` | - |
| `email-templates` | Read | `GET /emails/builder` | `emails/builder.readonly` | - |
| `funnels` | Read | `GET /funnels/funnel/list`, `GET /funnels/lookup/redirect/list` | `funnels/funnel.readonly` (+ `funnels/redirect.readonly` with `--include-redirects`) | - |
| `medias` | Read | `GET /medias/files` | `medias.readonly` | - |
| `products`, `product-upsert`, `product-delete` | Read / Write | `GET/POST/PUT/DELETE /products/` | `products.readonly` | `products.write` |
| `invoices`, `invoice-create`, `invoice-send`, `invoice-void` | Read / Write | `GET/POST /invoices/`, `POST /invoices/{id}/send`, `POST /invoices/{id}/void` | `invoices.readonly` | `invoices.write` |
| `transactions` | Read | `GET /payments/transactions` | `payments/transactions.readonly` | - |
| `blogs` | Read | `GET /blogs/site/all` | `blogs/list.readonly` | - |
| `objects`, `object-records`, `object-record-get`/`upsert`/`delete` | Read / Write | `GET /objects/`, `POST /objects/{key}/records/search`, `GET/POST/PUT/DELETE /objects/{key}/records` | `objects/schema.readonly`, `objects/record.readonly` | `objects/record.write` |
| `associations`, `object-relations`, `object-relation-create`/`delete` | Read / Write | `GET /associations/`, `GET/POST/DELETE /associations/relations` | `associations.readonly`, `associations/relation.readonly` | `associations/relation.write` |
| `voice-ai-agents`, `voice-ai-calls` | Read | `GET /voice-ai/agents`, `GET /voice-ai/dashboard/call-logs` | `voice-ai-agents.readonly`, `voice-ai-dashboard.readonly` | - |
| `conversation-ai-agents` | Read | `GET /conversation-ai/agents/search` | `conversation-ai.readonly` | - |
| `social-accounts`, `social-posts`, `social-post-create`/`delete`, `x-bridge-sync` | Read / Write | `GET /social-media-posting/{loc}/accounts`, `POST /posts/list`, `POST/DELETE /posts` | `socialplanner/account.readonly`, `socialplanner/post.readonly` | `socialplanner/post.write` |

### Sub-account PIT scopes vs. Agency-only / OAuth-only scopes

Sub-account Private Integration Tokens (`pit-...`) **cannot** grant agency-plane or OAuth-only scopes:
- **`locations.write` (Agency-only):** Required by `PUT /locations/{locationId}` (`subaccount-update` and the Business Profile step of `subaccount-rebrand`). Sub-account PITs receive `HTTP 403`. `subaccount-rebrand` gracefully skips the Business Profile step with a warning and continues updating Custom Values, Trigger Links, and Calendars; edit Business Profile in **Settings > Business Profile** or via Agency Owner command `location-rebrand`.
- **`snapshots.*` (Agency-only):** Snapshot listing, inspection, creation, and pushing require Agency Owner credentials (`backend.leadconnectorhq.com`).
- **`oauth.*`, Marketplace webhooks, and custom conversation/workflow providers (OAuth-only):** Require a registered Marketplace OAuth 2.0 application.

## 3. Dual user permission architecture (V1 `permissions` vs. V2 `scopes`)

Inside HighLevel's user management system, every user record carries **two** parallel permission structures:

1. **Legacy V1 (`permissions` object):** 57 boolean flags (such as `workflowsEnabled`, `funnelsEnabled`, `botService`, `PrivateIntegrationLocationEnabled`, `adPublishingReadOnly`, `assignedDataOnly`).
2. **Granular V2 (`scopes` array / `GET /users/permissions`):** Over 130 sub-account capabilities (`forms.write`, `surveys.write`, `pipelines.create`, `private-integration-location.readonly`, `locations.billing.manage`, `locations.details.manage`, `reputation/gbp.write`, `voice-ai-agents.write`, `text-ai-agents.write`, `askai.write`, `lc.whatsapp.*`).

If a V1 flag is `true` (for example `PrivateIntegrationLocationEnabled: true` or `funnelsEnabled: true`) but the corresponding V2 scope (`private-integration-location.readonly` or `forms.write`) is missing from the user's `scopes` array, the HighLevel UI hides the menu or blocks the user when opening that micro-app.

## 4. The Agency Admin worker scope-inheritance trap

When an **Agency Admin** (as opposed to the single **Agency Owner**) creates a new sub-account user in the HighLevel web UI, HighLevel's `usersApp` frontend runs a client-side filter against the logged-in creator's own `scopes` array:

- Any V2 scope that is not present in the logged-in Agency Admin's `scopes` array (after expanding `.write` to `.readonly`) is marked `disabledForChange = true` and **silently set to `enabled = false`** on the newly created user.
- To prevent an automation or provisioning worker from silently nerfing newly created sub-account admins, ensure the Agency Admin worker account itself holds all 243 V2 scopes, and audit user payloads with:

```sh
legends-gohighlevel scope-audit --role admin --account-type account
```

## 5. Mutually exclusive V2 scopes and `PUT /users/:id` validation

When updating a user's `scopes` array via `PUT /users/{userId}`:

- `source` must be set to `"agency_team"` (or `"location_team"` when called inside location context); passing an arbitrary string such as `"agency"` returns `HTTP 422 ("source must be a valid enum value")`.
- Only top-level keys returned by `GET /users/permissions` may be sent in `scopes` (do not send expanded `scopesMap` children such as `quizzes.write` that appear on raw `GET /users/{id}` responses).
- Two V2 scope pairs are mutually exclusive in the HighLevel UI (`workflows.readonly` vs. `workflows.write`, and `campaigns.readonly` vs. `campaigns.write`). When `.write` is enabled, omit the corresponding `.readonly` key.
