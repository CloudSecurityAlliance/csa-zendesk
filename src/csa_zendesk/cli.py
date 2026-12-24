"""The `csa-zendesk` command line: a door into OAuth, nothing more.

Every `NotAuthorised`/`TokenFileError`/etc. message across `auth/*` already tells
an operator to "run `csa-zendesk auth login`" - this module is what makes that
command exist. Four subcommands, on purpose, matching ADR-009's shape plus the
revoke path E15 originally called out as missing:

  `auth login`   run the OAuth flow once, persist the result
  `auth whoami`  identity the *stored* credential resolves to, live
  `auth status`  what is on disk right now, without asking Zendesk
  `auth logout`  revoke the stored token server-side, then clear the local file

**Output channel, decided deliberately and applied consistently:** this module
lives inside the package, so the same stdout prohibition AGENTS.md states for
the library applies here too - a stray byte on stdout under stdio MCP corrupts
the JSON-RPC channel, and `tests/test_public_api.py`'s import-time guard walks
every module in the package looking for exactly that. All prompts, narration
and error text go to **stderr**, with one considered exception: `whoami` and
`status` print their *result* - the thing a caller asked for, the kind of
output a script might reasonably pipe or grep - to **stdout**. `login` never
does this, even on success, because its output is a person confirming who they
just authorised, not a value someone captures; the credential itself never
reaches either stream. See Task 9's fix report for the reasoning in full.

On a successful login, `_cmd_login` also prints the ready-to-paste `claude mcp
add` command that registers the server under the name `csa-zendesk`
(`_print_mcp_install_command`) - the README's stanza with every placeholder
filled in from the environment `login` just used. The registration name is
`csa-zendesk`, not `csa-zendesk-mcp`: it is what prefixes every tool a model
sees (`mcp__csa-zendesk__get_ticket`), and it lives in a different namespace
from the console script, which stays `csa-zendesk-mcp` because it must share
`PATH` with this CLI's own `csa-zendesk`. That stays on **stderr** too: it is
narration telling the operator what to do next, of a piece with "Logged in
as ..." above it, not a value a script would parse - see the fix report this
module's docstring already points to for that same distinction applied to
`whoami`/`status`.

Every failure - the five Task 7 distinguishes (not configured, browser never
returned, state mismatch, scope refused, grant refused) and the two this
module adds (no token file, corrupt/wrongly-permissioned token file) - is a
`ZendeskError` subclass with an already-legible message. `main` catches that
one base class at the single dispatch point and prints the message, never a
traceback; an exception outside that hierarchy is a bug and is allowed to
surface as one.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from . import _signin, auth
from . import exceptions as exc

__all__ = ["main"]


def _unit(n: int, name: str) -> str:
    return f"{n} {name}{'s' if n != 1 else ''}"


def _human_duration(seconds: float) -> str:
    """`23 minutes`, not `1379.4` - `status`'s whole reason to exist is to be
    read by a person deciding whether to re-authorise.

    Reports the largest applicable unit, plus the next unit down when its
    remainder is non-zero - never more than two. Truncating straight to the
    largest unit (the previous behaviour) reads as a fault once lifetimes are
    measured in days rather than minutes: a token with 47.99 hours left is
    genuinely fresh, but `hours // 24` alone reports "1 day", suggesting half
    its life is already gone. `2 days`, not `2 days 0 hours`, when the
    remainder actually is zero - the single-unit form stays for the exact
    case a freshly-issued token at `_flow.MAX_ACCESS_TOKEN_LIFETIME_SECONDS`
    produces.
    """
    total = int(seconds)
    days, rem = divmod(total, 86_400)
    hours, rem = divmod(rem, 3_600)
    minutes, secs = divmod(rem, 60)

    if days:
        return _unit(days, "day") if hours == 0 else f"{_unit(days, 'day')} {_unit(hours, 'hour')}"
    if hours:
        return _unit(hours, "hour") if minutes == 0 else f"{_unit(hours, 'hour')} {_unit(minutes, 'minute')}"
    if minutes:
        return _unit(minutes, "minute") if secs == 0 else f"{_unit(minutes, 'minute')} {_unit(secs, 'second')}"
    return _unit(secs, "second")


def _human_expiry(expires_at: float, *, now: float | None = None) -> str:
    remaining = expires_at - (now if now is not None else time.time())
    if remaining <= 0:
        return f"expired {_human_duration(-remaining)} ago"
    return f"expires in {_human_duration(remaining)}"


def _print_mcp_install_command() -> None:
    """After a successful login, print the exact `claude mcp add` command that
    registers the server as `csa-zendesk` - the README's stanza with every
    placeholder already filled in. The README can only show placeholders;
    this command knows the real values, because `login` just used them.

    `csa-zendesk` is the *registration name* (the argument to `claude mcp
    add`, and the key a `claude_desktop_config.json` stanza would use) - not
    the executable. It is a separate namespace from the console script: it
    only has to be unique among the user's other MCP servers (this fleet's
    other servers are `csa-google-workspace`, `csa-skilljar`, `customer360`,
    `firecrawl` - none carries an `-mcp` suffix), and it is what prefixes
    every tool name the model sees (`mcp__csa-zendesk__get_ticket`, not the
    doubled-up `mcp__csa-zendesk-mcp__get_ticket`). The executable this name
    points at is still `csa-zendesk-mcp`, unchanged below.

    The entry point is derived, never guessed: `Path(sys.executable).parent /
    "csa-zendesk-mcp"` sits beside whatever interpreter is running THIS
    process, which is correct for a venv, a `pipx` install and a system
    install alike. It is also checked before being named - `csa-zendesk-mcp`
    only exists when the `server` extra is installed (the library does not
    depend on `mcp`), and a confidently-wrong path is worse than no path: the
    failure would otherwise surface later as Claude Code failing to start a
    server, not as a missing install step.

    Both values that go in the command are non-secret - `CSA_ZENDESK_SUBDOMAIN`
    is the tenant name already visible in the Zendesk URL, and
    `CSA_ZENDESK_MCP_SERVER_IDENTIFIER` is a public OAuth client id. Neither
    the access nor the refresh token is ever read here, let alone printed.
    """
    # shutil.which, not `/ "csa-zendesk-mcp"` and `.exists()`. The console script is
    # `csa-zendesk-mcp` on POSIX and `csa-zendesk-mcp.exe` on Windows, and which() honours
    # PATHEXT, so it finds either and returns the name that is actually there.
    #
    # That matters twice, and the second only becomes visible once the first is fixed: the
    # existence check below, AND the path printed in the `claude mcp add` command further down,
    # where a suffix-less absolute path would not resolve on Windows. Testing for one name and
    # printing another would have traded a false warning for a broken command (#80).
    scripts_dir = Path(sys.executable).parent
    found = shutil.which("csa-zendesk-mcp", path=str(scripts_dir))
    if found is None:
        print(  # noqa: T201 - stderr, not stdout
            "\nThe 'server' extra is not installed, so csa-zendesk-mcp is not sitting "
            f"beside this interpreter ({scripts_dir}). Install it, then re-run "
            f"`{_signin.login_command()}` to get the ready-to-paste registration command:\n"
            "    uv tool install --python 3.14 'csa-zendesk[server]'\n"
            "  (or, in a development checkout, `pip install -e '.[server]'`)",
            file=sys.stderr,
        )
        return
    # .resolve(), because which() returns the name with PATHEXT's casing rather than the
    # file's. PATHEXT is conventionally uppercase, so which() hands back `csa-zendesk-mcp.EXE`
    # while the file on disk is `.exe`. Both resolve - Windows paths are case-insensitive - but
    # the printed command is read by a person, and `.EXE` in it looks like a mistake.
    entry_point = Path(found).resolve()
    subdomain = os.environ.get("CSA_ZENDESK_SUBDOMAIN", "")
    client_id = os.environ.get("CSA_ZENDESK_MCP_SERVER_IDENTIFIER", "")
    print(  # noqa: T201 - stderr, not stdout
        "\nCSA_ZD_ALLOWLIST_READ is not optional below - unset never means "
        "unrestricted, it means nothing is permitted, so a server registered "
        "without it would refuse every get_ticket. '*' allows the whole queue; "
        "narrow it to a comma-separated list of ticket ids to scope this install "
        "instead.\n"
        "\n"
        "-s user registers the server for every session, not just the current "
        "project directory - without it (the default, 'local' scope), running this "
        "from inside a git worktree binds the server to the worktree's parent "
        "repository instead of the path you're actually in, so it silently would "
        "not appear in this session.\n"
        "\n"
        "Register the MCP server with Claude Code:\n"
        "\n"
        "claude mcp add csa-zendesk -s user \\\n"
        f"  -e CSA_ZENDESK_SUBDOMAIN={subdomain} \\\n"
        f"  -e CSA_ZENDESK_MCP_SERVER_IDENTIFIER={client_id} \\\n"
        "  -e CSA_ZD_ALLOWLIST_READ='*' \\\n"
        f"  -- {entry_point}",
        file=sys.stderr,
    )


def _cmd_login(args: argparse.Namespace) -> int:
    """Run the flow, then confirm identity - "logged in" should mean Zendesk
    recognises the credential, not merely that a token was written to disk."""
    scopes = tuple(os.environ.get("CSA_ZENDESK_SCOPES", "read").split())
    tokens = auth.login(scopes=scopes, open_browser=not args.no_browser, paste=args.paste)
    try:
        identity = auth.whoami()
    except auth.NotAuthenticated as e:
        print(  # noqa: T201 - stderr, not stdout
            f"token written (granted scope: {tokens.scope}), but the identity check just after login failed: {e}",
            file=sys.stderr,
        )
        return 1
    name = identity.get("name") or identity.get("email") or "(unnamed account)"
    print(f"Logged in as {name}. Granted scope: {tokens.scope}", file=sys.stderr)  # noqa: T201 - stderr, not stdout
    _print_mcp_install_command()
    return 0


def _cmd_whoami(args: argparse.Namespace) -> int:
    """The identity, on stdout - this is the command's one job and answer."""
    identity = auth.whoami()
    for key in ("id", "name", "email", "role"):
        if key in identity:
            # Deliberate stdout, not a stray write: this module is never imported
            # by an embedder's stdio MCP process (it is reached only through the
            # console-script entry point, a separate process invocation), and
            # `whoami`'s whole job is to answer a question a script might pipe.
            print(f"{key}: {identity[key]}")  # noqa: T201 - deliberate stdout, see module docstring
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    """What is on disk, without a network call. Never the token itself."""
    path = auth.token_path()
    tokens = auth.read()
    if tokens is None:
        print(f"no token file at {path}", file=sys.stderr)  # noqa: T201 - stderr, not stdout
        print(f"run `{_signin.login_command()}`", file=sys.stderr)  # noqa: T201 - stderr, not stdout
        return 1
    print(f"token file: {path}")  # noqa: T201 - deliberate stdout, see module docstring
    print(_human_expiry(tokens.expires_at))  # noqa: T201 - deliberate stdout, see module docstring
    if tokens.subdomain:
        print(f"zendesk: {tokens.subdomain}.zendesk.com")  # noqa: T201 - deliberate stdout, see module docstring
    print(f"scope: {tokens.scope}")  # noqa: T201 - deliberate stdout, see module docstring
    return 0


