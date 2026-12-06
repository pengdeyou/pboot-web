import pytest
from pboot.view import TemplateNotFound

from pboot import render_template, render_template_string


def test_render_template(templated_app, client):
    @templated_app.route("/")
    async def index():
        return render_template("hello.html", name="Pboot")

    rv = client.get("/")
    assert rv.status_code == 200
    assert b"Hello Pboot" in rv.data


def test_render_template_string(templated_app, client):
    @templated_app.route("/")
    async def index():
        return render_template_string("Hello {{ name }}", name="Pboot")

    assert b"Hello Pboot" in client.get("/").data


def test_template_filter(templated_app, client):
    @templated_app.template_filter("shout")
    def shout(value):
        return value.upper()

    @templated_app.route("/")
    async def index():
        return render_template_string("{{ 'hi'|shout }}")

    assert b"HI" in client.get("/").data


def test_template_test(templated_app, client):
    @templated_app.template_test("even")
    def is_even(value):
        return value % 2 == 0

    @templated_app.route("/")
    async def index():
        return render_template_string("{{ 2 is even }}")

    assert b"True" in client.get("/").data


def test_template_global(templated_app, client):
    @templated_app.template_global("answer")
    def answer():
        return 42

    @templated_app.route("/")
    async def index():
        return render_template_string("{{ answer() }}")

    assert b"42" in client.get("/").data


def test_template_context_processor(templated_app, client):
    @templated_app.context_processor
    def inject():
        return {"injected": "value"}

    @templated_app.route("/")
    async def index():
        return render_template_string("{{ injected }}")

    assert b"value" in client.get("/").data


def test_template_has_request_and_g(templated_app, client):
    @templated_app.route("/")
    async def index():
        return render_template_string("{{ request.path }}|{{ g.value }}")

    @templated_app.before_request
    async def before():
        from pboot import g

        g.value = "gvalue"

    assert b"/|gvalue" in client.get("/").data


def test_missing_template(templated_app, client):
    from pboot.view import TemplateNotFound

    @templated_app.route("/")
    async def index():
        with pytest.raises(TemplateNotFound):
            render_template("does-not-exist.html")
        return "ok"

    assert client.get("/").status_code == 200


def test_stream_template(templated_app, client):
    from pboot import stream_template

    @templated_app.route("/")
    async def index():
        return stream_template("hello.html", name="Stream")

    assert b"Hello Stream" in client.get("/").data


def test_explain_template_loading(templated_app, client, caplog):
    import logging

    templated_app.config["EXPLAIN_TEMPLATE_LOADING"] = True

    @templated_app.route("/")
    async def index():
        with pytest.raises(TemplateNotFound):
            render_template("missing.html")
        return "ok"

    with caplog.at_level(logging.INFO):
        assert client.get("/").status_code == 200

    assert "Locating template" in caplog.text
