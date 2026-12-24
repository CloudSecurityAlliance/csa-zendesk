"""The stored credential says which Zendesk it belongs to (#63, #78).

Every test that expects a refusal uses a transport that fails the test if it is reached:
the defect was a credential SENT to the wrong tenant, so "it raised" is not enough.
"""

import json

import httpx
import pytest

from csa_zendesk import _connect, auth, cli, server
from csa_zendesk.auth import _flow, _store

ZENDESK = ".zendesk.com"


@pytest.fixture(autouse=True)
def _settings(monkeypatch, tmp_path):
    monkeypatch.setenv("CSA_ZENDESK_TOKEN_FILE", str(tmp_path / "t.json"))
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "example")
    monkeypatch.setenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER", "cid")
    monkeypatch.setattr(_flow.time, "time", lambda: 1_000.0)


def _stored(subdomain="example", expires_at=9_999.0, client_id="cid"):
    _store.write(_store.Tokens("AT", "RT", expires_at, "read", subdomain=subdomain, client_id=client_id))


def _unreachable(request):  # pragma: no cover - must never be reached
    raise AssertionError(f"a credential was sent to {request.url.host}")


def _granting(hosts):
    def handler(request):
        hosts.append((request.url.host, dict(httpx.QueryParams(request.content.decode())).get("client_id")))
        return httpx.Response(
            200, json={"access_token": "AT2", "refresh_token": "RT2", "expires_in": 1800, "scope": "read"}
        )

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("expires_at", [9_999.0, 0.0])
@pytest.mark.parametrize("force", [False, True])
def test_a_credential_for_another_tenant_is_never_sent(monkeypatch, expires_at, force):
    _stored("other", expires_at)
    with pytest.raises(auth.NotAuthorised, match=r"other.*example"):
        auth.access_token(force=force, transport=httpx.MockTransport(_unreachable))


def test_whoami_and_logout_refuse_it_too():
    _stored("other")
    with pytest.raises(auth.NotAuthorised, match=r"other.*example"):
        auth.whoami(transport=httpx.MockTransport(_unreachable))
    with pytest.raises(auth.NotAuthorised, match=r"other.*example"):
        auth.logout(transport=httpx.MockTransport(_unreachable))
    assert _store.read() is not None


def test_login_does_not_replace_another_tenants_credential(monkeypatch):
    _stored("other")
    monkeypatch.setattr(auth, "Listener", _unreachable)
    with pytest.raises(auth.NotAuthorised, match=r"other.*example"):
        auth.login(scopes=["read"], open_browser=False)
    assert _store.read().subdomain == "other"


def test_login_can_still_replace_a_file_that_cannot_be_read(tmp_path):
    _stored()
    (tmp_path / "t.json").write_text("not json")
    auth.refuse_other_tenant("example")


def test_case_is_not_a_different_tenant():
    _stored("Example")
    assert auth.access_token() == "AT"


def test_a_file_from_before_this_was_recorded_works_and_is_recorded_on_refresh():
    _stored("", 0.0, "")
    hosts = []
    assert auth.access_token(transport=_granting(hosts)) == "AT2"
    assert hosts == [("example" + ZENDESK, "cid")]
    assert (_store.read().subdomain, _store.read().client_id) == ("example", "cid")


def test_an_old_file_without_the_fields_is_still_readable(tmp_path):
    _stored()
    path = tmp_path / "t.json"
    raw = json.loads(path.read_text())
    del raw["subdomain"], raw["client_id"]
    path.write_text(json.dumps(raw))
    assert _store.read().subdomain == ""


def test_the_recorded_values_are_used_when_the_settings_are_absent(monkeypatch):
    _stored("other", 0.0, "recorded")
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    hosts = []
    assert auth.access_token(transport=_granting(hosts)) == "AT2"
    assert hosts == [("other" + ZENDESK, "recorded")]
    assert auth.tenant() == "other"


@pytest.mark.parametrize("bad", ["evil.example/", "a.b", 7, None])
def test_a_recorded_tenant_that_is_not_a_subdomain_is_refused(tmp_path, bad):
    _stored()
    path = tmp_path / "t.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"subdomain": bad}))
    with pytest.raises(auth.TokenFileError):
        _store.read()


def test_a_running_client_does_not_follow_the_file_to_another_tenant(monkeypatch):
    """With no setting, `connect` takes the tenant from the file. Another process may then
    sign in elsewhere: the client still talks to the first tenant, so it must not pick up
    the second one's credential."""
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    _stored("example")
    client = _connect.connect(profile="readonly", transport=httpx.MockTransport(_unreachable))
    _stored("other")
    with pytest.raises(auth.NotAuthorised, match=r"other.*example"):
        client.get_ticket(ticket_id=1)


