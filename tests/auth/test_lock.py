"""One process at a time changes the stored sign-in (#127)."""

import threading

import httpx
import pytest

from csa_zendesk import auth
from csa_zendesk.auth import _flow, _store


@pytest.fixture(autouse=True)
def _settings(monkeypatch, tmp_path):
    monkeypatch.setenv("CSA_ZENDESK_TOKEN_FILE", str(tmp_path / "t.json"))
    monkeypatch.setenv("CSA_ZENDESK_SUBDOMAIN", "example")
    monkeypatch.setenv("CSA_ZENDESK_MCP_SERVER_IDENTIFIER", "cid")


def _tokens(name="AT", expires_at=0.0):
    return _store.Tokens(name, "RT-" + name, expires_at, "read", subdomain="example", client_id="cid")


def _held():
    """Is the lock taken? Asked by trying to take it, from a separate open file."""
    with _store.locked(timeout=0) as got:
        return not got


def test_the_lock_is_exclusive_and_is_given_back():
    assert not _held()
    with _store.locked() as got:
        assert got and _held()
    assert not _held()


def test_the_lock_is_given_back_after_an_error():
    with pytest.raises(RuntimeError), _store.locked():
        raise RuntimeError
    assert not _held()


def test_a_waiter_gets_the_lock_once_it_is_free():
    order = []

    def wait():
        with _store.locked(timeout=5) as got:
            order.append(got)

    with _store.locked():
        thread = threading.Thread(target=wait)
        thread.start()
        thread.join(0.2)
        assert order == []
    thread.join(5)
    assert order == [True]


def test_somewhere_that_cannot_hold_a_lock_file_does_not_stop_the_sign_in_working(monkeypatch, tmp_path):
    monkeypatch.setenv("CSA_ZENDESK_TOKEN_FILE", str(tmp_path / "missing" / "t.json"))
    with _store.locked() as got:
        assert not got


def test_two_sessions_with_the_same_expired_token_spend_it_once():
    # Zendesk accepts a refresh token once. The second session used to send the spent one
    # and tell a signed-in person to sign in again.
    _store.write(_tokens())
    sent = []

    def handler(request):
        sent.append(dict(httpx.QueryParams(request.content.decode()))["refresh_token"])
        assert _held()
        if len(sent) > 1:
            return httpx.Response(400, json={"error": "invalid_grant"})  # pragma: no cover - the defect
        body = {"access_token": "AT2", "refresh_token": "RT2", "expires_in": 1800, "scope": "read"}
        return httpx.Response(200, json=body)

    got = []
    gate = threading.Barrier(2)

    def session():
        gate.wait(5)
        got.append(auth.access_token(transport=httpx.MockTransport(handler)))

    threads = [threading.Thread(target=session) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert got == ["AT2", "AT2"] and sent == ["RT-AT"]


def _changed_while_waiting(monkeypatch, change):
    """Run `change` between the first read and getting the lock."""
    real = _store.locked

    def locked(*args, **kwargs):
        change()
        return real(*args, **kwargs)

    monkeypatch.setattr(_flow._store, "locked", locked)


def test_a_forced_refresh_uses_what_another_session_just_stored(monkeypatch):
    _store.write(_tokens(expires_at=9e9))
    _changed_while_waiting(monkeypatch, lambda: _store.write(_tokens("NEW", 9e9)))
    transport = httpx.MockTransport(lambda r: pytest.fail("refreshed a token that was already replaced"))
    assert auth.access_token(force=True, transport=transport) == "NEW"


def test_a_logout_while_waiting_is_respected(monkeypatch):
    _store.write(_tokens())
    _changed_while_waiting(monkeypatch, _store.clear)
    with pytest.raises(auth.NotAuthorised, match="no token file"):
        auth.access_token(transport=httpx.MockTransport(lambda r: pytest.fail("refreshed after a logout")))


def test_a_sign_in_and_a_logout_change_the_file_under_the_lock(monkeypatch):
    seen = []
    write, clear = _store.write, _store.clear
    monkeypatch.setattr(auth, "write", lambda t: (seen.append(_held()), write(t)))
    monkeypatch.setattr(auth, "clear", lambda: (seen.append(_held()), clear()))
    monkeypatch.setattr(auth, "paste_fallback", lambda **k: "code")
    body = {"access_token": "AT", "refresh_token": "RT", "expires_in": 1800, "scope": "read"}
    auth.login(scopes=["read"], paste=True, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))
    assert auth.logout(transport=httpx.MockTransport(lambda r: httpx.Response(204))) == "revoked"
    assert seen == [True, True]
