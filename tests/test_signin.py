"""The sign-in command every message prints (#111, #112).

Two independent sources. `test_no_bare_login_command_in_src` reads the source: no string
in `src/` may spell out `csa-zendesk auth login` except `_signin.py`, so a new message
cannot bring the bare command back. The message tests below run the code: each raises the
real exception with both settings present and checks that the text a person reads carries
them, so a site that imports the helper but prints something else still fails.

The source guard matches literal text, including a string split across adjacent literals.
It does not follow `+`, `%` or `.format()` assembling the words, which is why the message
tests exist. They cover every site except `_callback.py`'s login-window timeout, which the
guard alone holds.
"""

from __future__ import annotations

import ast
import importlib
import pathlib

import httpx
import pytest
from _platform import requires_symlinks

from csa_zendesk import _signin, auth
from csa_zendesk._errors import parse_error
from csa_zendesk.auth import _flow, _store

# `auth.whoami` is the function; the module of the same name is reached by its full name.
whoami_module = importlib.import_module("csa_zendesk.auth.whoami")
SRC = pathlib.Path(_signin.__file__).resolve().parent
BARE = "csa-zendesk auth login"
WANT = "csa-zendesk auth login --subdomain acme --mcp-server-identifier csa-zendesk"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv(_signin.SUBDOMAIN_ENV, "acme")
    monkeypatch.setenv(_signin.CLIENT_ID_ENV, "csa-zendesk")


# ---------------------------------------------------------------------------
# login_command
# ---------------------------------------------------------------------------


def test_the_command_carries_both_settings(configured):
    assert _signin.login_command() == WANT


def test_paste_appends_the_option(configured):
    assert _signin.login_command(paste=True) == f"{WANT} --paste"


def test_another_subcommand_renders_the_same_way(configured):
    assert _signin.login_command(subcommand="whoami") == (
        "csa-zendesk auth whoami --subdomain acme --mcp-server-identifier csa-zendesk"
    )


def test_an_unset_value_is_a_named_placeholder_never_dropped(monkeypatch):
    monkeypatch.delenv(_signin.SUBDOMAIN_ENV, raising=False)
    monkeypatch.delenv(_signin.CLIENT_ID_ENV, raising=False)
    assert _signin.login_command() == (
        "csa-zendesk auth login --subdomain <subdomain> --mcp-server-identifier <client-id>"
    )


@pytest.mark.parametrize("value", ["a b", "x;rm -rf ~", "$(id)", "it's", 'say"hi"', "-x", "--paste"])
def test_a_value_a_shell_might_alter_is_a_placeholder(monkeypatch, value):
    # Quoting that would carry it differs between zsh and PowerShell, and the command has
    # to paste the same into both.
    monkeypatch.setenv(_signin.SUBDOMAIN_ENV, value)
    monkeypatch.setenv(_signin.CLIENT_ID_ENV, value)
    assert value not in _signin.login_command()
    assert "<subdomain>" in _signin.login_command()
    assert "<client-id>" in _signin.login_command()


def test_a_subdomain_the_option_would_refuse_is_a_placeholder(configured, monkeypatch):
    # Shell-safe, but `--subdomain` refuses it, so printing it would print a failing command.
    monkeypatch.setenv(_signin.SUBDOMAIN_ENV, "acme.zendesk.com")
    assert _signin.login_command().startswith("csa-zendesk auth login --subdomain <subdomain> ")


@pytest.mark.parametrize("value", ["acme", "acme-support", "a", "a1", "A-1-b"])
def test_a_bare_subdomain_is_accepted(value):
    assert _signin.is_subdomain(value)


@pytest.mark.parametrize(
    "value",
    ["", "acme.zendesk.com", "https://acme.zendesk.com", "-acme", "acme-", "ac me", "a" * 64],
)
def test_anything_but_a_bare_subdomain_is_refused(value):
    assert not _signin.is_subdomain(value)