def test_the_command_line_fills_in_what_is_recorded(monkeypatch):
    _stored("other", client_id="recorded")
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    seen = []
    monkeypatch.setitem(cli._COMMANDS, "whoami", lambda args: seen.append(cli.auth.settings()) or 0)
    assert cli.main(["auth", "whoami"]) == 0
    assert seen == [("other", "recorded")]


def test_the_command_line_does_not_mix_two_tenants(monkeypatch, capsys):
    """`--subdomain gamma` with other's client id would start a sign-in that can't work."""
    _stored("other", client_id="recorded")
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    assert cli.main(["auth", "login", "--subdomain", "gamma"]) == 2
    assert "--mcp-server-identifier" in capsys.readouterr().err


def test_settings_survive_a_token_file_that_cannot_be_read(monkeypatch, tmp_path):
    (tmp_path / "t.json").write_text("not json")
    (tmp_path / "t.json").chmod(0o600)
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    assert auth.settings() == ("", "cid")


def test_status_names_the_zendesk_and_does_not_advise_signing_in_again(monkeypatch, capsys):
    """`authenticate` refuses here as well, so sending a person to it would be a loop."""
    _stored("other")
    monkeypatch.setattr(server, "_verify_credential", _unreachable)
    said = server._cmd_auth_status()
    assert said.startswith("NOT usable here") and "other" in said and "example" in said
    assert "authenticate`" not in said
    assert cli.main(["auth", "status"]) == 0
    assert "other" + ZENDESK in capsys.readouterr().out


def test_the_remedy_in_the_refusal_works(monkeypatch):
    """The message says to run `auth logout --subdomain other`: do that."""
    _stored("other")
    revoked = []
    monkeypatch.setattr(auth, "revoke", lambda *, subdomain, **_: revoked.append(subdomain))
    assert cli.main(["auth", "logout", "--subdomain", "other"]) == 0
    assert revoked == ["other"]
    assert _store.read() is None


def test_two_names_that_only_look_equal_are_different_hosts():
    """`casefold` turns `ß` into `ss`; the two are different hosts."""
    _stored("strasse")
    with pytest.raises(auth.WrongTenant):
        auth.access_token(tenant="stra\u00dfe", transport=httpx.MockTransport(_unreachable))


def test_the_two_functions_that_send_a_credential_check_for_themselves():
    """A library caller can reach them without going through `access_token` or `logout`."""
    _stored("other")
    tokens, wire = _store.read(), httpx.MockTransport(_unreachable)
    with pytest.raises(auth.WrongTenant):
        auth.revoke(subdomain="example", tokens=tokens, transport=wire)
    with pytest.raises(auth.WrongTenant):
        _flow.refresh(subdomain="example", client_id="cid", tokens=tokens, transport=wire)


def _signing_in(monkeypatch, while_open=lambda: None):
    monkeypatch.setattr(auth, "paste_fallback", lambda **_: while_open() or "code")
    return _granting([])


def test_signing_in_again_needs_no_settings(monkeypatch):
    _stored("other", client_id="recorded")
    monkeypatch.delenv("CSA_ZENDESK_SUBDOMAIN")
    monkeypatch.delenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER")
    tokens = auth.login(scopes=["read"], paste=True, transport=_signing_in(monkeypatch))
    assert (tokens.subdomain, tokens.client_id) == ("other", "recorded")


def test_a_sign_in_elsewhere_while_the_browser_was_open_is_not_overwritten(monkeypatch):
    wire = _signing_in(monkeypatch, while_open=lambda: _stored("other"))
    with pytest.raises(auth.WrongTenant):
        auth.login(scopes=["read"], paste=True, transport=wire)
    assert _store.read().subdomain == "other"


@pytest.mark.parametrize("status", [204, 401])
def test_logout_keeps_a_credential_stored_while_it_was_revoking(status):
    _stored()

    def handler(request):
        _stored("other")
        return httpx.Response(status)

    auth.logout(transport=httpx.MockTransport(handler))
    assert _store.read().subdomain == "other"


@pytest.mark.parametrize("meanwhile", [_store.clear, lambda: _stored("other"), lambda: _stored(client_id="new")])
def test_a_slow_refresh_does_not_undo_a_logout_or_another_sign_in(meanwhile):
    _stored(expires_at=0.0)

    def handler(request):
        meanwhile()
        return httpx.Response(
            200, json={"access_token": "AT2", "refresh_token": "RT2", "expires_in": 1800, "scope": "read"}
        )

    auth.access_token(transport=httpx.MockTransport(handler))
    left = _store.read()
    assert left is None or left.access_token == "AT"
