# Troubleshooting

## 1. Sub-account admin sees `"You do not have permission to perform this operation"` when cloning or editing a Dashboard

- **Cause:** HighLevel's Reporting V2 service enforces per-dashboard RBAC (`GET /reporting/dashboards/{dashboardId}/permissions?locationId={locationId}`) independently of V1/V2 user scopes. Newly provisioned sub-accounts seed the Default Dashboard with only `[{"role": "agency_user", "permission": "full"}, {"role": "account_user", "permission": "read"}]`, omitting `account_admin`. When a sub-account admin (`account_admin`) attempts to clone or edit the default dashboard, `canEditDashboard` evaluates to `false`.
- **Fix:** Run `legends-gohighlevel dashboard-permissions --all-locations` to inspect, then preview and apply `legends-gohighlevel unlock-dashboards --all-locations` (`--apply --confirm-plan <sha256>`). Note that `POST /reporting/dashboards/{id}/permissions` requires the array key `permissionAccess` (passing `permission` returns `HTTP 201` without saving changes).

## 2. Member cannot see a newly provisioned sub-account when logged in with their primary email

- **Cause:** If a member signed in natively using their primary email (`user@domain.com`) while provisioning assigned the new location to their plus-alias (`user+ghl@domain.com`), the primary user record's `roles.locationIds` array is out of sync with the alias record.
- **Fix:** Run `legends-gohighlevel agency-users` or `legends-gohighlevel live-audit` to inspect `alias_pairs`, then run `legends-gohighlevel user-sync-locations --user-id <primaryUserId> --from-user-id <aliasUserId>` and apply with `--apply --confirm-user <primaryUserId> --confirm-plan <sha256>`.

## 3. `HTTP 401`, `HTTP 403`, or missing scopes during `doctor --live` or `subaccount-audit`

- **Cause:**
  - `HTTP 401`: `GHL_PIT` (or `GHL_ACCESS_TOKEN`) is expired, revoked, or malformed (remember PITs should be rotated approximately every 90 days).
  - `HTTP 403 (location_mismatch)`: A Private Integration Token (`pit-...`) is strictly bound to the sub-account where it was issued. If `GHL_LOCATION_ID` points to a different sub-account, HighLevel returns `HTTP 403`.
  - `HTTP 403 (missing_scope)`: The PIT is missing the required `.readonly` or `.write` scope checkbox.
  - `HTTP 403 (WORKFLOW_API_NOT_ENABLED_FOR_LOCATION)`: HighLevel's Workflows API v3 beta is not enabled for that location.
- **Fix:**
  1. Run `legends-gohighlevel subaccount-config` to verify `location_id` and check `env_override` (if shell env vars override your `default_profile`, pass `--profile <name>`).
  2. Run `legends-gohighlevel doctor --live --all-lanes` or `legends-gohighlevel subaccount-audit`. Both degrade per lane and return an exact `missing_scopes` checklist to toggle in **Settings > Private Integrations**.
  3. For Workflows v3 beta 403s, use `contact-workflow-add` / `contact-workflow-remove` on any sub-account, or Agency Owner commands `agency-workflow-xray` and `workflow-bulk-status` (`backend.leadconnectorhq.com`).

## 4. `HTTP 403` on `subaccount-update` or Business Profile step of `subaccount-rebrand` (`locations.write`)

- **Cause:** HighLevel marks `locations.write` (`PUT /locations/{locationId}`) as an **Agency-only** scope. Sub-account Private Integration Tokens (`pit-...`) cannot hold `locations.write`, so `PUT /locations/{locationId}` returns `HTTP 403`.
- **Fix:**
  - `subaccount-rebrand` automatically catches `HTTP 403` on `PUT /locations/{locationId}`, records `business_profile_skipped: true` with `business_profile_skipped_reason`, and continues applying Custom Values, Trigger Links, and Calendars cleanly.
  - Update Business Profile fields manually under **Settings > Business Profile**, or if you are the Agency Owner, run `legends-gohighlevel location-rebrand` / `location-rename` via Track B (`backend.leadconnectorhq.com`).

