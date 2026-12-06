"""Flask 风格示例：模板、会话与消息闪存。

运行:

    pboot --app app run
"""

import os

from pboot import (
    Blueprint,
    Pboot,
    flash,
    get_flashed_messages,
    render_template,
    session,
)

app = Pboot(__name__)
app.config["SECRET_KEY"] = os.environ.get("PBOOT_SECRET_KEY", "change-me")

# 蓝图，Flask 与 Pboot 4.0 都支持。
bp = Blueprint("blog", __name__, url_prefix="/blog")


@bp.route("/")
async def index():
    messages = get_flashed_messages(with_categories=True)
    return render_template("index.html", messages=messages)


@bp.route("/post", methods=["POST"])
async def post():
    # 请求体需要异步读取。
    from pboot import request

    form = await request.form()
    title = form.get("title", "无标题")

    session["posts"] = session.get("posts", 0) + 1
    flash(f"已发布《{title}》", "success")
    return render_template("index.html", messages=[])


app.register_blueprint(bp)
