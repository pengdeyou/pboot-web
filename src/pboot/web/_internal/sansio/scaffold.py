"""Compatibility alias for :mod:`core.sansio.scaffold`.

The scaffold of Pboot 3.x held the routing and hook registration methods
that are now part of :class:`core.Blueprint` and
:class:`core.Pboot`.
"""

from __future__ import annotations

from pboot.web.blueprints import Blueprint as Scaffold

__all__ = ["Scaffold"]