def _cmd_logout(args: argparse.Namespace) -> int:
    """Revoke the stored access token server-side, then clear the local
    file - in that order. If revocation fails for a reason other than the
    token already being dead, the local file is left in place on purpose: it
    is the one thing that could still revoke a possibly-live credential.

    Revoking the access token this way also invalidates its paired refresh
    token - **not stated** by Zendesk's API spec, but confirmed 2026-09-19
    against the live tenant: see `auth.revoke`'s docstring and TODO.md E20.
    """
    try:
        outcome = auth.logout()
    except (auth.RevokeError, exc.ApiError) as e:
        print(  # noqa: T201 - stderr, not stdout
            f"{e} The local token file was left in place - the credential may still be "
            f"live. Retry this command, or revoke it by hand in Zendesk Admin Center "
            f"(Apps and integrations › APIs › OAuth clients).",
            file=sys.stderr,
        )
        return 1
    if outcome == "no-token":
        print("no token file - already logged out.", file=sys.stderr)  # noqa: T201 - stderr, not stdout
        return 0
    if outcome == "already-invalid":
        print(  # noqa: T201 - stderr, not stdout
            "the stored token was already invalid or expired; local file cleared anyway.",
            file=sys.stderr,
        )
        return 0
    print(  # noqa: T201 - stderr, not stdout
        "logged out: the token was revoked server-side and the local file cleared.",
        file=sys.stderr,
    )
    return 0


