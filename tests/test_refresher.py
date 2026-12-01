from __future__ import annotations

from safety._python import refresher


class LiveSession:
    def __init__(self, auth_key="auth-key", dc_id=2) -> None:
        self._auth_key = auth_key
        self._dc_id = dc_id
        self._server_address = "149.154.167.51"
        self._port = 443

    @property
    def auth_key(self):
        return self._auth_key

    @property
    def dc_id(self):
        return self._dc_id


class Client:
    def __init__(self, session=None) -> None:
        self.session = session or LiveSession()


def test_clear_replaces_session_and_restore_returns_it(fake_telethon):
    client = Client()
    original = client.session

    result = refresher._clear_session(client)

    assert result is original
    assert client.session is not original
    assert client.session.auth_key is None
    assert client.session.dc_id == original.dc_id
    assert client.session._server_address == original._server_address
    assert client.session._port == original._port
    assert client in refresher._session

    assert refresher._get_session(client) is original
    assert client.session is original
    assert client not in refresher._session


def test_clear_is_idempotent(fake_telethon):
    client = Client()
    original = client.session

    assert refresher._clear_session(client) is original
    # The second call must not overwrite the stashed original with the blank.
    assert refresher._clear_session(client) is original

    refresher._get_session(client)
    assert client.session is original


def test_clear_ignores_session_without_auth_key(fake_telethon):
    session = LiveSession(auth_key=None)
    client = Client(session)

    assert refresher._clear_session(client) is None
    assert client.session is session
    assert client not in refresher._session


def test_get_session_without_stash_is_a_noop(fake_telethon):
    client = Client()
    original = client.session

    assert refresher._get_session(client) is None
    assert client.session is original


def test_restore_all_sessions(fake_telethon):
    first = Client()
    second = Client()
    first_original = first.session
    second_original = second.session

    refresher._clear_session(first)
    refresher._clear_session(second)

    assert refresher._restore_all_sessions() == 2
    assert first.session is first_original
    assert second.session is second_original
    assert len(refresher._session) == 0
