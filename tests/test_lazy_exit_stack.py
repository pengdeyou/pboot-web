"""``AsyncExitStackMiddleware`` 惰性建栈后的收尾语义。

中间件现在只在 scope 里放一个 ``None`` 占位，真正需要收尾文件时由路由处理器
自己建栈。这里确认两条路径都还是关得住：正常响应、以及处理器内部抛异常。
"""

import pytest

from pboot import File, Pboot, Request, UploadFile
from pboot.web.testclient import TestClient


def test_upload_file_closed_after_response():
    app = Pboot(flask_context=False)
    seen = {}

    @app.post("/upload")
    async def upload(f: UploadFile = File(...)):
        seen["file"] = f.file
        return {"name": f.filename}

    with TestClient(app) as client:
        r = client.post("/upload", files={"f": ("a.txt", b"hello", "text/plain")})
        assert r.status_code == 200
        assert r.json() == {"name": "a.txt"}

    assert seen["file"].closed


def test_upload_file_closed_when_handler_raises():
    app = Pboot(flask_context=False)
    seen = {}

    @app.post("/upload")
    async def upload(f: UploadFile = File(...)):
        seen["file"] = f.file
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.post("/upload", files={"f": ("a.txt", b"hello", "text/plain")})
        assert r.status_code == 500

    assert seen["file"].closed


def test_plain_route_leaves_no_stack():
    """普通路由不该为了收尾文件付出建栈成本。"""
    app = Pboot(flask_context=False)
    captured = {}

    @app.get("/ok")
    async def ok(request: Request):
        captured["value"] = request.scope["pboot_middleware_astack"]
        return {"ok": True}

    with TestClient(app) as client:
        assert client.get("/ok").json() == {"ok": True}

    assert captured["value"] is None


@pytest.mark.parametrize("path", ["/ok"])
def test_stack_absent_does_not_break_flow(path):
    app = Pboot(flask_context=False)

    @app.get("/ok")
    async def ok():
        return {"ok": True}

    with TestClient(app) as client:
        assert client.get(path).status_code == 200
