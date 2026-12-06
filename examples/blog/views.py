"""Flask 风格视图：HTML 页面、登录会话、表单上传与 SSE 流式推送。"""

from __future__ import annotations

import os
from typing import Any

from pboot import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .store import Store, verify_password

blog_bp = Blueprint("blog", __name__, url_prefix="/blog")
auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def get_store() -> Store:
    """从应用状态里取出存储层。"""
    from pboot import current_app

    store: Store = current_app.state.store
    return store


def current_user() -> str | None:
    """当前登录用户名。"""
    return session.get("user")


@blog_bp.route("/")
async def index() -> Response:
    """文章列表（分页）。"""
    page = int(request.args.get("page", 1) or 1)
    per_page = 5
    store = get_store()
    posts = store.list_posts(page=page, per_page=per_page)
    total = store.count_posts()
    return Response(
        render_template(
            "index.html",
            posts=posts,
            page=page,
            pages=max((total + per_page - 1) // per_page, 1),
            user=current_user(),
        ),
        media_type="text/html",
    )


@blog_bp.route("/posts/<int:post_id>")
async def post_detail(post_id: int) -> Response:
    """文章详情。"""
    post = get_store().get_post(post_id)
    if post is None:
        abort(404)
    return Response(
        render_template("post.html", post=post, user=current_user()),
        media_type="text/html",
    )


@blog_bp.route("/posts", methods=["POST"])
async def create_post() -> Response:
    """发表文章，支持附带一张图片。"""
    user = current_user()
    if user is None:
        flash("请先登录", "warning")
        return redirect(url_for("auth.login"))

    form = await request.form()
    title = str(form.get("title", "")).strip()
    content = str(form.get("content", "")).strip()
    if not title or not content:
        flash("标题和正文都不能为空", "error")
        return redirect(url_for("blog.index"))

    image_name: str | None = None
    upload = form.get("image")
    if upload is not None and getattr(upload, "filename", ""):
        image_name = await _save_upload(upload)

    post = get_store().create_post(title, content, user, image_name)
    flash(f"已发布《{post['title']}》", "success")
    return redirect(url_for("blog.post_detail", post_id=post["id"]))


async def _save_upload(upload: Any) -> str:
    """把上传的文件存到上传目录，返回文件名。"""
    from pboot import current_app

    folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)

    filename = os.path.basename(upload.filename or "upload.bin")
    target = os.path.join(folder, filename)
    with open(target, "wb") as fh:
        while True:
            chunk = await upload.read(64 * 1024)
            if not chunk:
                break
            fh.write(chunk)
    return filename


@blog_bp.route("/export")
async def export_posts() -> Response:
    """把文章导出成 CSV 下载。"""
    import csv
    import io

    from pboot import send_file

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "title", "author", "created_at"])
    for post in get_store().list_posts(page=1, per_page=1000):
        writer.writerow([post["id"], post["title"], post["author"], post["created_at"]])

    buffer.seek(0)
    return send_file(
        buffer,
        mimetype="text/csv",
        as_attachment=True,
        download_name="posts.csv",
    )


@blog_bp.route("/stream")
async def stream() -> Response:
    """SSE：持续推送最新文章标题。"""

    async def event_source():
        for _ in range(3):
            count = get_store().count_posts()
            yield f"event: count\ndata: {count}\n\n"
            await asyncio_sleep()

    return Response(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


async def asyncio_sleep() -> None:
    import asyncio

    await asyncio.sleep(0)


@auth_bp.route("/login", methods=["GET", "POST"])
async def login() -> Response:
    """登录。"""
    if request.method == "POST":
        form = await request.form()
        username = str(form.get("username", "")).strip()
        password = str(form.get("password", ""))
        user = get_store().get_user(username)
        if user and verify_password(password, user["password_hash"]):
            session["user"] = user["username"]
            flash(f"欢迎回来，{user['username']}", "success")
            return redirect(url_for("blog.index"))
        flash("用户名或密码不正确", "error")

    return Response(
        render_template("login.html", user=current_user()),
        media_type="text/html",
    )


@auth_bp.route("/logout", methods=["POST"])
async def logout() -> Response:
    """退出登录。"""
    session.pop("user", None)
    flash("已退出登录", "info")
    return redirect(url_for("blog.index"))
