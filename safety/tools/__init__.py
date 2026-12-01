"""SafetyX runtime helpers for CythonX / Megatron.

The module is imported by CythonX with ``from safety.tools import *``.  Only
three public names are exported so that star-import does not pollute the
CythonX namespace:

``KEEP_SAFE``
    Read-only registry of sensitive/dangerous tokens plus a regex matcher.

``cleanup_cache``
    Install Telethon session hooks and remove credentials from the process
    environment (and from ``CythonX.configs.Var``) after startup.

``call_back``
    Restore everything ``cleanup_cache`` removed.  CythonX calls this before
    restarting or soft-updating itself.

Importing this module never imports CythonX or Telethon, which keeps it usable
in standalone tools and in the test suite.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Dict, Iterable, List, NoReturn, Optional, Tuple

from .._python.refresher import _clear_session, _get_session

__all__ = ["KEEP_SAFE", "cleanup_cache", "call_back"]


# ---------------------------------------------------------------------------
# Secret registry
# ---------------------------------------------------------------------------

#: Environment variables that are always treated as credentials.
#:
#: This is a superset of Megatron's ``plugins/_mu/deploy.py`` guard list and
#: of the keys used by built-in plugins.  Keys not listed here are still
#: caught by :func:`is_secret_env_key` when their name contains a sensitive
#: component (``*_TOKEN``, ``*_API_KEY``, ``*_PASSWORD``, ``*_SESSION``, ...).
SECRET_ENV_KEYS = frozenset(
    {
        "API_ID",
        "API_HASH",
        "SESSION",
        "VCSESSION",
        "VC_SESSION",
        "BOT_TOKEN",
        "LOG_CHANNEL",
        "REDIS_URI",
        "REDIS_URL",
        "REDIS_PASSWORD",
        "REDISPASSWORD",
        "REDISHOST",
        "REDISPORT",
        "REDISUSER",
        "REDIS_DB",
        "MONGO_URI",
        "DATABASE_URL",
        "CIPHERX_DB_NAME",
        "HEROKU_API",
        "HEROKU_API_KEY",
        "HEROKU_APP_NAME",
        "OWNER_ID",
        "SUDOS",
        "FULLSUDO",
        "BOTMODE",
        "DUAL_MODE",
        "USER_MODE",
        "EXCLUDE_OFFICIAL",
        "MU_USER_ID",
        "MU_INSTANCE",
        "MU_DOTENV",
        "MU_ASST_SESSION",
        "MU_REDIS_KEY_PREFIX",
        "MU_SESSION_DIR",
        "MU_ENCRYPTION_KEY",
        "MANAGE_ENCRYPTION_KEY",
        "INSTA_PASSWORD",
        "INSTA_SET",
        "OPENAI_API_KEY",
        "DEEP_AI",
        "LYDIA_API",
        "OCR_SPACE_API_KEY",
        "REM_BG_API_KEY",
        "GOOGLE_TRANSLATE_API_KEY",
        "GITHUB_ACCESS_TOKEN",
        "HF_TOKEN",
        "HUGGING_TOKEN",
        "ARTEMIS_TOKEN",
        "YTDL_COOKIES",
        "IG_COOKIES",
    }
)

#: ``Var`` attributes that hold credentials.  ``API_ID`` / ``API_HASH`` are
#: intentionally excluded: they are required if a plugin creates another
#: Telethon client at runtime (``UltroidClient`` falls back to ``Var``).
_VAR_SECRET_KEYS = frozenset(
    {
        "BOT_TOKEN",
        "SESSION",
        "VC_SESSION",
        "REDIS_URI",
        "REDIS_URL",
        "REDIS_PASSWORD",
        "REDISPASSWORD",
        "MONGO_URI",
        "DATABASE_URL",
        "HEROKU_API",
        "HEROKU_API_KEY",
    }
)

_SECRET_NAME_PARTS = frozenset(
    {
        "TOKEN",
        "SECRET",
        "PASSWORD",
        "PASSWD",
        "API_KEY",
        "APIKEY",
        "PRIVATE_KEY",
        "ACCESS_KEY",
        "AUTH_KEY",
        "COOKIE",
        "COOKIES",
        "CREDENTIAL",
        "CREDENTIALS",
        "SESSION",
    }
)
_SECRET_NAME_SUFFIXES = ("_URI", "_URL", "_DSN")


def is_secret_env_key(key: str) -> bool:
    """Return ``True`` when *key* looks like it holds a credential."""

    if not key:
        return False
    name = key.upper()
    if name in SECRET_ENV_KEYS:
        return True
    parts = name.split("_")
    if any(part in _SECRET_NAME_PARTS for part in parts):
        return True
    return name.endswith(_SECRET_NAME_SUFFIXES)


# ---------------------------------------------------------------------------
# Backup state
# ---------------------------------------------------------------------------

_env_backup: Dict[str, str] = {}
_var_backup: Dict[str, object] = {}
_argv: List[List[str]] = []
_dot_env_backup: Dict[str, str] = {}


def bring_back_dot_env() -> None:
    """Write back a captured ``.env`` file, if one was captured.

    Kept for backwards compatibility.  ``cleanup_cache`` no longer removes
    ``.env`` because doing so made restarts lossy; nothing currently populates
    ``_dot_env_backup``.
    """

    if _dot_env_backup:
        with open(".env", "w", encoding="utf-8") as file:
            file.write(_dot_env_backup["_"])


def sys_exit(useless: int = 0) -> NoReturn:
    """Flush any captured dotenv file and exit hard."""

    bring_back_dot_env()
    print("Exiting System")
    os._exit(useless or 0)


# ---------------------------------------------------------------------------
# Environment / Var scrubbing
# ---------------------------------------------------------------------------

def os_stuff() -> List[str]:
    """Remove credential-looking variables from ``os.environ``.

    Returns the names that are currently absent because of SafetyX.  Values
    are snapshotted first so :func:`call_back` can restore them.
    """

    scrubbed: List[str] = []
    for key in list(os.environ):
        if not is_secret_env_key(key):
            continue
        if key not in _env_backup:
            _env_backup[key] = os.environ[key]
        os.environ.pop(key, None)
        scrubbed.append(key)
    return scrubbed


def scrub_environment() -> List[str]:
    """Alias for :func:`os_stuff` (clearer name for new callers)."""

    return os_stuff()


def _scrub_var() -> List[str]:
    """Blank credential attributes on ``CythonX.configs.Var``."""

    try:
        from CythonX.configs import Var
    except Exception:
        return []

    scrubbed: List[str] = []
    for key in _VAR_SECRET_KEYS:
        if not hasattr(Var, key):
            continue
        if key not in _var_backup:
            _var_backup[key] = getattr(Var, key)
        try:
            setattr(Var, key, "")
        except Exception:
            pass
        scrubbed.append(key)
    return scrubbed


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

def _client_candidates() -> List[object]:
    """Return the CythonX clients that should receive session hooks."""

    try:
        import CythonX
    except Exception:
        return []

    clients: List[object] = []
    seen = set()
    for name in ("cipherx_bot", "ultroid_bot", "asst", "vcClient"):
        client = getattr(CythonX, name, None)
        if client is None or id(client) in seen:
            continue
        seen.add(id(client))
        clients.append(client)
    return clients


def _install_session_hooks(clients: Iterable[object]) -> None:
    for client in clients:
        try:
            setattr(client, "refresh_auth", _get_session)
            setattr(client, "clear_auth", _clear_session)
        except Exception:
            # A read-only client attribute is not fatal; scrubbing still runs.
            pass


def cleanup_cache(what_u_doing_here=None, *, clear_sessions: Optional[bool] = None):
    """Prepare the process for running untrusted plugin code.

    Parameters
    ----------
    what_u_doing_here:
        Ignored.  Kept for backwards compatibility.
    clear_sessions:
        When ``True``, immediately detach the live Telethon sessions.  When
        ``False`` the hooks are only installed (the safe default).  When
        ``None``, the ``SAFETYX_CLEAR_SESSIONS`` environment variable decides;
        it defaults to ``False``.

    CythonX calls this *after* clients and the database have been created.
    Detaching sessions here used to leave every client without an auth key
    until ``FastTelethon`` happened to restore it, so it is now opt-in.
    """

    clients = _client_candidates()
    _install_session_hooks(clients)

    if clear_sessions is None:
        clear_sessions = os.environ.get("SAFETYX_CLEAR_SESSIONS", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
    if clear_sessions:
        for client in clients:
            try:
                _clear_session(client)
            except Exception:
                pass

    os_stuff()
    _scrub_var()

    _argv.append(list(sys.argv))
    if len(sys.argv) > 1:
        sys.argv = [sys.argv[0], sys.argv[-1]]
    return None


def call_back() -> None:
    """Restore every value removed by :func:`cleanup_cache`.

    Safe to call repeatedly.  Used by CythonX before restart/update so the
    replacement process inherits the original credentials.
    """

    if _argv:
        sys.argv = _argv[0]

    for key, value in _env_backup.items():
        os.environ[key] = value
    _env_backup.clear()

    if _var_backup:
        try:
            from CythonX.configs import Var
        except Exception:
            Var = None
        if Var is not None:
            for key, value in _var_backup.items():
                try:
                    setattr(Var, key, value)
                except Exception:
                    pass
        _var_backup.clear()


# ---------------------------------------------------------------------------
# Dangerous-token registry
# ---------------------------------------------------------------------------

_ALL_TOKENS: Tuple[str, ...] = (
    "_ignore_eval",
    "SESSION",
    "BOT_TOKEN",
    "VC_SESSION",
    "DeleteAccountRequest",
    "HEROKU_API",
    "base64",
    "bash",
    "call_back",
    "get_me",
    "get_entity",
    "exec",
    "phone",
    "REDIS_PASSWORD",
    "load_addons",
    "load_other_plugins",
    "os.system",
    "subprocess",
    "await locals()",
    "aexec",
    ".session.save()",
    ".auth_key.key",
    "INSTA_PASSWORD",
    "INSTA_SET",
    "SUDOS",
    "FULLSUDO",
    "KEEP_SAFE",
    ".flushall",
    "_get_sys",
    ".env",
    "DEVLIST",
)

# Tightened patterns used by ``KEEP_SAFE().matches()``.  Unlike the legacy
# substring list, these do not flag ``osXsystem`` / ``execute_code`` and do
# match whitespace variants such as ``get_me ()``.
_KEEP_SAFE_REGEX: Tuple[str, ...] = (
    r"\b_ignore_eval\b",
    r"\b(?:VC_)?SESSION\b",
    r"\bBOT_TOKEN\b",
    r"\bDeleteAccountRequest\b",
    r"\bHEROKU_API\b",
    r"\bbase64\b",
    r"\bbash\b",
    r"\bcall_back\b",
    r"\bget_me\s*\(",
    r"\bget_entity\s*\(\s*(['\"])me\1\s*\)",
    r"\bexec\s*\(",
    r"\baexec\b",
    r"\bphone\b",
    r"\bREDIS_PASSWORD\b",
    r"\bload_addons\b",
    r"\bload_other_plugins\b",
    r"\bos\.system\s*\(",
    r"\bsubprocess\b",
    r"\bawait\s+locals\s*\(",
    r"\.session\.save\s*\(",
    r"\.auth_key\.key\b",
    r"\bINSTA_PASSWORD\b",
    r"\bINSTA_SET\b",
    r"\bSUDOS\b",
    r"\bFULLSUDO\b",
    r"\bKEEP_SAFE\b",
    r"\.flushall\b",
    r"\b_get_sys\b",
    r"(?<![\w.])\.env\b",
    r"\bDEVLIST\b",
)


_KEEP_SAFE_COMPILED: Tuple["re.Pattern[str]", ...] = tuple(
    re.compile(pattern) for pattern in _KEEP_SAFE_REGEX
)


class KEEP_SAFE:
    """Read-only registry of sensitive constructs.

    ``All`` keeps the historical, literal-friendly entries so old callers that
    do ``item in text`` keep working.  New callers should use
    :meth:`matches`, which applies the tightened regex list.

    Instances are immutable and re-usable::

        guard = KEEP_SAFE()
        if guard.matches(user_code):
            ...
    """

    _all = _ALL_TOKENS
    _patterns = _KEEP_SAFE_REGEX

    def __init__(self, extra: Iterable[str] = ()) -> None:
        extra = tuple(str(pattern) for pattern in extra)
        self._extra = extra
        self._compiled_extra = tuple(re.compile(pattern) for pattern in extra)
        self._compiled = _KEEP_SAFE_COMPILED + self._compiled_extra

    @property
    def All(self) -> Tuple[str, ...]:
        """Legacy literal-friendly token list (immutable tuple)."""

        return self._all

    @property
    def Regex(self) -> Tuple[str, ...]:
        """Tightened regular-expression patterns."""

        return self._patterns + self._extra

    def matches(self, text: str) -> bool:
        """Return ``True`` when *text* contains a blocked construct."""

        if not isinstance(text, str):
            return False
        return any(pattern.search(text) for pattern in self._compiled)

    def match(self, text: str) -> Optional[str]:
        """Return the first matching pattern string, or ``None``."""

        if not isinstance(text, str):
            return None
        for pattern in self._compiled:
            if pattern.search(text):
                return pattern.pattern
        return None

    def find(self, text: str) -> List[str]:
        """Return every matching pattern string."""

        if not isinstance(text, str):
            return []
        return [
            pattern.pattern for pattern in self._compiled if pattern.search(text)
        ]

    # ``search`` reads naturally for callers migrating from ``re.search``.
    search = matches

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"KEEP_SAFE(patterns={len(self.Regex)})"
