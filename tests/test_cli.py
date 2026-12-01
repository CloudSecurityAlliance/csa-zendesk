"""Tests for the `csa-zendesk` console script.

Every subcommand is exercised by calling `cli.main([...])` directly with an
explicit argv list - never by spawning a subprocess - and every auth-layer
call (`auth.login`, `auth.whoami`, `auth.read`, `auth.token_path`) is
monkeypatched at the `csa_zendesk.auth` module level. `cli.py` does
`from . import auth` and calls `auth.whoami(...)` etc. through attribute
lookup, so patching the attribute on the `auth` module is what a real call
would see - patching the name inside `cli`'s own namespace would not be,
since `cli` never imports the function directly.

No test here makes a network request or touches a real token file: that is
what `tests/auth/*` already covers for the functions this module calls.
"""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from csa_zendesk import auth, cli


def _console_script(directory):
    """Create the console script the way the platform actually ships it.

    The present-case tests used to `touch("csa-zendesk-mcp")` - a POSIX name - so
    `Path.exists()` found exactly that file on every platform and the fixture exercised the
    POSIX path on Windows too. The code and the fixture shared one wrong assumption, which is
    how 884 tests passed on a Windows box while #80 was live on that same machine.

    Returns the path created, which on Windows carries `.exe`.
    """
    name = "csa-zendesk-mcp.exe" if sys.platform == "win32" else "csa-zendesk-mcp"
    path = directory / name
    path.touch()
    if sys.platform != "win32":
        # The exec bit matters now, and that is the point. `shutil.which` is stricter than
        # `Path.exists()`: on POSIX it requires the file to be executable, and a `touch()`ed
        # file satisfies the old check but not which(). CI on ubuntu caught this fixture.
        #
        # The stricter behaviour is the correct one, so the fixture gets realistic rather than
        # the check getting lax: a console script that is present but not executable cannot be
        # launched by Claude Code either, and reporting it as installed would be the
        # confidently-wrong answer this function's docstring warns about.
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


@pytest.fixture(autouse=True)
def _tenant_configured(monkeypatch):
    """Both settings present, the way a configured terminal or registration has them.

    `login` and `whoami` refuse, naming the options, when neither an option nor its
    variable gives a value (#112). Tests written before that were about something else,
    so they start configured; the tests for the refusal delete what they need absent.
    """
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "acme")
    monkeypatch.setenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER", "csa-zendesk")


def _tokens(*, expires_at: float = 0.0, scope: str = "read") -> auth.Tokens:
    return auth.Tokens(access_token="AT-SECRET", refresh_token="RT-SECRET", expires_at=expires_at, scope=scope)


# ---------------------------------------------------------------------------
# _human_duration / _human_expiry - pure, deterministic, every branch
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds", "want"),
    [
        (0, "0 seconds"),
        (1, "1 second"),
        (59, "59 seconds"),
        # just over the 60-second boundary: the next unit down (seconds) is
        # non-zero, so it is carried rather than truncated away.
        (60, "1 minute"),
        (61, "1 minute 1 second"),
        (119, "1 minute 59 seconds"),
        (120, "2 minutes"),
        (125, "2 minutes 5 seconds"),
        # just under the 60-minute boundary: previously truncated to "59
        # minutes", which is the exact bug this fix closes.
        (3599, "59 minutes 59 seconds"),
        (3600, "1 hour"),
        # just over 1 hour: minutes is the next unit down, and it IS zero here
        # even though seconds is not - only one unit below the primary is ever
        # shown, so the leftover second is dropped, not carried past minutes.
        (3601, "1 hour"),
        (3660, "1 hour 1 minute"),
        (7200, "2 hours"),
        # just under the 24-hour boundary: previously truncated to "23 hours".
        (86399, "23 hours 59 minutes"),
        (86400, "1 day"),
        (90000, "1 day 1 hour"),
        (172800, "2 days"),
        # the case that exposed the bug: a freshly-issued 2-day access token
        # (172,800s max) measured a few seconds later reads as "1 day" under
        # the old truncating implementation, as if half its life were already
        # gone.
        (172753, "1 day 23 hours"),
    ],
)
def test_human_duration_every_scale(seconds, want):
    assert cli._human_duration(seconds) == want


