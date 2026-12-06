"""The FastAPI native features that Pboot keeps."""

from pboot.validator import BaseModel

from pboot import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status


class Item(BaseModel):
    name: str
    price: float = 0.0


def test_pydantic_request_body(app, client):
    @app.post("/items")
    async def create_item(item: Item):
        return {"name": item.name, "price": item.price}

    rv = client.post("/items", json={"name": "book", "price": 9.5})
    assert rv.json() == {"name": "book", "price": 9.5}


def test_pydantic_validation_error(app, client):
    @app.post("/items")
    async def create_item(item: Item):
        return item

    rv = client.post("/items", json={"price": "not-a-number"})
    assert rv.status_code == 422


def test_dependency_injection(app, client):
    async def dependency():
        return "value"

    @app.get("/dep")
    async def read(depends_value: str = Depends(dependency)):
        return {"value": depends_value}

    assert client.get("/dep").json() == {"value": "value"}


def test_query_parameters(app, client):
    @app.get("/search")
    async def search(q: str | None = Query(None, max_length=10)):
        return {"q": q}

    assert client.get("/search?q=hi").json() == {"q": "hi"}
    assert client.get("/search").json() == {"q": None}


def test_path_parameter_validation(app, client):
    @app.get("/items/{item_id}")
    async def read_item(item_id: int):
        return {"item_id": item_id}

    assert client.get("/items/3").json() == {"item_id": 3}
    assert client.get("/items/abc").status_code == 422


def test_response_model(app, client):
    class Out(BaseModel):
        id: int
        name: str

    @app.get("/out", response_model=Out)
    async def read():
        return {"id": 1, "name": "x", "extra": "dropped"}

    assert client.get("/out").json() == {"id": 1, "name": "x"}


def test_openapi_schema(app, client):
    @app.get("/documented")
    async def documented():
        return {"ok": True}

    rv = client.get("/openapi.json")
    assert rv.status_code == 200
    schema = rv.json()
    assert "/documented" in schema["paths"]


def test_docs_page(app, client):
    rv = client.get("/docs")
    assert rv.status_code == 200
    assert b"swagger" in rv.data.lower()


def test_include_router(app, client):
    router = APIRouter(prefix="/api", tags=["api"])

    @router.get("/items")
    async def items():
        return ["a", "b"]

    app.include_router(router)

    assert client.get("/api/items").json() == ["a", "b"]


def test_http_exception(app, client):
    @app.get("/missing")
    async def missing():
        raise HTTPException(status_code=404, detail="nope")

    rv = client.get("/missing")
    assert rv.status_code == 404
    assert rv.json() == {"detail": "nope"}


def test_status_code(app, client):
    @app.post("/created", status_code=status.HTTP_201_CREATED)
    async def created():
        return {"ok": True}

    assert client.post("/created").status_code == 201


def test_background_tasks(app, client):
    done = []

    @app.post("/bg")
    async def run_bg(tasks: BackgroundTasks):
        tasks.add_task(done.append, "finished")
        return {"scheduled": True}

    client.post("/bg")
    assert done == ["finished"]


def test_middleware(app, client):
    @app.middleware("http")
    async def add_header(request, call_next):
        response = await call_next(request)
        response.headers["X-Middleware"] = "1"
        return response

    @app.get("/")
    async def index():
        return "ok"

    assert client.get("/").headers["X-Middleware"] == "1"


def test_lifespan(app, client):
    events = []

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app):
        events.append("startup")
        yield
        events.append("shutdown")

    app.router.lifespan_context = lifespan

    with app.test_client() as client:

        @app.get("/")
        async def index():
            return "ok"

        client.get("/")

    assert "startup" in events
