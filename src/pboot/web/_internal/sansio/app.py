"""Compatibility alias for :mod:`core._internal.sansio.app`.

Pboot 4.0 merged the sans-IO layer into the application class, see
:mod:`core._internal.flask_compat` for the Flask style application API.
"""

from __future__ import annotations

from ..applications import Pboot as App

__all__ = ["App"]
