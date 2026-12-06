"""The ``pboot`` command line interface.

The implementation lives in the ``pboot-cli`` distribution, which is imported
as :mod:`pboot.cli`. This module keeps the historical import path working for
applications and tests that reached into ``pboot.web.cli``.
"""

from __future__ import annotations

from pboot.cli import *  # noqa: F401,F403
from pboot.cli import __all__ as _cli_all

__all__ = list(_cli_all)
