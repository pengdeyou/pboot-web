"""The version of Pboot.

Kept in its own module so that both the package metadata and the
application class can use it without circular imports.

The installed distribution metadata is the source of truth; the literal below
is only the fallback for a source checkout that was never installed, so the two
can no longer drift apart the way they did between 6.4.1 and 6.4.2, where the
wheel was built as 6.4.1 because this file was not bumped alongside
``pyproject.toml``.
"""

from __future__ import annotations

try:
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as _dist_version
except ImportError:  # pragma: no cover - Python < 3.8
    __version__ = "7.0.0"
else:
    try:
        __version__ = _dist_version("pboot-web")
    except PackageNotFoundError:
        __version__ = "7.0.0"
