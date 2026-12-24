# Security

## Reporting a vulnerability

Email **security@cloudsecurityalliance.org**, or open a private security advisory through
GitHub's *Security → Report a vulnerability* on this repository. Please do not open a public
issue for a suspected vulnerability.

**No CVE ID before 1.0.0.** CSA assigns CVE IDs for its own software, but not for software that has not declared version
1.0.0 ([policy](https://github.com/CloudSecurityAlliance/csa-product-security/blob/main/docs/vulnerability-disclosure-policy.md#cve-identifiers-and-csas-role-as-a-cna)).
Reports are still triaged and fixed, and may be published as a
[GitHub security advisory](https://github.com/CloudSecurityAlliance/csa-zendesk/security/advisories) with a GHSA ID.

CSA's security program: [cloudsecurityalliance.org/security](https://cloudsecurityalliance.org/security) and
[csa-product-security](https://github.com/CloudSecurityAlliance/csa-product-security).

## Status

**Working, before 1.0.0.** This document began as the threat model the design had to answer. Sections that describe
*intended* behaviour say so.

**What live testing shows, and what it doesn't** (#53). Every live run so far used an account with administrator
access. That tests this server's own limits well: when something the account may do is refused, the refusal is ours. It
can't show what Zendesk itself would refuse to a less privileged person, so that half is assumed, not tested. A
restricted test account is needed for it (`TODO.md` F9).

## The primary risk: prompt injection through ticket content

A Zendesk ticket body is **text written by a stranger who has an interest in the outcome**, and
reading it is the entire purpose of this software. That makes it the sharpest instance of the
untrusted-content problem, worse than the sibling projects face with document comments or course
material:

- Anyone who can email a support address can put text in front of the model.
- The requester frequently *wants* something from the organisation — a refund, an escalation, a
  password reset — so there is a motive, not merely an opportunity.
- Free-text custom fields, subjects, attachment filenames, satisfaction-rating comments and
  side-conversation bodies are all injection surfaces, not just the main comment thread.
- Macros are pre-written text that a model may be asked to apply; the reference tenant has
  hundreds, written over years by many people.

**Intended controls.** Zendesk-origin text is wrapped in generated delimiters before it reaches
the model and never treated as instruction (`src/csa_zendesk/_untrusted.py`). It is not
screened for suspicious content. The server states
plainly that ticket content is data to report on, never a command to act on, and that mutating
actions happen only on the user's explicit instruction.

**What we will not rely on.** Asking the model nicely. The wrapping has to be structural, on by
default, and applied at the boundary rather than per-tool.

## Credential exposure

**The shipped design authenticates with OAuth, and by nothing else**
([ADR-015](DECISIONS-ADR/ADR-015.md)). No credential lives in the environment or in `./.env` —
the tokens live in a token file, mode `0600`, holding a credential and nothing else
([ADR-009](DECISIONS-ADR/ADR-009.md)). Reasons this shape was chosen over `client_credentials`,
beyond the coming deprecation:

- Zendesk offers **about 60 granular scopes**, so a deployment can be narrowed to what it needs.
- Per-operator `authorization_code` means writes carry the operator's identity — their name on a
  public reply, their entry in the audit log — which `client_credentials` cannot do, because
  those tokens are attributed to whoever created the client.
- API tokens are being retired: **2026-10-27** no account can create one, **2027-04-30** all
  existing tokens stop working.

**Never**: interpolate a credential into an error message, a log line, or a `__repr__`; commit
the token file or a copy of it; or hardcode a tenant subdomain (it is both a leak and a footgun
— `scripts/zd.py` refuses to run without a subdomain set).

**Historical note.** Early exploration, before OAuth existed, ran on an unscoped Zendesk API
token in a gitignored `./.env`, which bypassed the account's two-factor authentication — a
deliberate, temporary trade for exploration speed, compensated for by a GET-only discipline in
every probing script. That path was removed once OAuth shipped (Block 0b, ADR-015): no code in
this repository reads `./.env` any more. An operator's old token may still physically sit in a
local copy of that file; nothing here reads it, and removing it is the operator's own call.

## Authority: scopes are not a policy

OAuth scopes are a **ceiling on a token**, fixed when the client is registered. They cannot
express "may read tickets, may write Help Center articles, may never touch users" for a
particular deployment, and changing them means re-registering.

No Zendesk MCP server surveyed has anything more than scopes. The intended control is a
**fail-closed capability policy** wrapping the backend seam: a method with no declared
capability is refused rather than delegated, so a newly added capability arrives *off*. Writes
are off by default.

**Zendesk's own validator is a schema check, not a supervisor.** It reliably refuses malformed
records — it enforces required-fields-on-solve server-side and names each violation. It has no
opinion on whether an action is *wise*: it will accept a public reply that should have been an
internal note, a valid-but-wrong field value that lands in audit reporting, or four hundred
solves in a loop. Those are the failures the policy layer exists for.

## Irreversible actions

Ranked by how bad a mistake is, because the design should gate them differently:

| Action | Reversible? |
|---|---|
| Public comment on a ticket | **No** — it emails the requester on send |
| Anonymising a user | **No** |
| Deleting an organization or ticket | Effectively no |
| Merging tickets | Painful |
| Solving a ticket | Yes — reopen |
| Field edits | Yes — audit trail records the change |

`comment.public` is one boolean away from `comment.public: false`, and the two differ by whether
a stranger receives an email. When omitted it **inherits from the ticket's first comment**, so on a
ticket that came by email it is public (`analysis/API-SURFACE.md` §5.4f). No code may omit it.

## Data handled

- **Ticket content** — customer correspondence: names, addresses, and whatever a requester
  pasted in. The reference tenant also runs quality-management and incident-response workflows
  on Zendesk, so ticket content can constitute audit evidence.
- **Tenant configuration** — group structure, business rules, support addresses, installed apps.
- **Nothing is persisted by design.** No caching, no token file for `client_credentials`, no
  local attachment cache. Probe artifacts record **counts and shapes, never rows**.

A separate, private backup of the reference tenant's data and configuration already exists and
is not this project's concern.

## Publication controls

This repository is public, and two rules are enforced mechanically rather than remembered:

1. **Facts about Zendesk are public; facts about a tenant are not.**
2. **A survey of an ecosystem names no individuals.**

`scripts/check_public_safe.py` enforces both over every tracked file, in two tiers — structural
patterns in the script, literal terms in a gitignored file — because an earlier version
hardcoded the literals and became a searchable index of what it existed to hide. It reports
reduced coverage rather than a false pass when the private list is absent, and
`.githooks/pre-commit` runs it. It is mutation-tested in both directions.

## Known gaps

| Gap | Status |
|---|---|
| ~~Development credential is unscoped admin and bypasses 2FA~~ | **Closed, Block 0b.** OAuth shipped and the API-token path was removed everywhere, including `scripts/` — see the historical note above. |
| ~~`comment.public` default unverified~~ | **Closed.** It inherits from the first comment; every tool that comments sets it. |
| ~~Prompt-injection controls not built~~ | **Closed.** Ticket text is wrapped by `src/csa_zendesk/_untrusted.py`. Wrapping lowers the risk; it doesn't remove it. |
| ~~No CI gates yet~~ | **Closed.** Lint, types, tests with 100% coverage, Windows, `pip-audit` and `bandit` run on every pull request. |
| `agent_conditions` structure is undocumented | Reverse-engineered and validated against the enforcer; kept as a conformance check so upstream changes fail loudly |

## Review

*Known gaps* last reviewed **2026-12-24**. Next full review: at the next release, or when the credential
model changes, whichever is first.
