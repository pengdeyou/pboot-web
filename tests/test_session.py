import pytest

from pboot import session
from pboot.web.sessions import (
    NullSession,
    SecureCookieSession,
    SecureCookieSessionInterface,
)


def test_session_roundtrip(app, client):
    @app.route("/set")
    async def set_value():
        session["value"] = "kept"
        return "ok"

    @app.route("/get")
    async def get_value():
        return {"value": session.get("value")}

    client.get("/set")
    assert client.get("/get").json() == {"value": "kept"}


def test_session_cookie_is_set(app, client):
    @app.route("/")
    async def index():
        session["a"] = 1
        return "ok"

    client.get("/")
    assert "session" in dict(client.cookies)


def test_session_not_modified_is_not_written(app, client):
    @app.route("/")
    async def index():
        session.get("nothing")
        return "ok"

    client.get("/")
    assert "session" not in dict(client.cookies)


def test_session_without_secret_key(app, client):
    app.config["SECRET_KEY"] = None

    @app.route("/")
    async def index():
        with pytest.raises(RuntimeError):
            session["a"] = 1
        return "ok"

    assert client.get("/").status_code == 200


def test_null_session():
    null = NullSession()
    with pytest.raises(RuntimeError):
        null["a"] = 1


def test_secure_cookie_session_modified_flag():
    s = SecureCookieSession()
    assert s.modified is False
    s["a"] = 1
    assert s.modified is True


def test_session_permanent_flag():
    s = SecureCookieSession()
    assert s.permanent is False
    s.permanent = True
    assert s.permanent is True
    assert s["_permanent"] is True


def test_session_interface(app):
    interface = SecureCookieSessionInterface()
    assert interface.get_cookie_name(app) == "session"
    assert interface.get_cookie_path(app) == "/"
    assert interface.get_cookie_httponly(app) is True


def test_session_isolation_between_clients(app):
    @app.route("/set")
    async def set_value():
        session["user"] = "one"
        return "ok"

    @app.route("/get")
    async def get_value():
        return {"user": session.get("user")}

    client_a = app.test_client()
    client_b = app.test_client()

    client_a.get("/set")
    assert client_a.get("/get").json() == {"user": "one"}
    assert client_b.get("/get").json() == {"user": None}
