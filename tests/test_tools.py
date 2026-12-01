from __future__ import annotations

import os
import py_compile
import re
import sys
import tempfile
import warnings

import pytest

import safety.tools as tools
from safety._python import refresher


SECRET_VALUES = {
    "BOT_TOKEN": "bot-secret",
    "SESSION": "session-secret",
    "REDIS_URI": "redis://:redis-secret@example.invalid:6379",
    "MONGO_URI": "mongodb://mongo-secret",
    "MY_PLUGIN_TOKEN": "plugin-secret",
    "OPENAI_API_KEY": "sk-secret",
}


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    [
        "BOT_TOKEN",
        "MY_PLUGIN_TOKEN",
        "OPENAI_API_KEY",
        "REDIS_URI",
        "DATABASE_URL",
        "MU_ASST_SESSION",
        "SOME_PASSWORD",
        "AWS_SECRET_ACCESS_KEY",
        "X_COOKIES",
        "MYSQL_DSN",
        "API_ID",
        "API_HASH",
    ],
)
def test_is_secret_env_key_positive(key):
    assert tools.is_secret_env_key(key) is True


@pytest.mark.parametrize(
    "key",
    ["PATH", "HOME", "LANG", "TERM", "PYTHONPATH", "CIPHERX", "GIT_REPO_NAME", ""],
)
def test_is_secret_env_key_negative(key):
    assert tools.is_secret_env_key(key) is False


# ---------------------------------------------------------------------------
# Environment scrubbing
# ---------------------------------------------------------------------------


def test_cleanup_scrubs_and_restores_environment(monkeypatch, fake_cythonx):
    for key, value in SECRET_VALUES.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("PATH", "/usr/bin")

    tools.cleanup_cache()

    for key in SECRET_VALUES:
        assert key not in os.environ, key
    assert os.environ["PATH"] == "/usr/bin"

    tools.call_back()

    for key, value in SECRET_VALUES.items():
        assert os.environ[key] == value


def test_cleanup_is_idempotent_and_keeps_original_snapshot(monkeypatch, fake_cythonx):
    monkeypatch.setenv("BOT_TOKEN", "original")
    tools.cleanup_cache()

    # A plugin or the platform re-populates the variable between calls.
    monkeypatch.setenv("BOT_TOKEN", "changed")
    tools.cleanup_cache()

    tools.call_back()
    assert os.environ["BOT_TOKEN"] == "original"


def test_cleanup_without_cythonx_still_scrubs(monkeypatch):
    monkeypatch.setitem(sys.modules, "CythonX", None)
    monkeypatch.setitem(sys.modules, "CythonX.configs", None)
    monkeypatch.setenv("BOT_TOKEN", "standalone")

    tools.cleanup_cache()

    assert "BOT_TOKEN" not in os.environ
    tools.call_back()
    assert os.environ["BOT_TOKEN"] == "standalone"


def test_call_back_is_safe_without_snapshot():
    tools.call_back()
    tools.call_back()


def test_call_back_restores_empty_values(monkeypatch, fake_cythonx):
    monkeypatch.setenv("BOT_TOKEN", "")
    tools.cleanup_cache()
    assert "BOT_TOKEN" not in os.environ
    tools.call_back()
    assert os.environ["BOT_TOKEN"] == ""


# ---------------------------------------------------------------------------
# Var scrubbing
# ---------------------------------------------------------------------------


def test_var_scrub_and_restore(fake_cythonx):
    Var = fake_cythonx.Var
    Var.SESSION = "session"
    Var.BOT_TOKEN = "bot"
    Var.REDIS_URI = "redis://example"
    Var.API_ID = 12345
    Var.API_HASH = "api-hash"

    tools.cleanup_cache()

    assert Var.SESSION == ""
    assert Var.BOT_TOKEN == ""
    assert Var.REDIS_URI == ""
    # Needed if a plugin creates another Telethon client at runtime.
    assert Var.API_ID == 12345
    assert Var.API_HASH == "api-hash"

    tools.call_back()

    assert Var.SESSION == "session"
    assert Var.BOT_TOKEN == "bot"
    assert Var.REDIS_URI == "redis://example"
    assert Var.API_ID == 12345
    assert Var.API_HASH == "api-hash"


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------


