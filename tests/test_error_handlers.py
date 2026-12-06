import pytest


def test_errorhandler_by_code(app, client):
    @app.errorhandler(404)
    async def not_found(exc):
        return {"error": "not found"}, 404

    rv = client.get("/missing")
    assert rv.status_code == 404
    assert rv.json() == {"error": "not found"}


def test_errorhandler_for_exception_class(app, client):
    @app.errorhandler(ValueError)
    async def value_error(exc):
        return {"error": str(exc)}, 400

    @app.route("/boom")
    async def boom():
        raise ValueError("bad value")

    rv = client.get("/boom")
    assert rv.status_code == 400
    assert rv.json() == {"error": "bad value"}


def test_errorhandler_without_arguments(app, client):
    @app.errorhandler(404)
    async def not_found():
        return "not found", 404

    assert client.get("/missing").data == b"not found"


def test_register_error_handler(app, client):
    async def not_found(exc):
        return "custom", 404

    app.register_error_handler(404, not_found)

    assert client.get("/missing").data == b"custom"


def test_abort_in_view_raises_404(app, client):
    from pboot import abort

    @app.route("/abort")
    async def do_abort():
        abort(404, "gone")

    rv = client.get("/abort")
    assert rv.status_code == 404
    # Flask 风格的路由返回 HTML 错误页，和 Flask 一致
    assert rv.headers["content-type"].startswith("text/html")
    assert "gone" in rv.text


def test_abort_in_fastapi_style_view_returns_json(app, client):
    """FastAPI 风格的路由仍然返回 JSON 错误。"""
    from pboot import HTTPException

    @app.get("/abort")
    async def do_abort():
        raise HTTPException(status_code=404, detail="gone")

    rv = client.get("/abort")
    assert rv.status_code == 404
    assert rv.json() == {"detail": "gone"}


def test_http_exception_detail(app, client):
    from pboot import abort

    @app.route("/abort")
    async def do_abort():
        abort(400, "invalid")

    rv = client.get("/abort")
    assert rv.status_code == 400
    assert rv.headers["content-type"].startswith("text/html")
    assert "invalid" in rv.text


def test_unhandled_exception_is_500(app, client):
    @app.route("/boom")
    async def boom():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        client.get("/boom")


def test_error_handler_for_status_code_500(app, client):
    @app.errorhandler(500)
    async def server_error(exc):
        return "error", 500

    @app.route("/boom")
    async def boom():
        raise RuntimeError("boom")

    # The test client re-raises server exceptions, so use a client that
    # does not.
    quiet_client = app.test_client(raise_server_exceptions=False)
    rv = quiet_client.get("/boom")
    assert rv.status_code == 500
