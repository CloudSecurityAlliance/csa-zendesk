# Upstream OpenAPI snapshots

Snapshots of someone else's moving target. Zendesk publishes these three documents but **links to none of them**:
all three were found by probing URL shapes. There is no changelog, and `info.version` does not move when the content
does, so the only way to know whether a snapshot is current is to fetch it again and compare.

`scripts/api_review.py` does that, every week in CI and by hand:

```bash
python3 scripts/api_review.py check                    # what changed; changes nothing here
python3 scripts/api_review.py update --reviewed CODE   # re-pin what that report described
```

The snapshots are **pinned deliberately**, and a refresh and everything derived from it go in one change:

1. Generated: `inventory.py`, then `classify_operations.py`.
2. By hand: a bucket for each new family in `analysis/scope-triage.csv` (`triage.py` reports what is missing), the README
   scope table, and the counts in the prose.
3. Checked: `check_counts.py`.

## Current pins

<!-- api-review: generated, do not edit -->
| File | Version | Operations | Schemas | Reviewed (UTC) | Source |
|---|---|---:|---:|---|---|
| `zendesk-support-oas.yaml` | 2.0.0 | 700 | 1031 | 2026-12-23 | https://developer.zendesk.com/zendesk/oas.yaml |
| `zendesk-help-center-oas.yaml` | 2.0.0 | 188 | 99 | 2026-12-23 | https://developer.zendesk.com/help_center/oas.yaml |
| `zendesk-voice-oas.yaml` | 2022-04-04 | 60 | 104 | 2026-12-23 | https://developer.zendesk.com/voice/oas.yaml |

SHA-256 of the exact bytes here:

```
7bea5ecf0a62caf7d6bb67e283de68b1bcfddb701d05d5f567acca7ecc80b99d  zendesk-support-oas.yaml
f972b7aeb423b09f7d8e1671e3db923bc39df018c6a211247fb9752fcff1ac15  zendesk-help-center-oas.yaml
c36170cf328f1b24347ea815e5662269c3a2cd6f77ebf6f6b5ed40efaed3f848  zendesk-voice-oas.yaml
```

SHA-256 ignoring key order, which is the one that shows a real change:

```
3147603114a5426e3de9fa0307e8f5166cbbe80f4961ffb74bef3bc0d51a5d68  zendesk-support-oas.yaml
37cd7c6c8e13cfb1424de028002d75c4a3494c8f84d3810cebfaed2e32f14a8a  zendesk-help-center-oas.yaml
1c1ba2e180b61d4dccdc6fc98074e56f39fa4bb05490a5fde47ec96df3d899ab  zendesk-voice-oas.yaml
```
<!-- /api-review -->

| File | Paths | Operations | Reads (GET) | Mutating |
|---|---:|---:|---:|---:|
| `zendesk-support-oas.yaml` | 490 | 700 | 362 | 338 |
| `zendesk-help-center-oas.yaml` | 126 | 188 | 101 | 87 |
| `zendesk-voice-oas.yaml` | 37 | 60 | 31 | 29 |
| **total** | **653** | **948** | **494** | **454** |

Nearly half the published surface mutates. That is the number the capability policy has to be sized against.

## Drift log

### 2026-12-22: re-pinned, all three documents (#115)

First refresh since 2026-08-30. Support went from 640 to 700 operations, Help Center from 182 to 188, and Talk
stayed at 60. Nothing this server calls was removed or changed in a way that affects it.

- **Removed from the document (5; whether they still answer was not checked):** record search on custom objects (GET and POST), and three field operations under an IT
  asset type, which moved to `/it_asset_management/fields`.
- **New families (7):** Applications, Brand User Migrations, Email Notification Templates, Organization Hierarchy,
  Time Zones, User Separation and WhatsApp Templates. Scoped in
  [`analysis/SCOPING-TRIAGE.md`](../analysis/SCOPING-TRIAGE.md).
- **Most operations now declare the OAuth scopes they accept:** 609 of 700 in Support, 186 of 188 in Help Center and
  9 of 60 in Talk. Nearly all of those no longer list basic authentication. In Support and Talk the rest inherit the
  document's default, which is still basic. The two in Help Center are marked as needing no sign-in. This server is
  already OAuth only.
