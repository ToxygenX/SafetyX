"""Deprecated compatibility shim.

SafetyX 0.1.x returned ``List`` instances from ``KEEP_SAFE().All``.  The
implementation was broken (``len()`` returned 0, item assignment was a no-op,
mutating methods were mis-declared as properties).  ``KEEP_SAFE().All`` is now
a plain :class:`tuple`.

``List`` remains as an alias so that third-party imports of
``safety._python.builtin.List`` continue to resolve.
"""

List = tuple

__all__ = ["List"]
