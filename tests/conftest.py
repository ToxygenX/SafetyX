"""Shared pytest fixtures.

SafetyX is deliberately importable without CythonX or Telethon, so the tests
provide tiny stand-ins for both instead of installing the real projects.
"""

from __future__ import annotations

import sys
import types

import pytest


# ---------------------------------------------------------------------------
# Fake Telethon
# ---------------------------------------------------------------------------


class FakeStringSession:
    def __init__(self, string: str = "") -> None:
        self._auth_key = None
        self._dc_id = 0
        self._server_address = "0.0.0.0"
        self._port = 443

    @property
    def auth_key(self):
        return self._auth_key

    @auth_key.setter
    def auth_key(self, value):
        self._auth_key = value

    @property
    def dc_id(self):
        return self._dc_id

    @property
    def server_address(self):
        return self._server_address

    @property
    def port(self):
        return self._port


@pytest.fixture
def fake_telethon(monkeypatch):
    telethon = types.ModuleType("telethon")
    telethon.__path__ = []
    sessions = types.ModuleType("telethon.sessions")
    sessions.StringSession = FakeStringSession
    telethon.sessions = sessions
    monkeypatch.setitem(sys.modules, "telethon", telethon)
    monkeypatch.setitem(sys.modules, "telethon.sessions", sessions)
    return sessions


# ---------------------------------------------------------------------------
# Fake CythonX
# ---------------------------------------------------------------------------


class FakeSession:
    def __init__(self, auth_key="auth-key", dc_id=2) -> None:
        self.auth_key = auth_key
        self._dc_id = dc_id
        self._server_address = "149.154.167.51"
        self._port = 443

    @property
    def dc_id(self):
        return self._dc_id


class FakeClient:
    def __init__(self, name: str, auth_key="auth-key") -> None:
        self.name = name
        self.session = FakeSession(auth_key)


@pytest.fixture
def fake_cythonx(monkeypatch):
    package = types.ModuleType("CythonX")
    package.__path__ = []
    configs = types.ModuleType("CythonX.configs")

    class Var:
        pass

    configs.Var = Var
    package.cipherx_bot = FakeClient("cipherx")
    package.asst = FakeClient("asst")
    package.vcClient = None

    monkeypatch.setitem(sys.modules, "CythonX", package)
    monkeypatch.setitem(sys.modules, "CythonX.configs", configs)
    return types.SimpleNamespace(package=package, configs=configs, Var=Var)


# ---------------------------------------------------------------------------
# Global state isolation
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_safetyx_state(monkeypatch):
    """Restore scrubbed values and clear module-level snapshots per test.

    ``monkeypatch`` is requested only to control teardown order: this fixture
    must run ``call_back()`` *before* monkeypatch restores the environment.
    """

    import safety.tools as tools
    from safety._python import refresher

    tools.call_back()
    tools._env_backup.clear()
    tools._var_backup.clear()
    tools._argv.clear()
    tools._dot_env_backup.clear()
    refresher._session.clear()

    yield

    tools.call_back()
    tools._env_backup.clear()
    tools._var_backup.clear()
    tools._argv.clear()
    tools._dot_env_backup.clear()
    refresher._session.clear()