def _subdomain(value: str) -> str:
    """argparse `type=` for `--subdomain`: a bare subdomain, or a refusal that says why."""
    if not _signin.is_subdomain(value):
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a bare subdomain. Give only the 'example' in example.zendesk.com."
        )
    return value


def _identifier(value: str) -> str:
    """argparse `type=` for `--mcp-server-identifier`: refuse an empty value rather than
    fall back to the variable without saying so."""
    if not value:
        raise argparse.ArgumentTypeError("is empty. Give the OAuth client's identifier.")
    return value


def _tenant_options() -> argparse.ArgumentParser:
    """`--subdomain` and `--mcp-server-identifier`, shared by every subcommand that talks
    to Zendesk (#112).

    Each one overrides its environment variable. The variables still work, which is how
    an MCP registration passes them. The options exist because a terminal has no
    registration: a person typing the command is given values, not variables, and
    options read the same on every shell, where a leading `VAR=value` does not exist in
    PowerShell.
    """
    options = argparse.ArgumentParser(add_help=False)
    options.add_argument(
        _signin.SUBDOMAIN_OPTION,
        type=_subdomain,
        metavar="SUBDOMAIN",
        help=f"the 'example' in example.zendesk.com; overrides {_signin.SUBDOMAIN_ENV}",
    )
    options.add_argument(
        _signin.CLIENT_ID_OPTION,
        type=_identifier,
        metavar="CLIENT_ID",
        help=f"the OAuth client's identifier (not a secret); overrides {_signin.CLIENT_ID_ENV}",
    )
    return options