## 5. `HTTP 400` or `HTTP 422` field validation errors on API v2 writes

- **Cause:** Missing required DTO fields, invalid enum values, inactive calendar (`Calendar is inactive`), or invalid field IDs/dates (for example passing raw non-epoch dates to older tools or invalid `customFields` payloads).
- **Fix:** `legends-gohighlevel` parses provider `400`/`422` JSON validation messages safely, scrubs any secrets (`[REDACTED]`) and reflected emails/phones (`[REDACTED_EMAIL]`, `[REDACTED_PHONE]`), and surfaces the exact failing field message in the error JSON (`status_code`, `error_kind: "validation_error"`). Fix the flagged field and generate a fresh preview before applying.

## 6. Greyed-out `Add Service` button under **Settings > Email Services**

- **Cause:** HighLevel enforces two separate `blockAddSmtp` locks: an agency-level default (`emailIsvSettings.blockAddSmtp`) and a per-location flag (`blockAddSmtp`) stamped onto the sub-account at creation time. Unchecking only the agency checkbox leaves existing sub-accounts locked.
- **Fix:** Run `legends-gohighlevel smtp-audit --company-id COMPANY_ID --location-id LOCATION_ID` and set `blockAddSmtp: false` on both the agency and location endpoints, then verify `GET /email-isv/onload?locationId=LOCATION_ID` returns `"blockAddSmtp": false`.

## 7. Sub-account admin missing Forms, Surveys, Pipelines, or Private Integrations

- **Cause:** Even when V1 `permissions` flags (`funnelsEnabled: true`, `PrivateIntegrationLocationEnabled: true`) are enabled, missing V2 `scopes` (`forms.write`, `surveys.write`, `pipelines.create`, `private-integration-location.readonly`) hide or block those screens. When an Agency Admin worker creates a new sub-account user in the browser, HighLevel's `usersApp` frontend silently strips any V2 scope not held by the creator.
- **Fix:** Run `legends-gohighlevel user-inspect --email <email>` or `legends-gohighlevel scope-audit --role admin --account-type account`, ensure the Agency Admin worker holds all V2 scopes, and update the sub-account admin via `PUT /users/{userId}` with `source: "agency_team"`.

## 8. `HTTP 422` when updating a user via `PUT /users/{userId}`

- **Cause:**
  1. When updating `locationIds`, `companyId`, `type`, `role`, and `locationIds` must be passed at the **top level** of the JSON body (nesting `locationIds` inside `roles` or omitting `companyId` returns `HTTP 422`).
  2. When updating `scopes`, `source` was omitted or set to an invalid value (must be `"agency_team"` or `"location_team"`).
  3. `scopes` included expanded `scopesMap` child strings (such as `quizzes.write`) instead of top-level keys from `GET /users/permissions`.
  4. Both sides of a mutually exclusive V2 scope pair (`workflows.readonly` + `workflows.write`, or `campaigns.readonly` + `campaigns.write`) were included.
- **Fix:** Use `legends-gohighlevel user-sync-locations` for location updates, and use the sanitized `recommended_v2_scopes` and `required_update_source` output from `legends-gohighlevel scope-audit` for scope updates.

## 9. `Insufficient funds to send email` despite positive sub-account wallet balance

- **Cause:** On rebilled LC Email, HighLevel debits the parent agency wallet first and then recharges from the sub-account wallet, or the sub-account is still routing through LC Email instead of its connected Custom SMTP provider.
- **Fix:** Either verify the upstream agency wallet payment method is active, or switch the sub-account's connected Custom SMTP provider (`Brevo`, `SendGrid`, `Mailgun`, `Amazon SES`) to **Active** under **Settings > Email Services > SMTP & Mailgun Services** so outbound email bypasses LC Email billing entirely.

## 10. Write timeout or `--confirm-plan` mismatch

- **Cause:** If a network timeout occurs during `--apply`, the remote HighLevel state may already have changed. If another operator edited the resource between preview and apply, the rebuilt plan hash will differ from `--confirm-plan`.
- **Fix:** Never retry a write blindly. Inspect current remote state first, generate a fresh preview, and confirm the new hash before applying.