- **Comments can be sorted:** `GET /tickets/{ticket_id}/comments` documents `sort`.

This includes everything in the September entry below, which was recorded but never pinned.

### 2026-09-16 — re-fetched, all three URLs reachable (HTTP 200), all three drifted

The snapshots are **stale but not wrong**: nothing was removed or renamed, so no
existing inventory row is invalidated. What is missing is new surface.

**`zendesk-support-oas.yaml`** — 1802296 → 1849452 bytes, 640 → 649 operations
(444 → 449 paths). Nine new operations, none removed:

| method | path | note |
|---|---|---|
| GET | `/api/v2/users/{user_id}/suspension` | new Users sub-family: per-channel suspension records |
| POST | `/api/v2/users/{user_id}/suspension` | |
| PUT | `/api/v2/users/{user_id}/suspension` | |
| DELETE | `/api/v2/users/{user_id}/suspension` | |
| GET | `/api/v2/tickets/autocomplete` | subject-prefix ticket search |
| GET | `/api/v2/tickets/{ticket_id}/metric_events` | per-ticket metric events |
| GET | `/api/v2/tickets/{ticket_id}/slas/policy_metrics` | Enterprise plan |
| GET | `/api/v2/tickets/{ticket_id}/group_slas/policy_metrics` | Group SLA Policies — an [ADR-001](../DECISIONS-ADR/ADR-001.md) excluded family |
| PUT | `/api/v2/routing/attributes/{attribute_id}/values/{attribute_value_id}` | Skill Based Routing |

28 schemas added, 0 removed, 11 changed. The changes that alter a contract rather
than prose:

- **`GET /api/v2/search/export` now declares `filter[type]` as `required: true`.**
  This is the cursor-paginated escape from the 1000-result search cap (README
  finding 2), so the generator must not emit it as optional.
- **`TicketContentPin` ids change type `string` → `integer`.** A snapshot-driven
  model would have typed these wrong.
- **`PUT /api/v2/tickets/{ticket_id}/comments/{ticket_comment_id}/redact` gains a
  request body** (`{text: string}`, required). The snapshot describes a redaction
  call with no body at all — it could not have been generated correctly.
- `TicketCreateRequest`, `CustomStatusCreateRequest` and the `POST /tickets` and
  `POST /custom_statuses` bodies gain `required: true`; `CustomStatusCreateInput`
  gains three required properties.
- `POST /api/v2/ticket_content_pins` now wraps its response in a
  `{ticket_content_pin: …}` envelope instead of returning the bare object.
- `CustomRoleConfigurationObject` gains ~20 permission flags (masking, IT asset
  management, deletion schedules, IP bans, group/brand ticket access).
- `CustomObjectRecordFilterExpression` loses its self-recursion in favour of five
  explicit `…Level1`–`Level5` schemas — a nesting depth cap made structural.
- Two new tags, **Facebook Channel** and **Unified Agent Statuses**, with schemas
  (`FacebookPagesResponse`, `UserSeatsResponse`, `TokenRequest`/`TokenResponse`,
  `SkillBasedRoutingAgentSearch*`, `UserEntitlementsFullUpdateRequest`) that **no
  operation references**. Upstream is staging surface it has not published yet.

**`zendesk-help-center-oas.yaml`** — 311383 → 311625 bytes. Operation set,
schema set and every operation body are **byte-identical**. The only change is
auth, and it is broken: two security schemes are added (`bearerAuth`,
`sessionAuth`) and the document-level requirement flips from `basicAuth: []` to
**`oauth2: []` — a scheme that is not defined in `securitySchemes`**. The
published document does not validate. Read it as intent (OAuth is where Zendesk
is going, consistent with the 2027-04-30 API-token retirement) rather than as a
spec to generate from.

**`zendesk-voice-oas.yaml`** — 202564 → 203982 bytes. Operation set and schema
set unchanged; 4 operation bodies changed. All documentation and fixture edits:
three new `phone_number` properties documented in a prose table
(`all_groups_access_enabled`, `auto_accept_enabled`, `auto_accept_time`,
`outbound_calls_group_ids` — prose only, not in any schema), added IVR-route
request examples, and rotated example ids. Nothing here changes a contract.
