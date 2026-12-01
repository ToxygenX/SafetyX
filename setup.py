"""Compatibility entry point.

All metadata now lives in ``pyproject.toml``.  This shim keeps
``python setup.py`` (legacy tooling) working.
"""

from setuptools import setup

setup()
