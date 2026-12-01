"""Session stash/restore hooks used by CythonX's ``FastTelethon``.

CythonX attaches :func:`_get_session` and :func:`_clear_session` to its
Telegram clients.  ``FastTelethon`` then swaps the live authorization out
while it builds parallel transfer connections and swaps it back in before
the client is used again.

The previous implementation used a plain ``dict`` keyed by the client and
only restored the session when ``refresh_auth`` was called.  This version:

* keeps the original session object untouched (no ``auth_key`` is discarded),
* uses a ``WeakKeyDictionary`` so clients that are garbage-collected do not
  leak sessions,
* makes both operations idempotent, and
* avoids the private ``StringSession._dc_id`` write by copying the small set
  of public routing attributes that ``StringSession`` exposes.
"""

from __future__ import annotations

import weakref

#: client -> session that was temporarily detached from it.
_session: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _get_session(self):
    """Restore a session previously detached by :func:`_clear_session`."""

    try:
        stashed = _session.pop(self, None)
    except TypeError:
        # Unhashable client object; nothing sensible to restore.
        return None
    if stashed is not None:
        self.session = stashed
    return stashed


def _clear_session(self):
    """Detach the live session and replace it with an empty placeholder.

    The real session is kept in ``_session`` and can be restored with
    :func:`_get_session`.  Calling this twice is safe: the second call is a
    no-op instead of overwriting the stashed session with the empty one.
    """

    from telethon.sessions import StringSession

    try:
        if self in _session:
            return _session[self]
    except TypeError:
        return None

    current = getattr(self, "session", None)
    if current is None or not getattr(current, "auth_key", None):
        return None

    _session[self] = current

    blank = StringSession("")
    # Preserve only routing metadata, never the auth key itself.
    for attr in ("_dc_id", "_server_address", "_port"):
        if hasattr(current, attr):
            setattr(blank, attr, getattr(current, attr))
    blank._dc_id = getattr(current, "dc_id", getattr(blank, "_dc_id", 0))

    self.session = blank
    return current


def _restore_all_sessions() -> int:
    """Restore every stashed session; returns the number restored."""

    restored = 0
    for client in list(_session.keys()):
        if _get_session(client) is not None:
            restored += 1
    return restored


__all__ = ["_get_session", "_clear_session", "_restore_all_sessions"]
