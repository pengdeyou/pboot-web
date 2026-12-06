# 安全

Pboot 内置了一些安全默认值，但框架不会替你做业务判断。
这一页列出框架已经处理的部分，以及应用需要自己负责的部分。

## 默认值

| 项目 | 默认行为 |
| --- | --- |
| 会话 Cookie | `HttpOnly`，签名 Cookie，内容不可篡改 |
| 会话密钥 | 必须设置 `SECRET_KEY`，否则写入会话会直接报错 |
| 模板转义 | `.html` 模板默认自动转义，`<script>` 会被转义成实体 |
| 请求体大小 | 默认不限制，生产环境建议设置 `MAX_CONTENT_LENGTH` |
| 异常信息 | 非调试模式下只返回 `Internal Server Error`，不泄漏堆栈 |
| 静态目录 | 不提供目录列表 |

## 密钥

```python
import os

app = Pboot(__name__)
app.config["SECRET_KEY"] = os.environ["PBOOT_SECRET_KEY"]
```

`SECRET_KEY` 用来签名会话 Cookie。**不要写进代码仓库**，
生产环境从环境变量或密钥管理服务读取。

轮换密钥时可以用 `SECRET_KEY_FALLBACKS` 保留旧密钥，
旧会话在过期前仍然可以解码：

```python
app.config["SECRET_KEY_FALLBACKS"] = ["旧密钥"]
```

## Cookie 属性

```python
app.config["SESSION_COOKIE_SECURE"] = True     # 只走 HTTPS
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"  # 默认 None，跨站场景按需设置
app.config["SESSION_COOKIE_HTTPONLY"] = True   # 默认 True
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)
```

## 限制请求体大小

```python
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
```

超过上限的请求返回 `413 Content Too Large`。
也可以用构造参数 `Pboot(__name__, max_body_size=...)`，
它的优先级更高。

## 文件下载

`send_from_directory` 不允许访问目录之外的文件，
可以直接把用户输入传进去：

```python
from pboot import send_from_directory

@app.route("/download/<name>")
async def download(name):
    return send_from_directory("/var/www/uploads", name)
```

请求 `../../etc/passwd` 会得到 `404`，而不是把文件发出去。

蓝图自己的静态目录同样做了这层保护。

`send_file` 传的是完整路径，**路径必须由应用自己控制**，
不要把用户输入直接拼进去。

## 反向代理

应用跑在 Nginx 之后时，要让代理传递原始的协议与主机，
否则 `url_for(..., _external=True)` 生成的地址会带上代理的协议：

```nginx
proxy_set_header Host $host;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
```

## 跨站请求伪造

框架不内置 CSRF 保护（Flask 也没有）。
写表单接口时，请自行实现：

* 会话里放一个随机令牌，表单里带上同样的值，服务端比对
* 或使用 `SameSite=Lax` / `Strict` 的 Cookie，并校验 `Origin` / `Referer`

## 上传文件

* 用 `request.files` 拿到上传的文件，注意要 `await`
* 不要用用户提供的文件名直接落盘，用 `os.path.basename` 去掉目录部分
* 限制文件大小（`MAX_CONTENT_LENGTH`）与文件类型
* 上传目录不要放在可执行目录下