def _apply_tenant_options(args: argparse.Namespace) -> None:
    """Put the options where the library reads its settings: the environment.

    One place for both, so `auth.login`, `auth.whoami`, `auth.logout`, the token
    refresh and the registration command printed after a login all see the same
    values, and nothing below this module needs to know options exist.
    """
    for env, value in (
        (_signin.SUBDOMAIN_ENV, getattr(args, "subdomain", None)),
        (_signin.CLIENT_ID_ENV, getattr(args, "mcp_server_identifier", None)),
    ):
        if value is not None:
            os.environ[env] = value
    # What neither an option nor a variable gave, the stored credential may know (#78).
    for env, value in zip((_signin.SUBDOMAIN_ENV, _signin.CLIENT_ID_ENV), auth.settings(), strict=True):
        if value:
            os.environ[env] = value


def _missing_tenant(command: str) -> str | None:
    """The refusal, naming the option, when neither it nor its variable gives a value
    this subcommand needs; `None` when nothing is missing.

    The library's own refusal names only the variable, which is right inside a server
    and wrong at a terminal, where the variable is the confusing route (#112).
    """
    missing = [
        f"{option} {placeholder} ({meaning})"
        for option, env, placeholder, meaning in (
            (_signin.SUBDOMAIN_OPTION, _signin.SUBDOMAIN_ENV, "<subdomain>", "the 'example' in example.zendesk.com"),
            (_signin.CLIENT_ID_OPTION, _signin.CLIENT_ID_ENV, "<client-id>", "the OAuth client's identifier"),
        )
        if env in _needs(command) and not os.environ.get(env)
    ]
    subdomain = os.environ.get(_signin.SUBDOMAIN_ENV, "")
    needed = _needs(command)
    if not missing and _signin.SUBDOMAIN_ENV in needed and not _signin.is_subdomain(subdomain):
        # The option refuses this through its type; the variable has to be refused here, or
        # the flow starts against `<value>.zendesk.com`.
        return (
            f"{_signin.SUBDOMAIN_ENV}={subdomain!r} is not a bare subdomain. Give only the "
            f"'example' in example.zendesk.com, for example with {_signin.SUBDOMAIN_OPTION} example."
        )
    if not missing:
        return None
    return (
        f"csa-zendesk auth {command} needs to know which Zendesk to use. Add {' and '.join(missing)}, "
        f"for example:\n  {_signin.login_command(subcommand=command)}"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="csa-zendesk", description=__doc__.splitlines()[0])
    subparsers = parser.add_subparsers(dest="command", required=True)

    auth_parser = subparsers.add_parser("auth", help="OAuth login and credential status")
    auth_sub = auth_parser.add_subparsers(dest="auth_command", required=True)

    tenant = _tenant_options()
    login_parser = auth_sub.add_parser(
        "login", parents=[tenant], help="run the OAuth login flow once and persist the result"
    )
    login_parser.add_argument(
        "--paste",
        action="store_true",
        help="no local browser reachable: print the URL and read the pasted redirect back",
    )
    login_parser.add_argument(
        "--no-browser",
        action="store_true",
        help="print the authorization URL instead of opening it automatically",
    )
    auth_sub.add_parser("whoami", parents=[tenant], help="the identity the stored credential resolves to")
    auth_sub.add_parser("status", help="whether a token file exists, its expiry and scope")
    auth_sub.add_parser(
        "logout",
        parents=[tenant],
        help=(
            "revoke the stored access token server-side, then clear the local file. "
            "This also invalidates the paired refresh token - not stated by the Zendesk "
            "API spec, but confirmed against the live tenant."
        ),
    )

    return parser


