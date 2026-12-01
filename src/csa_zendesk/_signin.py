"""The sign-in command, rendered the one way every message prints it (#111, #112).

A bare `csa-zendesk auth login` fails in a terminal: the subdomain and the OAuth
client id reach a running server through its MCP registration's environment, and a
terminal has neither. So every message that tells a person to sign in from a terminal
prints the command with both values as options, filled in from this process's own
settings. Inside a registered server both are set, so the printed command works when
pasted, on any shell: options read the same in zsh, bash and PowerShell, where a
leading `VAR=value` prefix does not.

Nothing is hard-coded, which keeps ADR-009's "there is no default". A value that is
unset, or one that a shell might not pass through untouched, is printed as a named
placeholder, never dropped: a shorter command that fails is the defect this exists to
close. `tests/test_signin.py` fails on any bare `csa-zendesk auth login` string in
`src/` that did not come from here.
"""

from __future__ import annotations

import os
import re

__all__ = [
    "CLIENT_ID_ENV",
    "CLIENT_ID_OPTION",
    "SUBDOMAIN_ENV",
    "SUBDOMAIN_OPTION",
    "is_subdomain",
    "login_command",
]

SUBDOMAIN_ENV = "CSA_ZENDESK_SUBDOMAIN"
CLIENT_ID_ENV = "CSA_ZENDESK_MCP_SERVER_IDENTIFIER"
# Each option is its variable without the `CSA_ZENDESK_` prefix, so either name leads to
# the other.
SUBDOMAIN_OPTION = "--subdomain"
CLIENT_ID_OPTION = "--mcp-server-identifier"

# A Zendesk subdomain is one DNS label. Checked so that a pasted `example.zendesk.com`
# is refused by name instead of becoming `example.zendesk.com.zendesk.com`.
_SUBDOMAIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
# Characters every shell passes through unquoted, starting with a letter or digit so the
# value cannot read as an option. Anything else is printed as a placeholder, because the
# quoting that would carry it differs between shells.
_SHELL_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def is_subdomain(value: str) -> bool:
    """Whether `value` is a bare subdomain: the `example` in example.zendesk.com."""
    return _SUBDOMAIN.fullmatch(value) is not None


def _shown(name: str, placeholder: str) -> str:
    value = os.environ.get(name, "")
    if name == SUBDOMAIN_ENV and not is_subdomain(value):
        # Never print a command that `--subdomain` itself would refuse.
        return placeholder
    return value if _SHELL_SAFE.fullmatch(value) else placeholder


def login_command(*, paste: bool = False, subcommand: str = "login") -> str:
    """`csa-zendesk auth login` with both settings as options, ready to paste.

    `subcommand` renders `whoami` or `logout` the same way, for the CLI's own refusal.
    """
    command = (
        f"csa-zendesk auth {subcommand}"
        f" {SUBDOMAIN_OPTION} {_shown(SUBDOMAIN_ENV, '<subdomain>')}"
        f" {CLIENT_ID_OPTION} {_shown(CLIENT_ID_ENV, '<client-id>')}"
    )
    return f"{command} --paste" if paste else command
