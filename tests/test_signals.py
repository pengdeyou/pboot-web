import pytest


def test_request_started_and_finished(app, client):
    from pboot.web.signals import request_finished, request_started

    started = []
    finished = []

    def on_started(sender, **extra):
        started.append(sender)

    def on_finished(sender, **extra):
        finished.append(sender)

    request_started.connect(on_started)
    request_finished.connect(on_finished)

    try:
        client.get("/")
    finally:
        request_started.disconnect(on_started)
        request_finished.disconnect(on_finished)

    assert len(started) == 1
    assert len(finished) == 1


def test_got_request_exception(app, client):
    from pboot.web.signals import got_request_exception

    errors = []

    def record(sender, exception=None, **extra):
        errors.append(exception)

    got_request_exception.connect(record)

    @app.route("/boom")
    async def boom():
        raise ValueError("boom")

    try:
        with pytest.raises(ValueError):
            client.get("/boom")
    finally:
        got_request_exception.disconnect(record)

    assert len(errors) == 1
    assert isinstance(errors[0], ValueError)


def test_appcontext_signals(app):
    from pboot.web.signals import appcontext_popped, appcontext_pushed

    events = []

    def on_pushed(sender, **extra):
        events.append("pushed")

    def on_popped(sender, **extra):
        events.append("popped")

    appcontext_pushed.connect(on_pushed)
    appcontext_popped.connect(on_popped)

    try:
        with app.app_context():
            pass
    finally:
        appcontext_pushed.disconnect(on_pushed)
        appcontext_popped.disconnect(on_popped)

    assert events == ["pushed", "popped"]


def test_template_rendered_signal(templated_app, client):
    from pboot import render_template
    from pboot.web.signals import template_rendered

    rendered = []

    def on_rendered(sender, **extra):
        rendered.append(extra)

    template_rendered.connect(on_rendered)

    @templated_app.route("/")
    async def index():
        return render_template("hello.html", name="Pboot")

    try:
        client.get("/")
    finally:
        template_rendered.disconnect(on_rendered)

    assert len(rendered) == 1
    assert rendered[0]["context"]["name"] == "Pboot"


def test_signal_exists():
    from pboot import signals

    for name in (
        "template_rendered",
        "before_render_template",
        "request_started",
        "request_finished",
        "request_tearing_down",
        "got_request_exception",
        "appcontext_tearing_down",
        "appcontext_pushed",
        "appcontext_popped",
        "message_flashed",
    ):
        assert hasattr(signals, name)