def test_human_expiry_in_the_future():
    assert cli._human_expiry(1_400.0, now=0.0) == "expires in 23 minutes 20 seconds"


def test_human_expiry_in_the_past():
    assert cli._human_expiry(0.0, now=600.0) == "expired 10 minutes ago"


def test_human_expiry_exactly_now_reads_as_expired():
    # remaining == 0 takes the "expired" branch, not a divide-by-zero or a
    # "expires in 0 seconds" that would be true for an instant and false a
    # moment later.
    assert cli._human_expiry(100.0, now=100.0) == "expired 0 seconds ago"


# ---------------------------------------------------------------------------
# auth login
# ---------------------------------------------------------------------------


def test_login_reports_identity_and_scope_to_stderr_never_stdout(monkeypatch, capsys):
    calls = {}

    def fake_login(*, scopes, open_browser, paste, **_):
        calls["scopes"] = scopes
        calls["open_browser"] = open_browser
        calls["paste"] = paste
        return _tokens(scope="read tickets:write")

    monkeypatch.setattr(auth, "login", fake_login)
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent Smith", "email": "agent@example.com"})

    rc = cli.main(["auth", "login"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert out == ""
    assert "Agent Smith" in err
    assert "read tickets:write" in err
    assert "AT-SECRET" not in err and "RT-SECRET" not in err
    assert calls == {"scopes": ("read",), "open_browser": True, "paste": False}


def test_login_reads_scopes_from_the_environment(monkeypatch, capsys):
    monkeypatch.setenv("CSA_ZENDESK_SCOPES", "read tickets:write ticket_views:write")
    calls = {}

    def fake_login(*, scopes, **_):
        calls["scopes"] = scopes
        return _tokens()

    monkeypatch.setattr(auth, "login", fake_login)
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})

    cli.main(["auth", "login"])

    assert calls["scopes"] == ("read", "tickets:write", "ticket_views:write")


def test_login_forwards_paste_and_no_browser_flags(monkeypatch, capsys):
    calls = {}

    def fake_login(*, open_browser, paste, **_):
        calls["open_browser"] = open_browser
        calls["paste"] = paste
        return _tokens()

    monkeypatch.setattr(auth, "login", fake_login)
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})

    cli.main(["auth", "login", "--paste", "--no-browser"])

    assert calls == {"open_browser": False, "paste": True}


def test_login_falls_back_to_email_when_name_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(auth, "login", lambda **_: _tokens())
    monkeypatch.setattr(auth, "whoami", lambda: {"email": "agent@example.com"})

    cli.main(["auth", "login"])
    _, err = capsys.readouterr()

    assert "agent@example.com" in err


def test_login_falls_back_to_a_generic_label_when_identity_has_neither(monkeypatch, capsys):
    monkeypatch.setattr(auth, "login", lambda **_: _tokens())
    monkeypatch.setattr(auth, "whoami", lambda: {"id": 1})

    cli.main(["auth", "login"])
    _, err = capsys.readouterr()

    assert "(unnamed account)" in err


