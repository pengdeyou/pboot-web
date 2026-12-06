"""一个典型的 Flask 应用，用作迁移测试的样本。

刻意保留了 Flask 常见写法：应用工厂、蓝图、模板、会话、闪存、
错误处理、CLI 命令、表单与 JSON 接口。
"""

import os

from flask import Flask, flash, redirect, render_template, session, url_for

from .admin import admin_bp
from .main import main_bp


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-secret"),
    )
    if config:
        app.config.update(config)

    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.cli.command("seed")
    def seed():
        """初始化数据"""
        print("seeded")

    @app.errorhandler(404)
    def not_found(error):
        return render_template("404.html"), 404

    return app