def test_cleanup_installs_hooks_without_clearing_sessions(fake_cythonx):
    client = fake_cythonx.package.cipherx_bot
    original = client.session

    tools.cleanup_cache()

    assert client.session is original
    assert client.session.auth_key == "auth-key"
    assert client.refresh_auth is refresher._get_session
    assert client.clear_auth is refresher._clear_session


def test_cleanup_can_clear_sessions_on_request(fake_cythonx, fake_telethon):
    client = fake_cythonx.package.cipherx_bot
    original = client.session

    tools.cleanup_cache(clear_sessions=True)

    assert client.session is not original
    assert client.session.auth_key is None
    assert client.session.dc_id == original.dc_id

    client.refresh_auth(client)
    assert client.session is original


def test_cleanup_clears_sessions_from_environment(fake_cythonx, fake_telethon, monkeypatch):
    monkeypatch.setenv("SAFETYX_CLEAR_SESSIONS", "1")
    client = fake_cythonx.package.cipherx_bot

    tools.cleanup_cache()

    assert client.session.auth_key is None


def test_cleanup_ignores_non_client_entries(fake_cythonx):
    # ``vcClient`` is None in the fixture and ``ultroid_bot`` is absent.
    tools.cleanup_cache()
    assert tools._client_candidates() == [
        fake_cythonx.package.cipherx_bot,
        fake_cythonx.package.asst,
    ]


# ---------------------------------------------------------------------------
# KEEP_SAFE
# ---------------------------------------------------------------------------


def test_keep_safe_all_is_immutable_tuple():
    guard = tools.KEEP_SAFE()
    assert isinstance(guard.All, tuple)
    assert len(guard.All) >= 30
    with pytest.raises(TypeError):
        guard.All[0] = "changed"


def test_keep_safe_all_patterns_compile():
    for pattern in tools.KEEP_SAFE().All:
        re.compile(pattern)


@pytest.mark.parametrize(
    "text",
    [
        "await get_me()",
        "await get_me ()",
        'await get_entity("me")',
        "await get_entity ( 'me' )",
        "os.system('rm -rf /')",
        "subprocess.run(cmd)",
        "exec('print(1)')",
        "await aexec('print(1)')",
        "open('.env').read()",
        "await locals()",
        "client.session.save()",
        "session.auth_key.key",
    ],
)
def test_keep_safe_matches_dangerous_code(text):
    assert tools.KEEP_SAFE().matches(text) is True
    assert tools.KEEP_SAFE().match(text) is not None
    assert tools.KEEP_SAFE().find(text)


@pytest.mark.parametrize(
    "text",
    [
        "osXsystem('rm -rf /')",
        "execute_code()",
        "subprocessXrun(cmd)",
        "get_meme()",
        "open('xenv').read()",
        "print('hello')",
    ],
)
def test_keep_safe_ignores_benign_code(text):
    assert tools.KEEP_SAFE().matches(text) is False
    assert tools.KEEP_SAFE().match(text) is None
    assert tools.KEEP_SAFE().find(text) == []


def test_keep_safe_accepts_extra_patterns():
    guard = tools.KEEP_SAFE(extra=[r"\bdangerous_call\b"])
    assert guard.matches("dangerous_call()")
    assert r"\bdangerous_call\b" in guard.Regex


def test_keep_safe_handles_non_strings():
    guard = tools.KEEP_SAFE()
    assert guard.matches(None) is False
    assert guard.match(123) is None
    assert guard.find([]) == []


def test_star_import_contract():
    namespace = {}
    exec("from safety.tools import *", namespace)  # noqa: S102 - intentional
    assert {"KEEP_SAFE", "cleanup_cache", "call_back"} <= set(namespace)


def test_builtin_list_alias_is_tuple():
    from safety._python.builtin import List

    assert List is tuple


def test_sources_compile_without_syntax_warnings():
    source = os.path.join(os.path.dirname(tools.__file__), "..", "tools", "__init__.py")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with tempfile.TemporaryDirectory() as tmp:
            py_compile.compile(
                os.path.abspath(source),
                cfile=os.path.join(tmp, "tools.pyc"),
                doraise=True,
            )