# ---------------------------------------------------------------------------
# Every message a person reads carries the settings
# ---------------------------------------------------------------------------


def test_no_token_file_names_the_full_command(configured, monkeypatch):
    monkeypatch.setattr(_store, "read", lambda: None)
    with pytest.raises(auth.NotAuthorised, match=WANT):
        _flow.access_token()


def test_a_refused_refresh_names_the_full_command(configured, monkeypatch):
    monkeypatch.setattr(_store, "read", lambda: _store.Tokens("AT", "RT", 0.0, "read"))

    def refuse(**_):
        raise auth.AuthExchangeError("refused")

    monkeypatch.setattr(_flow, "refresh", refuse)
    with pytest.raises(auth.NotAuthorised, match=WANT):
        _flow.access_token()


def test_an_unreadable_token_file_names_the_full_command(configured, monkeypatch, tmp_path):
    path = tmp_path / "token.json"
    path.write_text("not json")
    path.chmod(0o600)
    monkeypatch.setattr(_store, "token_path", lambda: path)
    with pytest.raises(auth.TokenFileError, match=WANT):
        _store.read()


@requires_symlinks
def test_a_dangling_symlink_names_the_full_command(configured, monkeypatch, tmp_path):
    path = tmp_path / "token.json"
    path.symlink_to(tmp_path / "missing.json")
    monkeypatch.setattr(_store, "token_path", lambda: path)
    with pytest.raises(auth.TokenFileError, match=WANT):
        _store.read()


@pytest.mark.parametrize(
    ("status", "body"),
    [(401, {}), (200, {"user": {"id": None, "name": "Anonymous user"}})],
)
def test_whoami_refusals_name_the_full_command(configured, monkeypatch, status, body):
    monkeypatch.setattr(whoami_module, "access_token", lambda **_: "AT")
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json=body))
    with pytest.raises(auth.NotAuthenticated, match=WANT):
        whoami_module.whoami(transport=transport)


def test_the_authenticate_tool_names_the_full_paste_command():
    # Built at import, from whatever the server process was registered with; the test
    # process may have neither setting, so the shape is checked, not the values.
    from csa_zendesk import server

    (tool,) = [t for t in server.AUTH_TOOLS if t.name == "authenticate"]
    assert "csa-zendesk auth login --subdomain " in tool.description
    assert " --mcp-server-identifier " in tool.description
    assert " --paste`" in tool.description


def test_a_rejected_credential_names_the_full_command(configured):
    error = parse_error(401, {"error": "invalid_token"})
    assert WANT in getattr(error, "remedy", "")


# ---------------------------------------------------------------------------
# The source guard
# ---------------------------------------------------------------------------


def _docstrings(tree: ast.AST) -> set[int]:
    """The ids of every docstring node: prose about the command, not a message."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                found.add(id(body[0].value))
    return found


def bare_login_strings(root: pathlib.Path) -> list[str]:
    hits = []
    for path in sorted(root.rglob("*.py")):
        if path.name == "_signin.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skip = _docstrings(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and BARE in node.value
                and id(node) not in skip
            ):
                hits.append(f"{path.relative_to(root)}:{node.lineno}")
    return hits


def test_no_bare_login_command_in_src():
    assert bare_login_strings(SRC) == [], (
        "these print `csa-zendesk auth login` without the settings it needs; use _signin.login_command() instead"
    )


def test_the_guard_catches_a_bare_command(tmp_path):
    # Mutation test, kept: a module that prints the bare command must be found, in a plain
    # string and inside an f-string, and a docstring that mentions it must not be.
    (tmp_path / "bad.py").write_text(
        '"""Mentions csa-zendesk auth login in prose."""\n'
        'A = "run `csa-zendesk auth login`"\n'
        'B = f"run `csa-zendesk auth login` for {A}"\n',
        encoding="utf-8",
    )
    assert bare_login_strings(tmp_path) == ["bad.py:2", "bad.py:3"]
