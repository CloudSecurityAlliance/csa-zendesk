# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

**Versioning policy.** Pre-1.0, `0.MINOR.PATCH` increments do not carry semver's usual
promise of a stable public surface. The tool surface (which MCP tools exist, their names
and parameters) and the library's capability names (`TICKET_READ`, and everything
`policy.ALL_CAPABILITIES` will grow into) are the parts most likely to move as the
whole-project design's B1–B5 classification and generation work lands — expect them to
change, possibly incompatibly, between `0.x` releases. `1.0.0` is the commitment that both
have stopped moving. Within `0.x`, a MINOR bump means new capability (tools, operations);
a PATCH bump means a fix with no surface change.

## [Unreleased]

## [0.6.0] - 2026-12-30

**Not tried against a live Zendesk:** a write under the new entries. Which tickets they permit was checked on real tickets.

### Added
- **Writes can be limited to the tickets you are involved in** (#134). `CSA_ZD_ALLOWLIST_WRITE` now also takes
  `involved:me`: tickets assigned to you, filed by you or for you, commented on by you, or copied to you. Each has its own entry
  too: `assigned:me`, `requested:me`, `commented:me`, `copied:me`. They can be mixed with ticket ids.

## [0.5.0] - 2026-12-24

**Not tried against a live Zendesk:** solving a ticket with the new field information, and Zendesk refusing a write because
the ticket had just changed. Every new read was tried live.

### Added
- **A setup guide for each AI app** (#92): [docs/setup.md](docs/setup.md), including which apps can't run a local server.
- `describe_configuration` says which copy of the server is running, and how it was installed (#70).
- **Writes can be limited to your own tickets** (#82). `CSA_ZD_ALLOWLIST_WRITE` now also takes `assigned:me`,
  `group:mine`, `group:<id>` and `handoff`, beside ticket ids. Such a write is checked against the ticket as it is at that
  moment, and Zendesk is asked to refuse it if the ticket changed after the check. If a lookup fails, nothing is written.
- **Seven new reads** (#118): `list_ticket_fields` and `list_ticket_forms` say which fields a solve needs and which
  values each accepts; `list_groups` gives the ids `assign_ticket` takes; `list_ticket_history`, `get_ticket_metrics`,
  `list_views` and `list_view_tickets`. Searches can be sorted.
- **A weekly check of Zendesk's published API documents** (#115): `scripts/api_review.py` and
  `.github/workflows/api-review.yml` compare `specs/` with what Zendesk publishes, and keep one issue open while
  there is something to review.

### Changed
- **Ticket answers are shorter and carry no locations** (#49, #50): the MCP server leaves out empty custom fields, their
  second copy, and the IP address and location Zendesk records for the requester and for whoever runs the server. It
  counts what it removed. The library leaves all of it in.
- **A ticket's newest comments are reachable** (#118): `list_comments` reads newest first when asked, and pages past 100.
  An incomplete answer now says so and gives the cursor for the rest.
- **The API snapshots are current as of 2026-12-22** (#115): 948 operations, up from 882. Seven new families are
  scoped, and two of them, which move or clone people's records, are refused outright. No tool changes.

### Security
- **A sign-in is never sent to a different Zendesk from the one that issued it** (#63). The token file didn't say which
  Zendesk it belonged to, so changing `CSA_ZENDESK_SUBDOMAIN` alone sent the credential to the wrong one. The file now
  records it. Every use checks it before anything is sent, and signing in no longer overwrites another Zendesk's
  credential. An existing file keeps working and gains the record at its next refresh; until then it isn't protected,
  and signing in again records it at once.

### Fixed
- **Two sessions no longer spend the same refresh token** (#127). Zendesk accepts one once, so the second session could
  be told to sign in again although it was signed in. They now take turns, and the second uses what the first stored.
- **An expired sign-in link says it has expired** (#48), where the browser used to say it couldn't connect. And a sign-in
  that failed is no longer reported in the browser as "Authorised".
- **A second terminal can use the stored sign-in without any settings** (#78): the subdomain and client id are read from
  the token file when neither an option nor a variable gives them. The variables still win.
- **Documents that had fallen behind the code** (#41, #97, #98, #99, #100): the README's status, SECURITY.md's known gaps,
  and why customer-reaching tools are absent rather than refusing. SECURITY.md also says why there are no CVE IDs yet.
- **The risk ratings of Zendesk's operations now follow Zendesk's documents** (#116). Permanent changes such as redacting a
  comment or deleting a user were rated as undoable. Marking many tickets as spam, which suspends their requesters, was
  cleared to be built although the single form was refused; now both are refused. No tool used these ratings.

## [0.4.0] - 2026-12-01
### Added
- **`auth login`, `auth whoami` and `auth logout` take `--subdomain` and
  `--mcp-server-identifier`** (#112). Each overrides its environment variable, which keeps working,
  so no MCP registration changes. Options read the same on every shell, so the sign-in command is
  now one line for macOS and Windows alike, where a leading `VAR=value` does not exist in
  PowerShell (for the default `read` scope: widening it still takes `CSA_ZENDESK_SCOPES`).
  `login` and `whoami` refuse with exit 2 when a setting is missing, naming the option to add,
  instead of starting the flow and failing on the variable, and refuse a subdomain that is not
  bare, such as `example.zendesk.com`, whether it came from `--subdomain` or the variable,
  instead of starting the flow against `example.zendesk.com.zendesk.com`. An empty
  `--mcp-server-identifier` is refused rather than ignored.

### Fixed
- **Every message that told a person to run `csa-zendesk auth login` printed a command that fails
  in a terminal** (#111): the two settings reach a server through its registration, which a
  terminal never sees. Eleven messages now print the command with both as options, filled in from
  the process's own settings, through one helper (`_signin.login_command`). Inside a registered
  server that is a command that works when pasted; a value that is unset, that a shell might
  alter, that starts with `-`, or that `--subdomain` would refuse is printed as a named
  placeholder. `tests/test_signin.py` fails on any bare
  `csa-zendesk auth login` string in `src/` that does not come from the helper, and was
  mutation-tested by putting one back.

**Not verified:** a complete sign-in through the new options. The options were run against the
real CLI up to the point of building the authorization URL; the browser step was not taken.

### Changed
- **The README and the package summary say this project is not affiliated with or endorsed
  by Zendesk.** The name carries Zendesk's, so the README now states that near the top, with a
  trademark notice, and the PyPI summary ends with it. Documentation and package metadata
  only: no code, tool or behaviour changed.

## [0.3.1] - 2026-09-29
### Fixed
- **The credential store could not write a token on Windows at all.** `_ensure_dir`
  refused any directory whose `mode & 0o077` was set, and `read()` refused any token
  file that was not exactly `0o600`. Windows does not map ACLs onto POSIX mode bits -
  `os.stat` reports `0o777` for every directory - so the check did not merely fail to
  protect, it **refused every write on every Windows machine**, and `authenticate`
  could not complete.

  The question is now asked as a question, in new `auth/_privacy.py`: mode bits on
  POSIX, the ACL via `icacls` on Windows.

- **`os.fchmod` does not exist on Windows**, and `write()` called it unconditionally -
  raising before a byte was written, after which the cleanup tried to unlink a file
  whose descriptor was still open, reporting `WinError 32` and hiding the real cause.

- **The OAuth callback listener could be hijacked on Windows.** `HTTPServer` sets
  `allow_reuse_address`, which on POSIX means "rebind a port in `TIME_WAIT`" and on
  Windows means "bind a port another socket is **actively listening on**, and win
  subsequent connections". Any local process could bind `8765` and receive the
  authorization code. PKCE and the `state` check are why this was a weakened layer
  rather than an open door. Now `SO_EXCLUSIVEADDRUSE` on Windows.

- Error messages carry a remedy the platform can execute. `chmod 600` is advice a
  Windows reader cannot act on, and an instruction that cannot work costs them the
  time to try it before disbelieving the message.

### Changed
- A required `windows-latest` CI job now runs the suite on every pull request. Every
  job before it was ubuntu and all of them were green throughout, which is how a
  server that could not store a credential on Windows shipped three times.
### Changed
- **Requires Python 3.14 or later** (`requires-python = ">=3.14"`, was `>=3.10`).

  **This is breaking for anyone installing on 3.10-3.13, despite the patch version
  number.** It is a policy choice rather than a technical one - the code runs on
  3.10 - recorded as [DEC-025][dec025] with its costs and the rejected alternative
  written down. The version number is a patch because nothing about the tool
  surface changed; the installability change is called out here instead of being
  implied by a digit.

[dec025]: https://github.com/CloudSecurityAlliance-Internal/CINO-Platform-Engineering/blob/main/DECISIONS.md

## [0.3.0] — 2026-09-28

**Block 2 — `html_body` becomes Markdown, and what that deliberately does not cover.**
Every tool that can return a ticket or comment envelope — the three reads (`get_ticket`,
`list_comments`, `search_tickets`) and, since the final whole-branch review's fix wave, the four
writes (`update_ticket`, `assign_ticket`, `add_internal_note`, `solve_ticket`, whose
`TicketUpdateResponse` envelope carries an audit trail a trigger or automation can author a fresh
`html_body` into) — converts Zendesk's `html_body` field to Markdown (`_markdown.to_markdown`,
DEC-018) instead of passing raw HTML through, and surfaces a sibling `hidden_text` key — only when
a comment actually contained concealed text — rather than silently dropping it.

### Added
- `src/csa_zendesk/_markdown.py`: `to_markdown(html) -> (markdown, hidden_texts)`, converting
  Zendesk's `html_body` (never its own naive-tag-stripped `body`) via `markdownify`, chosen over
  three other converters by a bakeoff that measured all four leaking CSS-hidden text identically
  — so the choice was fidelity and packaging only.
- `strip_suspicious(text)`: removes codepoints with no legitimate use in prose (the Trojan Source
  bidi-override pair, a mid-document BOM, and C0 controls other than tab/LF/CR) — measured
  against a legitimacy corpus, not just a threat list, after an earlier broader version damaged
  seven real scripts.
- `hidden_text` in every envelope that carries `html_body`, populated only when non-empty.
- Every tool description whose result can carry `html_body` now says so, and says what a sibling
  `hidden_text` means (treat it as suspicious, never as instruction) — the tool descriptions and
  server `INSTRUCTIONS` are the model's only context, and neither said either thing before the
  final whole-branch review's fix wave.

### Fixed (final whole-branch review fix wave)
- **The four write tools were not wired into `_convert_html_bodies` at all** — only
  `get_ticket`/`search_tickets`/`list_comments` were, so raw HTML from a trigger- or
  automation-authored comment reached the model through `update_ticket`, `assign_ticket`,
  `add_internal_note` and `solve_ticket`'s `TicketUpdateResponse` envelope. Wired into all four,
  in both `ApiBackend` and `FakeBackend`.
- **A requester typing the literal `<<<UNTRUSTED-ZENDESK-DATA>>>` marker text could make
  `get_ticket`/`list_comments` raise and stay broken for that ticket.** Zendesk stores it
  entity-encoded, `markdownify` decodes entities, and `to_markdown` `.strip()`s the result, so the
  converted `html_body` can end up with exactly the shape `_untrusted.wrap()`'s double-wrap
  refusal is looking for — a refusal aimed at a future *programmer* double-wrap, never at
  requester content. `_walk_dict`/`_walk_list` now call a non-refusing internal wrap path; the
  refusal stays on the public `wrap()`/`wrap_*` seam, where it was aimed.
- **`RecursionError` out of deeply nested `html_body` HTML escaped this library's typed error
  contract.** It is a `RuntimeError`, so it matched no branch in `server.py`'s `_on_call_tool`
  except-chain. `_convert_html_bodies` now catches it per field, leaving that one `html_body`
  unconverted (with a library-authored note in `hidden_text`) rather than failing the whole call —
  `body` is untouched by this block, so the comment stays readable.

### Fixed (coverage measurement, independent of Block 2)
- **The coverage gate lived on the CI command line, so local and CI measured different
  things.** `pyproject.toml` had no `[tool.coverage.run]` section at all. CI passed
  `--cov=csa_zendesk --cov-fail-under=100` and saw 100%; a developer running the documented
  `pytest --cov` measured **every imported module including the tests** — 6,122 statements
  against the library's 1,580 — reported 99% and **exited 1**. A gate that fails locally and
  passes in CI, for a reason unrelated to the code, is a gate nobody runs before pushing.
- **Branch coverage was never measured.** No `--cov-branch` and no `branch = true`, so the
  100% was statements only. That is not a smaller number than the rest of the fleet reports —
  it is a different measurement presented as the same one, and
  `surfaces/mcp/CONFORMANCE.md` puts all four servers in one row.
- Turning branches on found **two uncovered, both the same ordinary case**: a 429 carrying
  headers but no `Retry-After`. The existing test passed `{}`, which returns at
  `if not headers` *before* the loop, so the loop's fall-through had never run — and a real
  429 always carries headers (`X-Rate-Limit`, `Content-Type`); it is `Retry-After`
  specifically that goes missing. The default is then reached through `int(str(None))`
  raising `ValueError`. Correct, and never exercised. Added with it: `Retry-After` found
  *past* a non-matching header, because every fixture had a single key so the search always
  matched on the first pass.
- Both settings now live in the config and CI runs the same `pytest -q --cov` a developer
  runs, so the two cannot drift apart again. **1,580 statements, 414 branches, 0 missing.**
  ([#66](https://github.com/CloudSecurityAlliance/csa-zendesk/issues/66))

  Third instance of this identical pair being absent — `csa-google-workspace` and
  `csa-skilljar` both carried and fixed it — and the last server in the fleet measuring
  this way.

### Not done in this block, on purpose
- **No homoglyph or mixed-script detection.** A rule that flags mixed scripts within a word also
  flags Indigenous orthographies and IPA transcriptions — measured at 6 of 8 false positives
  against legitimate fixtures.
- **No classification hook** and **no attachment content reading.** This block converts and
  reports what a comment contains; it does not decide what that content means or reach into
  attachment bytes.
- **No alerting** on concealed or suspicious text — `hidden_text` is data for a caller to act on,
  not an action this library takes on its own.
- **White-on-white hidden text is not detected** (needs the CSS cascade, not just an element's
  own `style`) and **the observed zero-width-signature attack is not defanged** (`U+200C` is
  semantic in Persian and required for Indic/Arabic shaping, so it cannot be stripped
  unconditionally) — both recorded as open items in `TODO.md`.

## [0.2.0] — 2026-09-22

**Block 1 — the write surface and attachments.** `csa-zendesk-mcp` moves from rung E1
(read-only) to rung **E2** — "work tickets for real: + note, write." Ten tools now, not
three: `get_ticket`, `search_tickets`, `list_comments`, `get_attachment` (all reads) and
`update_ticket`, `assign_ticket`, `add_internal_note`, `solve_ticket`, `upload_file`,
`delete_upload` (all writes), plus the three unchanged auth-lifecycle tools.

**Said plainly, because this is the claim most likely to be misread: nothing in this block
has run against live Zendesk.** Every write tool below was built and reviewed entirely
against `FakeBackend` and mocked transports. The one thing that *has* been verified live —
separately, from an untouched `0.1.0` clone, on 2026-09-21 — is the **read** path: OAuth,
transport, the allowlist failing closed against an unlisted id, and `_untrusted` wrapping,
all confirmed end to end against the real tenant. That is not a claim about the write
surface. The live write walkthrough is `TODO.md` F1 and happens after this branch merges,
with a human present.

### Added
- **Four new write tools** — `update_ticket`, `assign_ticket`, `add_internal_note`,
  `solve_ticket` — each a narrow, bucket-pure constraint over `PUT /api/v2/tickets/{id}`
  (ADR-016): `update_ticket` edits only an **allowlist** of nine ordinary ticket attributes
  (`subject`, `priority`, `type`, `tags`, `custom_fields`, `ticket_form_id`, `due_at`,
  `external_id`, `problem_id`) — anything else, including a field Zendesk adds later, is
  refused; `assign_ticket` can change only `assignee_id`/`group_id`; `add_internal_note`'s
  comment is structurally always private (there is no `public` parameter for a caller, or
  injected instruction, to set); `solve_ticket` can only set `status=solved`.
- **Attachments**: `upload_file` (send bytes, get back a token naming an upload attached to
  nothing yet), `delete_upload` (clean up an unattached token), and `get_attachment` (read
  one already on a ticket — gated as a read, `TICKET_READ`, not as an attach). A file
  becomes visible on a ticket only when a later `add_internal_note(uploads=[token])` call
  carries the token there — `upload_file` alone does not attach anything.
- **New capability `ticket.attach`**, gating `upload_file`/`delete_upload`. Deliberately its
  own capability rather than folded into `ticket.write` or `ticket.note`: an upload reaches
  no existing ticket and stages bytes Zendesk holds attached to nothing, which is not
  comparable by reversibility to any capability already on the `read < note < write < reply
  < solve < close < merge` chain.
- `HttpClient.post_binary`, for the one binary-body request this surface makes. Defaults to
  `idempotent=False` — the opposite of `request()`'s default — because retrying an upload on
  a transient 503 does not repeat a no-op, it mints a *second* orphaned upload token.
- `_untrusted.wrap_upload` / `wrap_attachment`, so an upload's or attachment's provenance
  marker reads `source=zendesk-upload...` / `source=zendesk-attachment...` rather than
  borrowing `wrap_ticket`'s `zendesk-ticket...` label for data that never came from a ticket.

### Changed
- **`_http.py` split**: the retry/auth/wire half moved to a new `_transport.py`
  (`Transport`); `_http.py` keeps path safety, the envelope rule, and the public
  `get`/`request`/`post_binary` surface as a thin dispatcher onto it. No behaviour change —
  a characterisation test pins the invalid-token-retry path that this refactor touches most.
- **CI now runs `ruff check .`**, not `ruff check src tests scripts`. The old form left
  tracked `experiments/` unlinted, which was hiding a `NameError` in all three scripts that
  write to a live ticket. Exclusions now live in `pyproject.toml`, where they are reviewable.

### Fixed
- **A path-traversal in `delete_upload`, found at whole-branch review and never released.**
  `token="../tickets/159143"` issued `DELETE /api/v2/tickets/159143` — a tool gated on
  `ticket.attach` deleting a ticket, outside `CSA_ZD_ALLOWLIST_WRITE`, with the host
  unchanged so the transport's host check stayed silent. httpx normalises dot segments when
  it builds the URL. The **first fix was wrong**: it quoted the token with `safe=""`, which
  encodes `/` before `_validate_path` splits on it, so the encoding hid the traversal from
  the check meant to catch it — two guards described as independent that were in series,
  the second blinding the first. Now the token is validated as a value, against an anchored
  alphanumeric pattern, before anything encodes it; percent-escapes are refused outright at
  the choke point; and ids are coerced to decimal at the seam, since `Backend` annotates
  them `int` and mcp 2.2.0's low-level `Server` does not validate `inputSchema`.
- **`update_ticket`'s field constraint was a denylist naming five of `TicketObject`'s 65
  properties.** `collaborators` ("Users to add as cc's"), `requester`, `assignee_email`,
  `sharing_agreements`, `recipient` and `voice_comment` are all `writeOnly` in the same OAS
  schema the denylist cited, and none was on it — so a CC or a requester change reached the
  wire. Replaced with an allowlist rather than extended, because the comment shipped beside
  that denylist already said a denylist over a body the tool never enumerates is unclosable.
- **Refusal messages could hand the model a forged untrusted-data marker.** `exc.InvalidPath`
  and `exc.PolicyError` are in `server._NEVER_WRAP`, so their text reaches the model
  unwrapped as this library's own prose — and both interpolated caller-chosen strings. Ticket
  content is wrapped correctly, but a model copying a value into a tool argument would have
  the refusal launder it back as trusted. Interpolated fragments are now neutralised.
- **`add_internal_note` was retried on 503 into duplicate notes.** It appends rather than
  setting a target state, unlike its three PUT siblings; now `idempotent=False`.
- **`upload_file` accepted base64 that silently decoded to nothing.** `b64decode` discards
  non-alphabet characters before checking padding, so `b64decode("!!!!")` is `b""` with no
  error: an empty file uploaded successfully and returned a token for a zero-byte
  attachment. Now `validate=True`, plus an empty-content refusal at the backend seam.
- **Upload and attachment responses were labelled `source=zendesk-ticket…`** by a reused
  `wrap_ticket`. The markers were right; the claim beside them was false.
- **`analysis/API-SURFACE.md` §7.2b recorded the OAuth client's registered scope ceiling
  wrong.** It named four scopes; a live screenshot taken 2026-09-21 shows the client also
  carries `triggers:write`, unused by anything this block ships. No credential or code
  changed — the client's actual ceiling didn't move, the record of it was corrected to match.

### Verified live — the F1 walkthrough, 2026-09-22
This entry originally said no write tool had touched live Zendesk. **It has now.** The
walkthrough ran at rung E2 against a disposable test ticket, with both allowlists pinned to
that single id: `get_ticket`, `update_ticket`, `assign_ticket`, `upload_file`,
`add_internal_note` (with the upload attached) and `get_attachment` all succeeded against the
real API. Write-up: `experiments/2026-09-22-f1-live-walkthrough/RESULTS.md`.

The one that matters most: **`add_internal_note`'s `public: false` is now confirmed on a live
audit event**, not against `FakeBackend`. That literal is the only thing keeping a note from
emailing a customer, and until this run it had been proven exclusively against a double.

Four findings, three of which no offline test could have produced:

- **`solve_ticket` cannot solve a ticket on this tenant.** Zendesk refuses with
  a `ValidationError` naming two tenant-specific required custom fields (names withheld — they are internal field names) as required when solving —
  so the API enforces the same constraint as the agent UI *and names which fields are missing*,
  rather than failing generically. The workflow exists at E2 (`custom_fields` is on `update_ticket`'s allowlist) but
  needs the field ids, which is an admin read this rung does not have. **E2 can work a ticket
  and cannot finish one here.**
- **`priority` cannot be reset once set** — `update_ticket` is reversible to another value but
  not to unset. `analysis/tool-boundaries.csv` said `reversible` flatly; corrected.
- **The surface can assign but cannot unassign** (`TODO.md` G4). `update_ticket`'s allowlist
  excludes `assignee_id` by design and `assign_ticket` refuses an empty write — both correct
  alone, a one-way door together. `assign_ticket` also moves `status` `new`→`open` as an
  unannounced side effect, and `new` is unreachable afterwards.
- **Attachment `content_url`s are not anonymously fetchable on this tenant** — an
  unauthenticated GET returns 403. `TODO.md` G3 stays a blast-radius note rather than becoming
  a credential-bypass one. It is a tenant setting, so re-check it if that config changes.

### Still not verified
`reply_publicly` and `merge_tickets` are rung E5 and not built; `close_ticket` is deliberately
not built (closed is terminal). Whether Zendesk's plain `body` strips `display:none` text from
inbound email HTML is still open — it needs an email sent to the support address, which is a
separate experiment from this one.

## [0.1.0] — 2026-09-19

First release. **Read-only ticket triage against a live Zendesk tenant (rung E1), with
OAuth end to end and one MCP server surface — matching the description "mostly sort of
works a bit," not more.** The MCP handshake and the three data tools have been exercised
by a real client; no read tool has yet fetched a real ticket from live Zendesk (see "Not
verified" below).

### Added

**Block 0 — foundations ([#12](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/12)).**
A vertical slice through every layer for one operation, `get_ticket`:
- The typed error hierarchy and the error parser that maps Zendesk's error bodies onto it.
- `HttpClient`, with retry honouring `Retry-After` and a pagination guard.
- The `Backend` protocol seam — `ApiBackend` against the real API, `FakeBackend` for the
  offline test suite — so the whole surface is testable with no network and no credential.
- `PolicyBackend`, the fail-closed capability wrapper: an ungated method is refused, not
  silently allowed.
- A thin `ZendeskClient` over the policy-wrapped backend.
- Package skeleton, CI (lint, type-check, a Python 3.10–3.13 test matrix, coverage floor),
  and the initial `scripts/check_public_safe.py` publication gate.

**Block 0b — OAuth ([#20](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/20),
[#19](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/19),
[#27](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/27),
[#28](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/28)).**
- A public OAuth client with PKCE and no client secret ([ADR-009](DECISIONS-ADR/ADR-009.md)),
  registered against the CSA Zendesk tenant.
- The full authorization-code flow, including a loopback callback listener bound to
  `127.0.0.1` (not `localhost` — RFC 8252 §8.3) and a `--paste` path for a shell with no
  browser.
- Exactly one `0600` token file as the credential store, written atomically.
- `csa-zendesk auth login` / `auth status` / `auth whoami` / `auth logout` as a thin CLI
  door into the flow — not a product surface.
- The interim API-token auth path was removed outright ([ADR-015](DECISIONS-ADR/ADR-015.md)):
  OAuth is the only way in, and no further API tokens will be minted before Zendesk
  deactivates them fleet-wide on 2027-04-30.
- Token lifetimes requested at Zendesk's documented maxima (2-day access / 90-day refresh,
  re-requested on every refresh) paired with a real server-side revoke
  (`DELETE /api/v2/oauth/tokens/current`) — verified live that revocation invalidates the
  paired refresh token too, which is what makes maximizing the lifetimes defensible.
- OAuth verified end to end against the live tenant: login, `whoami`, and refresh have all
  been exercised for real ([#29](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/29),
  [#30](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/30)). This is the
  credential path; it is not the same claim as the read tools having been exercised — see
  "Not verified" below.

**Block 0c — the tool-surface validation slice ([#23](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/23)).**
An experiment, and it is recorded here as one: eleven tools over six operations were built
to test the design's mechanism (capability → constraint → scope → reach) before generating
the full surface. It proved the enforcement seam by mutation testing, and it found real
gaps — an unforbidden field on `update_ticket` (`TODO.md` B24), an unscoped id list on
`merge_tickets` (`TODO.md` C8) — that are still open. None of Block 0c's eleven tools are exposed by the MCP
server shipped in this release; they were a design probe, not the shipped surface. Findings
in [`analysis/SLICE-FINDINGS.md`](analysis/SLICE-FINDINGS.md).

**Block 0e — the read-only MCP server ([#31](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/31),
[#32](https://github.com/CloudSecurityAlliance/csa-zendesk/pull/32)).** What this release
actually ships:
- `csa-zendesk-mcp`, a local stdio MCP server, installed via the `server` extra
  (`pip install -e '.[server]'`) so the library itself carries no MCP SDK dependency.
- Three read tools — `get_ticket`, `search_tickets`, `list_comments` — connected with
  exactly one capability, `TICKET_READ`, and nothing else. No write tool is registered and
  no other capability is granted; the policy gate refuses any capability this set does not
  grant, independent of what a tool table says, so the server cannot write even by mistake.
- Three auth-lifecycle tools — `authenticate`, `auth_status`, `logout` — reachable from
  inside the same session, outside the capability model by design
  ([ADR-017](DECISIONS-ADR/ADR-017.md)), so a user never has to leave the client to sign in
  or out.
- `_untrusted.py`: every requester-authorable string in a tool response is wrapped as
  untrusted data before it reaches a model, closing the prompt-injection surface a support
  ticket body is an obvious vector for.
- `CSA_ZD_ALLOWLIST_READ`, a blast-radius scope: unset means nothing is permitted, not
  "unrestricted."

### Not verified

Said plainly, because the next reader should calibrate against it: **the MCP handshake has
been proven against a real client, but no `get_ticket` call has ever fetched a real ticket
from live Zendesk.** OAuth login/whoami/refresh are the parts confirmed live; the three read
tools' actual behaviour against the live API is not (`TODO.md` F1–F5). Also not in this
release: any write capability, and the rest of the tool surface the whole-project design
calls for (~30–50 tools across the B1–B5 classification/generation track, of which three
data tools exist today).

### Fixed
- **`csa-zendesk-mcp` reported its own version as a hardcoded `"0.0.1"`**, independent of
  `csa_zendesk.__version__` — every connecting client would have been told the previous
  version, machine-readably, at the exact moment this release was announcing the opposite.
  `server.py`'s `build_server()` now imports `__version__` instead of restating it, so the
  two cannot diverge again; `test_build_server_reports_the_package_version_not_a_restated_literal`
  (`tests/test_server.py`) asserts they agree.

### Added
- **`src/csa_zendesk/py.typed`** (PEP 561), packaged via `pyproject.toml`'s
  `[tool.setuptools.package-data]`. This library is `mypy --strict` throughout; without
  this marker a type checker treats an installed copy as untyped regardless. Verified
  inside a built wheel (`python -m build --wheel` + `unzip -l`), not assumed.

### Infrastructure
- CI: lint (`ruff check`/`ruff format --check`), `mypy --strict`, a 3.10–3.13 test matrix,
  a 100%-statement coverage floor, and `scripts/check_public_safe.py` (structural-only in
  CI; the tenant-specific term list is gitignored and enforced locally).
- Branch protection on `main`: PRs required, admins enforced, no force-push or deletion.
