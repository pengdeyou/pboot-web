"""真实世界示例：一个可运行的博客。

演示内容：

- **应用工厂** ``create_app()``，便于测试时注入配置
- **蓝图**：``blog``（HTML 页面）、``auth``（登录）、``api``（JSON 接口）
- **双路由风格混用**：``/blog/posts/<int:id>`` 是 Flask 语义，
  ``/api/posts/{post_id}`` 是 FastAPI 语义
- **会话登录**、**消息闪存**、**模板继承**、**静态文件**
- **表单上传**、**SSE 流式推送**、**统一错误处理**

运行（仓库根目录）：

    pboot --app examples.blog.app:app run --port 8000
"""

from __future__ import annotations

import os
from typing import Any

from pboot import Pboot, Response, render_template, request

from .api import api_bp
from .store import Store
from .views import auth_bp, blog_bp

HERE = os.path.dirname(os.path.abspath(__file__))


def create_app(
    *,
    db_path: str = ":memory:",
    upload_folder: str | None = None,
    testing: bool = False,
) -> Pboot:
    """创建应用实例。"""
    app = Pboot(
        __name__,
        title="Pboot 博客示例",
        version="1.0.0",
        description="演示 Pboot 4.0 的完整用法",
        # 示例用 Flask 风格路由和钩子，需要请求上下文（默认关闭）。
        flask_context=True,
    )
    app.config.update(
        SECRET_KEY=os.environ.get("PBOOT_SECRET_KEY", "dev-secret-change-me"),
        UPLOAD_FOLDER=upload_folder or os.path.join(HERE, "static", "uploads"),
        TESTING=testing,
    )

    app.state.store = Store(db_path)

    app.register_blueprint(blog_bp)
    app.register_blueprint(auth_bp)
    app.include_router(api_bp)

    @app.context_processor
    def inject_globals() -> dict[str, Any]:
        """给所有模板注入全局变量。"""
        return {"site_name": "Pboot 博客"}

    @app.errorhandler(404)
    async def not_found(error: Any) -> Response:
        """404 渲染成 HTML 页面。"""
        return Response(
            render_template("404.html", path=request.url.path),
            status_code=404,
            media_type="text/html",
        )

    @app.after_request
    async def add_header(response: Response) -> Response:
        """统一加一个响应头。"""
        response.headers["X-Powered-By"] = "Pboot"
        return response

    return app


app = create_app()


if __name__ == "__main__":
    app.run()
