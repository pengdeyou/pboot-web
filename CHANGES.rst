Version 7.0.2
-------------

-   ``[rsgi]`` extra now asks for ``pboot>=7.0.1``: the 7.0.0 upload still
    carried the pre-fork ``pboot.server`` module layout, so its ``pboot``
    command could not start the RSGI server.

Version 7.0.1
-------------

-   Dependency floors follow the first releases that actually ship the ``pboot``
    layout: ``pboot-aio>=5.0.1``, ``pboot-cli>=2.0.1``, ``pboot-validator>=3.0.2``
    (which in turn needs ``pboot-validator-core>=3.0.1``). The 5.0.0 / 2.0.0 /
    3.0.0 uploads still installed into ``pboot_web.`` and could not be imported.

Version 7.0.0
-------------

-   Distribution ``pboot-web``, import package ``pboot``: ``from pboot import
    Pboot``. The console script is ``pboot-web run``; the ``pboot`` name on PyPI
    belongs to the server package, so the two install side by side.

-   RSGI is a first-class interface alongside ASGI: ``Pboot`` implements the
    native ``__rsgi__`` entry point, and the request/response objects expose
    byte-level accessors that skip the str<->bytes round trip when the server
    offers them.

-   The stack is entirely in-house: ``pboot-kernel`` 4.0, ``pboot-typing`` 2.0,
    ``pboot-view`` 5.0, ``pboot-validator`` 3.0, ``pboot-aio`` 5.0 and
    ``pboot-cli`` 2.0.

-   ``json_bytes_response()``: turn an already-serialized JSON ``bytes`` body
    into a response without re-encoding it. The result is the same
    ``_FastJSONResponse`` the router's JSON shortcut uses, so on RSGI it still
    goes out through the single ``response_json`` FFI call. Meant for native
    fast paths (``pbatis.core``) that produce JSON bytes in Rust.

-   Test suite: 427 passed, 3 skipped on Python 3.13.

_This changelog starts at the current major release; earlier numbering is retired._