def test_login_succeeds_but_the_identity_check_afterwards_fails(monkeypatch, capsys):
    monkeypatch.setattr(auth, "login", lambda **_: _tokens(scope="read"))
    monkeypatch.setattr(auth, "whoami", lambda: (_ for _ in ()).throw(auth.NotAuthenticated("anonymous")))

    rc = cli.main(["auth", "login"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "anonymous" in err
    assert "read" in err  # the scope that WAS granted is still reported


def test_login_failure_is_a_message_not_a_traceback(monkeypatch, capsys):
    def fake_login(**_):
        raise auth.NotAuthorised("CSA_ZENDESK_SUBDOMAIN is not set.")

    monkeypatch.setattr(auth, "login", fake_login)

    rc = cli.main(["auth", "login"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "CSA_ZENDESK_SUBDOMAIN is not set." in err


# ---------------------------------------------------------------------------
# auth login - the ready-to-paste `claude mcp add` command
# ---------------------------------------------------------------------------


def test_login_prints_the_filled_in_mcp_install_command_on_success(monkeypatch, capsys, tmp_path):
    entry_point = _console_script(tmp_path)
    monkeypatch.setattr(cli.sys, "executable", str(tmp_path / "python"))
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "acme")
    monkeypatch.setenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER", "csa-zendesk")
    monkeypatch.setattr(auth, "login", lambda **_: _tokens())
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})

    rc = cli.main(["auth", "login"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert out == ""
    assert "claude mcp add csa-zendesk -s user" in err
    # the registration name is a different namespace from the executable -
    # the doubled-up form must not reappear now that it's fixed.
    assert "claude mcp add csa-zendesk-mcp" not in err
    assert "-e CSA_ZENDESK_SUBDOMAIN=acme" in err
    assert "-e CSA_ZENDESK_MCP_SERVER_IDENTIFIER=csa-zendesk" in err
    assert "-e CSA_ZD_ALLOWLIST_READ='*'" in err
    assert f"-- {entry_point}" in err
    # The path printed must be the one that EXISTS, suffix included. On Windows the console
    # script is `csa-zendesk-mcp.exe`, and a suffix-less absolute path does not resolve there -
    # so asserting the POSIX spelling here is what let #80 ship: the fixture created the POSIX
    # name, this line demanded it, and the code agreed with both. All three were wrong together.
    assert str(entry_point) == str(_console_script(tmp_path).resolve())
    assert Path(entry_point).exists()
    assert Path(entry_point).is_absolute()
    if sys.platform == "win32":
        assert str(entry_point).lower().endswith(".exe")
    # unset never means unrestricted - the reason for the allowlist line above
    # must be stated somewhere alongside the command, not just asserted here.
    assert "nothing is permitted" in err
    # -s user is not self-explanatory - the command must say what it does.
    assert "every session" in err


def test_login_explains_why_the_allowlist_flag_is_required(monkeypatch, capsys, tmp_path):
    _console_script(tmp_path)
    monkeypatch.setattr(cli.sys, "executable", str(tmp_path / "python"))
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "acme")
    monkeypatch.setenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER", "csa-zendesk")
    monkeypatch.setattr(auth, "login", lambda **_: _tokens())
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})

    cli.main(["auth", "login"])
    _, err = capsys.readouterr()

    assert "CSA_ZD_ALLOWLIST_READ" in err
    assert "unset" in err.lower()


def test_login_omits_the_install_command_when_the_server_extra_is_not_installed(monkeypatch, capsys, tmp_path):
    # No csa-zendesk-mcp file created at all: the interpreter directory is
    # real, but the console script the `server` extra installs is not there.
    monkeypatch.setattr(cli.sys, "executable", str(tmp_path / "python"))
    monkeypatch.setattr(auth, "login", lambda **_: _tokens())
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})

    rc = cli.main(["auth", "login"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert out == ""
    assert "claude mcp add" not in err
    assert "pip install -e '.[server]'" in err
    assert "csa-zendesk auth login" in err


def test_login_install_command_never_contains_a_token(monkeypatch, capsys, tmp_path):
    _console_script(tmp_path)
    monkeypatch.setattr(cli.sys, "executable", str(tmp_path / "python"))
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "acme")
    monkeypatch.setenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER", "csa-zendesk")
    monkeypatch.setattr(auth, "login", lambda **_: _tokens())
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})

    cli.main(["auth", "login"])
    _, err = capsys.readouterr()

    assert "AT-SECRET" not in err
    assert "RT-SECRET" not in err


# ---------------------------------------------------------------------------
# auth whoami
# ---------------------------------------------------------------------------


