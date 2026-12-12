# WAITING-FOR-004: Access to Zendesk Bridge, to test it

**Status:** Open
**Date identified:** 2026-12-11
**Type:** Access: the offering exists, and this project has not had access to it

## Waiting for

Access that lets this project connect to Zendesk Bridge, Zendesk's own MCP offering, and capture what it exposes.

## Why waiting

[#17](https://github.com/CloudSecurityAlliance/csa-zendesk/issues/17) found that `BUSINESS-CASE.md` characterised
Zendesk's own MCP server without a probe behind it. Zendesk Bridge, [announced](https://support.zendesk.com/hc/en-us/articles/11485591370650-Announcing-Zendesk-Bridge) on 2026-11-10, is how Zendesk now
offers MCP access to external AI agents. It is an early access program, joined from within an account's Admin
Center by accounts that meet its requirements. Zendesk's community page for the program gives its dates as
2026-11-11 to 2027-02-26 (both read 2026-12-11).

This project has not had access to it, and so has not been able to connect to it, capture its tools, or test its
permissions. `BUSINESS-CASE.md` now says so, and reports only Zendesk's own description of the offering. Nothing in
this repository compares this server's coverage or controls with Zendesk Bridge's.

**The cost of waiting is low.** This project's case doesn't rest on that comparison. CSA needs MCP access to
Zendesk now, and this server provides it under CSA's control (`BUSINESS-CASE.md`). The capture would settle a
factual question for the prior-art record. A future comparison would be scoped to the captured connection,
because Zendesk lets administrators choose which tools each agent can use, so a tool missing from one session
may simply be switched off for that agent.

## Trigger

**Any one of these, all observable:**

1. This project gets access to an account with Zendesk Bridge enabled, through the early access program or
   otherwise.
2. Zendesk makes it generally available on a plan this project can test against.

Either one leads to the real trigger for #17's capture: a successful authenticated connection.

**Separately:** if Zendesk publishes its MCP tool list, or another reference precise enough to compare against
(tool names, arguments, annotations), that supports a documentation comparison. It is not a capture, and it gets
its own issue.

## Next action

Once a trigger fires, follow #17's steps:
- capture `initialize`, `tools/list`, `resources/list` and `prompts/list`;
- keep the raw capture private: it is account-specific, and can show which tools an administrator enabled and
  tenant resource names;
- publish only a sanitized summary of the vendor-defined capabilities, with provenance in `specs/PROVENANCE.md`;
- record the findings in `analysis/PRIOR-ART.md` §2, scoped to the connection tested, not as a comparison in
  `BUSINESS-CASE.md`.

## Check back

2027-02-01, before the early access program's published end date of 2027-02-26, or sooner if a trigger fires.
Re-read the program's pages then, because early-access terms change.

## Outcome

Still open.
