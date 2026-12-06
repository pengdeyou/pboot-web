"""最简示例：两种路由风格。

运行:

    pboot --app app run
"""

from pboot import Pboot

app = Pboot(__name__)


# FastAPI 风格：路径参数用 {}，返回 JSON，自动进入 OpenAPI 文档。
@app.get("/api/users/{user_id}")
async def read_user(user_id: int):
    return {"user_id": user_id, "name": f"user-{user_id}"}


# Flask 风格：路径参数用 <>，直接作为函数参数，返回文本。
@app.route("/hello/<name>")
async def hello(name):
    return f"Hello {name}!"


# Flask 风格也可以返回 dict，这时会序列化成 JSON。
@app.route("/health")
async def health():
    return {"status": "ok"}