def test_whoami_prints_the_selected_fields_to_stdout(monkeypatch, capsys):
    monkeypatch.setattr(
        auth,
        "whoami",
        lambda: {"id": 42, "name": "Agent Smith", "email": "agent@example.com", "role": "admin", "phone": "555"},
    )

    rc = cli.main(["auth", "whoami"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert err == ""
    assert "id: 42" in out
    assert "name: Agent Smith" in out
    assert "email: agent@example.com" in out
    assert "role: admin" in out
    assert "phone" not in out  # not in the printed allowlist


def test_whoami_omits_a_missing_field_rather_than_printing_it_blank(monkeypatch, capsys):
    monkeypatch.setattr(auth, "whoami", lambda: {"id": 1, "name": "Agent"})

    cli.main(["auth", "whoami"])
    out, _ = capsys.readouterr()

    assert "email:" not in out
    assert "role:" not in out


def test_whoami_failure_is_a_message_not_a_traceback(monkeypatch, capsys):
    monkeypatch.setattr(auth, "whoami", lambda: (_ for _ in ()).throw(auth.NotAuthenticated("looks anonymous")))

    rc = cli.main(["auth", "whoami"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "looks anonymous" in err


# ---------------------------------------------------------------------------
# auth status
# ---------------------------------------------------------------------------


def test_status_reports_no_token_file(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(auth, "token_path", lambda: tmp_path / "tokens.json")
    monkeypatch.setattr(auth, "read", lambda: None)

    rc = cli.main(["auth", "status"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "no token file" in err
    assert "csa-zendesk auth login" in err


def test_status_reports_path_expiry_and_scope_never_the_token(monkeypatch, capsys, tmp_path):
    path = tmp_path / "tokens.json"
    monkeypatch.setattr(auth, "token_path", lambda: path)
    monkeypatch.setattr(auth, "read", lambda: _tokens(expires_at=1_400.0, scope="read tickets:write"))
    monkeypatch.setattr(cli.time, "time", lambda: 0.0)

    rc = cli.main(["auth", "status"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert err == ""
    assert str(path) in out
    assert "expires in 23 minutes" in out
    assert "scope: read tickets:write" in out
    assert "AT-SECRET" not in out and "RT-SECRET" not in out


def test_status_shows_an_expired_token_as_expired(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(auth, "token_path", lambda: tmp_path / "tokens.json")
    monkeypatch.setattr(auth, "read", lambda: _tokens(expires_at=0.0))
    monkeypatch.setattr(cli.time, "time", lambda: 600.0)

    cli.main(["auth", "status"])
    out, _ = capsys.readouterr()

    assert "expired 10 minutes ago" in out


def test_status_failure_is_a_message_not_a_traceback(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(auth, "token_path", lambda: tmp_path / "tokens.json")

    def fake_read():
        raise auth.TokenFileError("has mode 0644, expected 0600")

    monkeypatch.setattr(auth, "read", fake_read)

    rc = cli.main(["auth", "status"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "0644" in err


# ---------------------------------------------------------------------------
# auth logout
# ---------------------------------------------------------------------------


def test_logout_with_no_token_file_exits_zero(monkeypatch, capsys):
    monkeypatch.setattr(auth, "logout", lambda **_: "no-token")

    rc = cli.main(["auth", "logout"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert out == ""
    assert "already logged out" in err


def test_logout_of_an_already_invalid_token_still_exits_zero(monkeypatch, capsys):
    monkeypatch.setattr(auth, "logout", lambda **_: "already-invalid")

    rc = cli.main(["auth", "logout"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert out == ""
    assert "already invalid" in err


def test_a_successful_logout_exits_zero_and_says_revoked(monkeypatch, capsys):
    monkeypatch.setattr(auth, "logout", lambda **_: "revoked")

    rc = cli.main(["auth", "logout"])
    out, err = capsys.readouterr()

    assert rc == 0
    assert out == ""
    assert "revoked" in err


def test_a_revoke_error_exits_nonzero_names_the_admin_center_fallback_and_never_a_token(monkeypatch, capsys):
    def fake_logout(**_):
        raise auth.RevokeError("Zendesk refused to revoke the token (HTTP 503).")

    monkeypatch.setattr(auth, "logout", fake_logout)

    rc = cli.main(["auth", "logout"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "503" in err
    assert "may still be live" in err
    assert "Admin Center" in err
    assert "AT-SECRET" not in err and "RT-SECRET" not in err


def test_a_transport_failure_during_logout_also_names_the_admin_center_fallback(monkeypatch, capsys):
    from csa_zendesk import exceptions as exc

    def fake_logout(**_):
        raise exc.ApiError("could not reach the Zendesk OAuth revoke endpoint (ConnectError)")

    monkeypatch.setattr(auth, "logout", fake_logout)

    rc = cli.main(["auth", "logout"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "Admin Center" in err


def test_logout_with_no_subdomain_configured_is_a_message_not_a_traceback(monkeypatch, capsys):
    # NotAuthorised (missing CSA_ZENDESK_SUBDOMAIN) is not a revoke failure -
    # it must fall through to main()'s generic ZendeskError handler, not the
    # logout-specific "may still be live" message, which would be misleading
    # here: no revoke attempt was ever made.
    def fake_logout(**_):
        raise auth.NotAuthorised("CSA_ZENDESK_SUBDOMAIN is not set.")

    monkeypatch.setattr(auth, "logout", fake_logout)

    rc = cli.main(["auth", "logout"])
    out, err = capsys.readouterr()

    assert rc == 1
    assert out == ""
    assert "CSA_ZENDESK_SUBDOMAIN is not set." in err
    assert "Admin Center" not in err


# ---------------------------------------------------------------------------
# --subdomain and --mcp-server-identifier (#112)
# ---------------------------------------------------------------------------


def _capture_login_env(monkeypatch):
    """Record what the library would read when `login` runs."""
    import os

    seen = {}

    def fake_login(**_):
        seen["subdomain"] = os.environ.get("CSA_ZENDESK_SUBDOMAIN")
        seen["client_id"] = os.environ.get("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
        return _tokens()

    monkeypatch.setattr(auth, "login", fake_login)
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})
    return seen


def test_the_options_alone_are_enough(monkeypatch, capsys):
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    seen = _capture_login_env(monkeypatch)

    rc = cli.main(["auth", "login", "--subdomain", "acme", "--mcp-server-identifier", "csa-zendesk"])

    assert rc == 0
    assert seen == {"subdomain": "acme", "client_id": "csa-zendesk"}


def test_an_option_overrides_its_variable(monkeypatch, capsys):
    seen = _capture_login_env(monkeypatch)

    cli.main(["auth", "login", "--subdomain=other", "--mcp-server-identifier=other-client"])

    assert seen == {"subdomain": "other", "client_id": "other-client"}


def test_the_variables_still_work_without_options(monkeypatch, capsys):
    seen = _capture_login_env(monkeypatch)

    cli.main(["auth", "login"])

    assert seen == {"subdomain": "acme", "client_id": "csa-zendesk"}


@pytest.mark.parametrize("command", ["login", "whoami"])
def test_neither_option_nor_variable_is_refused_naming_both_options(monkeypatch, capsys, command):
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    monkeypatch.setattr(auth, "login", lambda **_: pytest.fail("login ran without its settings"))
    monkeypatch.setattr(auth, "whoami", lambda: pytest.fail("whoami ran without its settings"))

    rc = cli.main(["auth", command])
    out, err = capsys.readouterr()

    assert rc == 2
    assert out == ""
    assert "Add --subdomain <subdomain> (the 'example' in example.zendesk.com) and --mcp-server-identifier" in err
    assert f"csa-zendesk auth {command} --subdomain <subdomain> --mcp-server-identifier <client-id>" in err


def test_only_the_missing_setting_is_named(monkeypatch, capsys):
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    monkeypatch.setattr(auth, "login", lambda **_: pytest.fail("login ran without its settings"))

    rc = cli.main(["auth", "login", "--subdomain", "acme"])
    err = capsys.readouterr().err

    assert rc == 2
    assert "Add --mcp-server-identifier <client-id> (" in err
    assert "Add --subdomain" not in err
    # The example is filled in with what IS known.
    assert "csa-zendesk auth login --subdomain acme --mcp-server-identifier <client-id>" in err


def test_a_full_hostname_is_refused_by_name(monkeypatch, capsys):
    monkeypatch.setattr(auth, "login", lambda **_: pytest.fail("login ran with a bad subdomain"))

    with pytest.raises(SystemExit) as raised:
        cli.main(["auth", "login", "--subdomain", "acme.zendesk.com"])

    assert raised.value.code == 2
    assert "is not a bare subdomain" in capsys.readouterr().err


def test_whoami_and_logout_take_the_options(monkeypatch, capsys):
    import os

    seen = []
    monkeypatch.setattr(auth, "whoami", lambda: seen.append(os.environ["CSA_ZENDESK_SUBDOMAIN"]) or {"id": 1})
    monkeypatch.setattr(auth, "logout", lambda: seen.append(os.environ["CSA_ZENDESK_SUBDOMAIN"]) or "revoked")

    assert cli.main(["auth", "whoami", "--subdomain", "w"]) == 0
    assert cli.main(["auth", "logout", "--subdomain", "l"]) == 0
    assert seen == ["w", "l"]


def test_logout_with_no_settings_still_reports_already_logged_out(monkeypatch, capsys):
    # Not pre-checked: with no token file, logout reads neither setting.
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    monkeypatch.setattr(auth, "logout", lambda: "no-token")

    assert cli.main(["auth", "logout"]) == 0
    assert "already logged out" in capsys.readouterr().err


def test_status_no_token_message_carries_the_options(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(auth, "token_path", lambda: tmp_path / "token.json")
    monkeypatch.setattr(auth, "read", lambda: None)

    assert cli.main(["auth", "status"]) == 1
    assert "csa-zendesk auth login --subdomain acme --mcp-server-identifier csa-zendesk" in capsys.readouterr().err


def test_an_empty_identifier_is_refused_not_ignored(monkeypatch, capsys):
    monkeypatch.setattr(auth, "login", lambda **_: pytest.fail("login ran with an empty identifier"))

    with pytest.raises(SystemExit) as raised:
        cli.main(["auth", "login", "--mcp-server-identifier", ""])

    assert raised.value.code == 2
    assert "is empty" in capsys.readouterr().err


def test_a_subdomain_variable_that_is_a_hostname_is_refused(monkeypatch, capsys):
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "acme.zendesk.com")
    monkeypatch.setattr(auth, "login", lambda **_: pytest.fail("login ran against acme.zendesk.com.zendesk.com"))

    rc = cli.main(["auth", "login"])
    err = capsys.readouterr().err

    assert rc == 2
    assert "CSA_ZENDESK_SUBDOMAIN='acme.zendesk.com' is not a bare subdomain" in err
    assert "--subdomain example" in err


def test_status_is_not_refused_for_a_subdomain_it_never_reads(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "acme.zendesk.com")
    monkeypatch.setattr(auth, "token_path", lambda: tmp_path / "token.json")
    monkeypatch.setattr(auth, "read", lambda: None)

    assert cli.main(["auth", "status"]) == 1
    assert "no token file" in capsys.readouterr().err


def test_the_install_hint_names_the_full_command(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(auth, "login", lambda **_: _tokens())
    monkeypatch.setattr(auth, "whoami", lambda: {"name": "Agent"})
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))

    assert cli.main(["auth", "login"]) == 0
    assert "csa-zendesk auth login --subdomain acme --mcp-server-identifier csa-zendesk" in capsys.readouterr().err
