# Release readiness

Release: `legends-gohighlevel` 0.3.8. Release date: 2026-11-28.

Status: `0.3.8` verified across offline unit tests (`tests/test_gohighlevel.py` and `tests/test_social_x_bridge.py`), clean-environment wheel/sdist installation, `legends-empire` knowledge-pack attachment (preview, apply, repeat noop, and conflict refusal), pure-API Account/Admin `user-create` and blank sub-account `location-provision` pipelines, rebilling hold exclusion guards (`excluded_rebilling_location_ids`, safe `--all-locations` default, and dual-store `saas-hold-release`), machine-readable `routes.json` discovery, live GoHighLevel API v2 and v3 sub-account read/write verification, and live 5-layer agency governance (`ok: true`, `issue_count: 0`).

| Gate | State |
|---|---|
| Product package (`legends-gohighlevel`) and portable Python 3.11+ CLI | Completed (`0.3.8`) |
| Pure-API provisioning (`user-create`, `location-provision`), rebilling hold exclusion guards, safe `--all-locations` default, `saas-hold-release`, and `routes.json` | Completed (`0.3.8`) |
| Official-source knowledge vault, `legends.knowledge-pack/v1` pack, and Empire templates | Completed and verified through `legends-empire` (preview, apply, repeat noop, and conflict refusal) |
| Attribution and MIT license | Completed |
| House banner and social image | Rendered and visually inspected |
| Offline behavior & security tests | Passed 31 unit tests on Windows and POSIX (`test_gohighlevel.py` and `test_social_x_bridge.py`), release hygiene checks, and Windows 11 Defender / EDR guardrails |
| Clean wheel and source installation | Passed isolated wheel and source-distribution installs with offline doctor and installed resource smoke (`AGENT-RECIPE.md`, `pack.json`, `routes.json`); archive contents checked |
| Router recipe and isolated catalog integration | Passed real manager installation/probes against a local archive fixture; intent routing, legacy `legends-gohighlevel-kit` compatibility, and handoff verified |
| Live API v2 & v3 read and disposable write canaries | Passed `subaccount-audit` across live sub-accounts, 20-lane API v2/v3 read smoke, and disposable `custom-value`, `tag`, and `contact` create/update/readback/cleanup round trips |
| Live 5-layer agency backend governance | Passed 5-layer `live-audit` (`location-unnerf`, `user-unnerf`, `user-sync-locations`, `unlock-dashboards`, `smtp-unlock`, `rebilling-sync`) with `issue_count: 0` |
| Linux/macOS/Windows hosted CI | Configured in `.github/workflows/checks.yml` across `ubuntu-latest`, `windows-latest`, and `macos-latest` (`3.11`, `3.13`) |

The wheel installs the CLI along with packaged resources (`docs/AGENT-RECIPE.md`, `knowledge/gohighlevel/pack.json`, `routes.json`). The source distribution includes the knowledge vault (`wiki/` and `knowledge/gohighlevel/pack.json`), agent recipe, route catalog, governance calculators, and presentation files. No private tokens, customer PII, or predecessor host paths are included.
