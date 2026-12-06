# 博客示例

一个完整可运行的 Pboot 应用，用来展示框架的日常用法。

## 运行

在仓库根目录执行：

```console
$ pboot-web --app examples.blog.app:app run --port 8000
```

然后打开 <http://127.0.0.1:8000/blog/>。

## 目录结构

```
examples/blog/
├── app.py        # 应用工厂、错误处理、模板上下文、响应头
├── views.py      # Flask 风格：页面、登录会话、表单上传、CSV 导出
├── api.py        # FastAPI 风格：JSON 接口、SSE、WebSocket
├── store.py      # sqlite3 存储层（真实项目换成 ORM 即可）
├── templates/    # Jinja 模板（base.html 继承）
└── static/       # 静态文件
```

## 覆盖到的能力

| 能力 | 位置 |
| --- | --- |
| 应用工厂 | `app.py` 的 `create_app()` |
| 蓝图（HTML / 登录 / API） | `views.py`、`api.py` |
| 双路由风格混用 | `/blog/posts/<int:id>` 与 `/api/posts/{post_id}` |
| 会话登录 | `views.py` 的 `login` / `logout` |
| 消息闪存 | 模板里的 `get_flashed_messages()` |
| 模板继承与静态文件 | `templates/base.html` |
| 表单上传 | `views.py` 的 `create_post` |
| 文件下载（实时生成 CSV） | `views.py` 的 `export_posts` |
| Pydantic 校验与 OpenAPI | `api.py` |
| SSE 流式推送 | `api.py` 的 `stream_events` |
| WebSocket | `api.py` 的 `websocket_endpoint` |
| 依赖注入鉴权 | `api.py` 的 `require_user` |

## 测试

示例的每一步都有测试覆盖：

```console
$ pytest tests/test_examples_blog.py -q
```

## 默认账号

示例没有内置账号，测试里会创建一个：

```python
store.create_user("alice", "secret")
```
