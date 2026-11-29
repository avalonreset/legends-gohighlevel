# Release readiness

Release: `legends-gohighlevel` 0.4.0. Release date: 2026-11-29.

Status: `0.4.0` ("Zero-Friction Sub-Account + Agency Elite Upgrade") verified across offline unit tests (`tests/test_gohighlevel.py` and `tests/test_social_x_bridge.py`), release hygiene checks (`scripts/check_release.py`), clean-environment wheel/sdist installation (`scripts/smoke_installed_resources.py`), `legends-empire` knowledge-pack integrity, dual-track `docs/AGENT-RECIPE.md`, full P0/P1/P2 sub-account CRUD with PII-lean defaults and SHA-256 readback verification, graceful per-lane `subaccount-audit` and `profiles-matrix` degradation, `locations.write` agency-only 403 fallback on `subaccount-rebrand`, machine-readable `routes.json` CLI command parity, and live 5-layer agency governance (`ok: true`, `issue_count: 0`).

| Gate | State |
|---|---|
| Product package (`legends-gohighlevel`) and portable Python 3.11+ CLI | Completed (`0.4.0`) |
| Zero-friction sub-account Track A CRUD (contacts, workflows, opportunities, appointments, form/survey submissions, conversations, Custom Objects v2, associations, social planner, products, invoices), per-lane audit degradation, and actionable 403/422 error diagnostics | Completed (`0.4.0`) |
| Pure-API agency Track B provisioning (`user-create`, `location-provision`), 5-layer un-nerf, rebilling hold exclusion guards, `saas-hold-release`, Snapshots V2 batch cloning, workflow X-ray, and `routes.json` parity | Completed (`0.4.0`) |
| Official-source knowledge vault, `legends.knowledge-pack/v1` pack, and Empire templates | Completed and verified (exact `wiki/` -> `knowledge/gohighlevel/vault/` parity and SHA-256 checksums) |
| Attribution and MIT license | Completed |
| House banner and social image | Rendered and visually inspected |
| Offline behavior & security tests | Passed 57 unit tests on Windows and POSIX (`test_gohighlevel.py` and `test_social_x_bridge.py`), release hygiene checks, and Windows 11 Defender / EDR guardrails |
| Clean wheel and source installation | Passed isolated wheel and source-distribution installs with offline doctor and installed resource smoke (`AGENT-RECIPE.md`, `pack.json`, `routes.json`) |
| Router recipe and isolated catalog integration | Passed real manager installation/probes against a local archive fixture; intent routing, legacy `legends-gohighlevel-kit` compatibility, and handoff verified |
| Linux/macOS/Windows hosted CI | Configured in `.github/workflows/checks.yml` across `ubuntu-latest`, `windows-latest`, and `macos-latest` (`3.11`, `3.13`) |

The wheel installs the CLI along with packaged resources (`docs/AGENT-RECIPE.md`, `knowledge/gohighlevel/pack.json`, `routes.json`). The source distribution includes the knowledge vault (`wiki/` and `knowledge/gohighlevel/pack.json`), agent recipe, route catalog, governance calculators, and presentation files. No private tokens, customer PII, or predecessor host paths are included.
