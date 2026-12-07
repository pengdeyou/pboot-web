"""Interleaved A/B benchmark: fights the drift of a busy machine by alternating targets."""

import asyncio
import gc
import json
import sys
import time

from tools.bench_hot_path import make_scope

from pboot import Pboot


async def plain() -> dict:
    return {"message": "ok"}


async def plain_unannotated():
    return {"message": "ok"}


async def item(item_id: int) -> dict:
    return {"id": item_id, "name": "widget"}


async def echo(payload: dict) -> dict:
    return payload


def build(extra_routes: int = 0):
    app = Pboot()
    app.add_api_route("/json", plain_unannotated, methods=["GET"])
    app.add_api_route("/typed", plain, methods=["GET"])
    app.add_api_route("/items/{item_id}", item, methods=["GET"])
    app.add_api_route("/echo", echo, methods=["POST"])
    for i in range(extra_routes):
        app.add_api_route(f"/gen/resource{i}", plain, methods=["GET"])
    return app


async def recv():
    return {"type": "http.request", "body": CURRENT_BODY, "more_body": False}


async def send(message):
    pass


CURRENT_BODY = b""


async def run_one(target, scope_factory, n, body=b""):
    global CURRENT_BODY
    CURRENT_BODY = body
    for _ in range(200):
        await target(scope_factory(), recv, send)
    t = time.perf_counter()
    for _ in range(n):
        await target(scope_factory(), recv, send)
    return (time.perf_counter() - t) / n * 1e6


async def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 3000

    app_small = build()
    app_big = build(200)
    body = json.dumps({"hello": "world", "n": 1}).encode()

    targets = {
        "GET /json": (app_small, lambda: make_scope("/json"), b""),
        "GET /typed (-> dict)": (app_small, lambda: make_scope("/typed"), b""),
        "GET /items/123": (app_small, lambda: make_scope("/items/123"), b""),
        "POST /echo": (app_small, lambda: make_scope("/echo", "POST", body), body),
        "GET /missing (404)": (app_small, lambda: make_scope("/missing"), b""),
        "GET /json (200 routes)": (app_big, lambda: make_scope("/json"), b""),
    }

    best = {name: float("inf") for name in targets}
    gc.disable()
    for _ in range(rounds):
        for name, (app, factory, payload) in targets.items():
            value = await run_one(app, factory, n, payload)
            best[name] = min(best[name], value)
    gc.enable()

    for name, value in best.items():
        print(f"{name:24} {value:7.2f} us")


asyncio.run(main())
