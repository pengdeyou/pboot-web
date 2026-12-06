from pboot import MethodView, View


def test_view(app, client):
    class SimpleView(View):
        def dispatch_request(self, name):
            return f"Hello {name}"

    app.add_url_rule("/hello/<name>", view_func=SimpleView.as_view("hello"))

    assert client.get("/hello/pboot").data == b"Hello pboot"


def test_view_async_dispatch(app, client):
    class AsyncView(View):
        async def dispatch_request(self):
            return "async view"

    app.add_url_rule("/async", view_func=AsyncView.as_view("async"))

    assert client.get("/async").data == b"async view"


def test_method_view(app, client):
    class CounterAPI(MethodView):
        def get(self):
            return "get"

        def post(self):
            return "post"

    app.add_url_rule("/counter", view_func=CounterAPI.as_view("counter"))

    assert client.get("/counter").data == b"get"
    assert client.post("/counter").data == b"post"


def test_method_view_async(app, client):
    class AsyncAPI(MethodView):
        async def get(self):
            return {"ok": True}

    app.add_url_rule("/async", view_func=AsyncAPI.as_view("async"))

    assert client.get("/async").json() == {"ok": True}


def test_method_view_methods_attribute():
    class MyAPI(MethodView):
        def get(self):
            return ""

        def post(self):
            return ""

    assert set(MyAPI.methods) == {"GET", "POST"}


def test_method_view_unimplemented(app, client):
    class OnlyGet(MethodView):
        def get(self):
            return "get"

    app.add_url_rule("/only", view_func=OnlyGet.as_view("only"))

    assert client.post("/only").status_code == 405


def test_view_uses_session(app, client):
    class SessionView(View):
        def dispatch_request(self):
            from pboot import session

            session["count"] = session.get("count", 0) + 1
            return str(session["count"])

    app.add_url_rule("/count", view_func=SessionView.as_view("count"))

    assert client.get("/count").data == b"1"
    assert client.get("/count").data == b"2"
