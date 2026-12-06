"""The pboot benchmark app, exposed for granian (ASGI and RSGI)."""

from __future__ import annotations

import json

from pboot import Pboot
from pboot.validator import BaseModel
from asgi2rsgi import ASGI2RSGI


app = Pboot(flask_context=True)


class Item(BaseModel):
    name: str
    qty: int


@app.get("/json")
def json_ep():
    return {"ok": True, "n": 1, "items": [1, 2, 3], "nested": {"a": "b"}}


@app.get("/json-async")
async def json_async_ep():
    return {"ok": True, "n": 1, "items": [1, 2, 3], "nested": {"a": "b"}}


@app.post("/items")
def create_item(item: Item):
    return {"name": item.name, "qty": item.qty}


rsgi = ASGI2RSGI(app)