# `set_defaults(func=...)` would put an `Any`-typed callable on the Namespace and
# lose the return-type check on the way back out of `main` - an explicit dict
# keeps `main` honestly typed for the three commands that exist, nothing more.
_BOTH = frozenset({_signin.SUBDOMAIN_ENV, _signin.CLIENT_ID_ENV})


def _needs(command: str) -> frozenset[str]:
    """Which settings a subcommand is refused without, naming the option.

    `login` and `whoami` need both: `whoami` may refresh the token, which needs the
    client id. `logout` takes the options but is not pre-checked: with no token file it
    reports "already logged out" without reading either, and otherwise the library's own
    refusal still applies. `status` reads only the token file.
    """
    return _BOTH if command in ("login", "whoami") else frozenset()


_COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "login": _cmd_login,
    "whoami": _cmd_whoami,
    "status": _cmd_status,
    "logout": _cmd_logout,
}


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the `csa-zendesk` console script (`pyproject.toml`'s
    `[project.scripts]`). `argv=None` lets argparse read `sys.argv[1:]`
    itself, which is also what the generated console-script wrapper needs -
    it calls `main()` with no arguments."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    _apply_tenant_options(args)
    refusal = _missing_tenant(args.auth_command)
    if refusal is not None:
        print(refusal, file=sys.stderr)  # noqa: T201 - stderr, not stdout
        return 2
    command = _COMMANDS[args.auth_command]
    try:
        return command(args)
    except exc.ZendeskError as e:
        print(str(e), file=sys.stderr)  # noqa: T201 - stderr, not stdout
        return 1
