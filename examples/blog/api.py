"""FastAPI 风格视图：带类型校验与 OpenAPI 文档的 JSON 接口。

同一个应用里可以和 Flask 风格的 HTML 页面共存：
路径里带 ``{}`` 走 FastAPI 语义，带 ``<>`` 走 Flask 语义。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from pboot.validator import BaseModel, Field

from pboot import APIRouter, Depends, Header, HTTPException, Query, WebSocket
from pboot.web.sse import EventSourceResponse, ServerSentEvent

from .store import Store, verify_password
from .views import get_store

api_bp = APIRouter(prefix="/api", tags=["posts"])


class PostOut(BaseModel):
    """文章输出模型。"""

    id: int
    title: str
    content: str
    author: str
    image: str | None = None
    created_at: str


class PostIn(BaseModel):
    """文章输入模型。"""

    title: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1)
    author: str = Field(min_length=1, max_length=40)
    image: str | None = None


class LoginIn(BaseModel):
    """登录请求模型。"""

    username: str
    password: str


class TokenOut(BaseModel):
    """登录响应模型。"""

    username: str
    token: str


def require_user(
    x_token: Annotated[
        str | None, Header(alias="X-Token", description="登录令牌")
    ] = None,
) -> str:
    """依赖：校验登录令牌，返回用户名。"""
    if not x_token:
        raise HTTPException(status_code=401, detail="缺少令牌")
    for username, token in _tokens.items():
        if token == x_token:
            return username
    raise HTTPException(status_code=401, detail="令牌无效")


#: 简单的令牌表（真实项目请换成 JWT 或数据库）。
_tokens: dict[str, str] = {}


@api_bp.post("/login", response_model=TokenOut)
async def api_login(payload: LoginIn) -> TokenOut:
    """登录并换取令牌。"""
    store: Store = get_store()
    user = store.get_user(payload.username)
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="用户名或密码不正确")
    token = f"token-{user['id']}-{payload.username}"
    _tokens[payload.username] = token
    return TokenOut(username=user["username"], token=token)


@api_bp.get("/posts", response_model=list[PostOut])
async def api_list_posts(
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[PostOut]:
    """分页列出文章。"""
    posts = get_store().list_posts(page=page, per_page=per_page)
    return [PostOut(**post) for post in posts]


@api_bp.post("/posts", response_model=PostOut, status_code=201)
async def api_create_post(payload: PostIn) -> PostOut:
    """创建文章。"""
    post = get_store().create_post(
        payload.title, payload.content, payload.author, payload.image
    )
    return PostOut(**post)


@api_bp.get("/posts/{post_id}", response_model=PostOut)
async def api_get_post(post_id: int) -> PostOut:
    """读取单篇文章。"""
    post = get_store().get_post(post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="文章不存在")
    return PostOut(**post)


@api_bp.delete("/posts/{post_id}")
async def api_delete_post(
    post_id: int, username: Annotated[str, Depends(require_user)]
) -> dict[str, bool]:
    """删除文章，需要令牌。"""
    if not get_store().delete_post(post_id):
        raise HTTPException(status_code=404, detail="文章不存在")
    return {"deleted": True}


@api_bp.get("/stream", response_class=EventSourceResponse)
async def stream_events() -> AsyncIterator[ServerSentEvent]:
    """SSE：持续推送最新文章数。"""
    for _ in range(3):
        yield ServerSentEvent(data={"count": get_store().count_posts()})


@api_bp.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """WebSocket 回声服务。"""
    await websocket.accept()
    try:
        while True:
            message = await websocket.receive_text()
            await websocket.send_text(f"echo: {message}")
    except Exception:
        await websocket.close()
