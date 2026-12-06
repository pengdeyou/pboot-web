"""跑通 examples/blog 示例的完整流程。

这个测试同时是示例应用的验收用例：任何一步跑不通，说明示例或框架有问题。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from examples.blog.app import create_app  # noqa: E402
from examples.blog.store import hash_password, verify_password  # noqa: E402


@pytest.fixture()
def app(tmp_dir):
    application = create_app(
        db_path=":memory:",
        upload_folder=str(tmp_dir / "uploads"),
        testing=True,
    )
    store = application.state.store
    store.create_user("alice", "secret")
    yield application
    store.close()


@pytest.fixture()
def client(app):
    with app.test_client() as c:
        yield c


def test_password_hashing() -> None:
    hashed = hash_password("secret")
    assert hashed != "secret"
    assert verify_password("secret", hashed)
    assert not verify_password("wrong", hashed)


def test_index_page(client) -> None:
    resp = client.get("/blog/")
    assert resp.status_code == 200
    assert "Pboot 博客" in resp.text
    assert "还没有文章" in resp.text


def test_static_file_is_served(client) -> None:
    resp = client.get("/static/style.css")
    assert resp.status_code == 200
    assert "--accent" in resp.text


def test_login_page_and_flow(client) -> None:
    resp = client.get("/auth/login")
    assert resp.status_code == 200
    assert "登录" in resp.text

    resp = client.post("/auth/login", data={"username": "alice", "password": "bad"})
    assert resp.status_code == 200
    assert "用户名或密码不正确" in resp.text

    resp = client.post(
        "/auth/login",
        data={"username": "alice", "password": "secret"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "欢迎回来" in resp.text


def test_create_post_requires_login(client) -> None:
    resp = client.post(
        "/blog/posts",
        data={"title": "T", "content": "C"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "请先登录" in resp.text


def test_create_and_view_post(client) -> None:
    client.post("/auth/login", data={"username": "alice", "password": "secret"})

    resp = client.post(
        "/blog/posts",
        data={"title": "第一篇", "content": "正文内容"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "第一篇" in resp.text

    resp = client.get("/blog/posts/1")
    assert resp.status_code == 200
    assert "正文内容" in resp.text


def test_upload_image(client) -> None:
    client.post("/auth/login", data={"username": "alice", "password": "secret"})

    resp = client.post(
        "/blog/posts",
        data={"title": "带图", "content": "正文"},
        files={"image": ("cover.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "带图" in resp.text

    upload_dir = client.app.config["UPLOAD_FOLDER"]
    assert os.path.isfile(os.path.join(upload_dir, "cover.png"))


def test_missing_post_renders_404_page(client) -> None:
    resp = client.get("/blog/posts/999")
    assert resp.status_code == 404
    assert "404" in resp.text


def test_unknown_path_renders_404_page(client) -> None:
    resp = client.get("/nope")
    assert resp.status_code == 404
    assert "找不到" in resp.text


def test_json_api_crud(client) -> None:
    resp = client.post(
        "/api/posts",
        json={"title": "API 文章", "content": "内容", "author": "bob"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "API 文章"
    post_id = data["id"]

    resp = client.get(f"/api/posts/{post_id}")
    assert resp.status_code == 200
    assert resp.json()["author"] == "bob"

    resp = client.get("/api/posts")
    assert resp.status_code == 200
    assert len(resp.json()) == 1

    resp = client.get("/api/posts/999")
    assert resp.status_code == 404


def test_json_api_validation_error(client) -> None:
    resp = client.post("/api/posts", json={"title": "", "content": "x"})
    assert resp.status_code == 422


def test_json_api_requires_token_to_delete(client) -> None:
    resp = client.post(
        "/api/posts",
        json={"title": "T", "content": "C", "author": "bob"},
    )
    post_id = resp.json()["id"]

    resp = client.delete(f"/api/posts/{post_id}")
    assert resp.status_code == 401

    resp = client.post("/api/login", json={"username": "alice", "password": "secret"})
    assert resp.status_code == 200
    token = resp.json()["token"]

    resp = client.delete(f"/api/posts/{post_id}", headers={"X-Token": token})
    assert resp.status_code == 200
    assert resp.json() == {"deleted": True}


def test_openapi_documents_api_only(client) -> None:
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    assert "/api/posts" in schema["paths"]
    assert "/blog/posts" not in schema["paths"]


def test_after_request_header(client) -> None:
    resp = client.get("/blog/")
    assert resp.headers.get("X-Powered-By") == "Pboot"


def test_sse_stream(client) -> None:
    resp = client.get("/api/stream")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "data:" in resp.text


def test_websocket_echo(client) -> None:
    with client.websocket_connect("/api/ws") as ws:
        ws.send_text("hi")
        assert ws.receive_text() == "echo: hi"


def test_download_attachment(client) -> None:
    resp = client.get("/blog/export")
    assert resp.status_code == 200
    assert "attachment" in resp.headers.get("content-disposition", "")
