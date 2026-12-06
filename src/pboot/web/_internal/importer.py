"""Import helpers, replacing ``werkzeug.utils.import_string``."""

from __future__ import annotations

import typing as t


def import_string(name: str) -> t.Any:
    """Import an object based on a string.

    This is useful if you want to use import paths as endpoints or
    similar.  The string is split at the last dot, everything before is
    imported as a module, everything after is taken as the object name
    inside that module.
    """
    import importlib

    try:
        module_name, obj_name = name.rsplit(".", 1)
    except ValueError:
        raise ImportError(f"{name!r} doesn't look like a module name") from None

    module = importlib.import_module(module_name)

    try:
        return getattr(module, obj_name)
    except AttributeError:
        raise ImportError(
            f"Module {module_name!r} does not define a {obj_name!r} attribute/class"
        ) from None
