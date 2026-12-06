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

-   Test suite: 420 passed, 3 skipped on Python 3.13.

_This changelog starts at the current major release; earlier numbering is retired._
