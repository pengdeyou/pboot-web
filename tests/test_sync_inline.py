"""``Pboot(sync_inline=True)``：``def`` 处理器直接跑在事件循环上。

默认（线程池）只保证不阻塞事件循环，代价是每请求一次跨线程交接。内联模式把它省掉，
但只在处理器自身不阻塞时才安全，所以要显式打开，并且可以随时用环境变量开关。
"""

from __future__ import annotations

import asyncio
import threading

import pytest

from pboot import Pboot
from pboot.web._syncmode import set_sync_inline, sync_inline
from pboot.web.testclient import TestClient


@pytest.fixture(autouse=True)
def _reset_mode():  # type: ignore[no-untyped-def]
    set_sync_inline(False)
    yield
    set_sync_inline(False)


def _build_app(**kwargs: object) -> tuple[Pboot, dict[str, object]]:
    seen: dict[str, object] = {}
    app = Pboot(**kwargs)  # type: ignore[arg-type]

    @app.get("/probe")
    def probe():  # type: ignore[no-untyped-def]
        seen["thread"] = threading.get_ident()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            seen["loop"] = False
        else:
            seen["loop"] = True
        return {"ok": True}

    return app, seen


def test_sync_handler_defaults_to_worker_thread() -> None:
    app, seen = _build_app()
    client = TestClient(app)
    response = client.get("/probe")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert seen["loop"] is False
    assert seen["thread"] != threading.get_ident()


def test_sync_inline_runs_handler_on_the_event_loop() -> None:
    app, seen = _build_app(sync_inline=True)
    assert app.sync_inline is True
    assert sync_inline() is True
    client = TestClient(app)
    response = client.get("/probe")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    # 内联执行时处理器就在事件循环里跑（线程池模式下拿不到 running loop）
    assert seen["loop"] is True


def test_sync_inline_keeps_the_response_identical() -> None:
    async_app = Pboot(sync_inline=True)

    @async_app.get("/both")
    def handler(item_id: int = 7):  # type: ignore[no-untyped-def]
        return {"item_id": item_id, "tags": ["a", "b"]}

    inline_body = TestClient(async_app).get("/both?item_id=9").json()

    set_sync_inline(False)
    pool_app = Pboot()

    @pool_app.get("/both")
    def handler2(item_id: int = 7):  # type: ignore[no-untyped-def]
        return {"item_id": item_id, "tags": ["a", "b"]}

    pool_body = TestClient(pool_app).get("/both?item_id=9").json()
    assert inline_body == pool_body == {"item_id": 9, "tags": ["a", "b"]}


def test_sync_inline_respects_exceptions() -> None:
    app = Pboot(sync_inline=True)

    @app.get("/boom")
    def boom():  # type: ignore[no-untyped-def]
        raise ValueError("kaboom")

    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/boom").status_code == 500


def test_env_var_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PBOOT_SYNC_INLINE", "1")
    assert Pboot().sync_inline is True
    monkeypatch.setenv("PBOOT_SYNC_INLINE", "0")
    assert Pboot().sync_inline is False
