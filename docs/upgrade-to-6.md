# 升级到 Pboot 6.0

6.0 改的是**包的归属**，不是 API：框架本体和三个自研 fork 全部收进 `pboot-web`
命名空间。业务代码里的 `from pboot-web import Pboot` 一行都不用改 —— 6.0 的公开入口
和 4.x 完全一致。

需要动的只有直接引用内部模块的地方，以及另外三个发行版的导入。

## 四个包的新位置

| 用途 | 导入 | 发行版 |
| --- | --- | --- |
| 框架本体 + 公开 API | `from pboot-web import Pboot` | `pboot-web>=6.0.0` |
| 框架内部实现 | `from pboot.web import ...` | 同上 |
| ASGI 层 | `from pboot.kernel import Request` | `pboot-kernel>=2.0.0` |
| 校验 | `from pboot.validator import BaseModel` | `pboot-validator>=2.0.0` |
| 模板引擎 | `from pboot.view import Environment` | `pboot-view>=4.0.0` |

为什么收：`core`、`kernel`、`validator`、`view` 是四个极通用的顶层名，其中三个
在 PyPI 上已经有人占用，而且任何一个都可能被函数里的同名局部变量遮蔽。收进
`pboot.*` 之后，导入即说明归属，也不会再撞名。

## 要改的三类地方

**1. 直接引用了框架内部模块。** 这些模块现在统一多一层 `core`：`pboot.globals`
变成 `pboot.web.globals`，`pboot.routing` 变成 `pboot.web.routing`，依此类推。

正常业务代码只碰公开 API，这一步通常一次都不用做。`pboot.g`、`pboot.request`、
`pboot.jsonify`、`pboot.render_template` 这些仍然在 `pboot-web` 顶层。

**2. 用外部校验库建的模型。** 必须改成 `from pboot.validator import BaseModel`：

- 外部校验库建的模型不继承 `pboot.validator.BaseModel`，也没有 core schema 钩子，
  框架判断不出它是模型，会把它当成标量、提升成 query 参数，于是一个正常的 JSON
  `POST` 返回 `422 {"loc": ["query", "item"], "type": "missing"}`。
- 这个坑会在注册路由时就报 `ForeignModelError`，并提示改成
  `from pboot.validator import BaseModel`，不会静默出错。

**3. 手写过 ASGI 中间件或自定义模板环境。** 导入路径统一到 `pboot.kernel` 与 `pboot.view`。四个 `scope` 键仍保留 `starlette.` 前缀
（`starlette.exception_handlers`、`starlette.max_body_size`、
`starlette._body_limit_responder`、`starlette.opentelemetry`），因为第三方中间件
按这些键读写，不要跟着改。

## 命令行

`pboot-web run`、`pboot-web routes`、`pboot-web shell` 都没变。`python -m pboot-web` 可用，
它等价于 `python -m pboot.web`。

## 依赖清单

```diff
- pboot-kernel>=1.10.0
- pboot-validator>=1.0.2
- pboot-view>=3.1.6.2
+ pboot-kernel>=2.0.0
+ pboot-validator>=2.0.0
+ pboot-view>=4.0.0
```

校验的编译产物由 `pboot-validator-core` 提供（Rust，`pboot.validator.core`），
`pboot-validator` 按二进制接口版本与它对齐。所以"零第三方依赖"这句话不成立，
但这一层始终是 pboot 自己的发行物。

## 升级后自检

```console
$ python -c "import pboot-web, pboot.kernel, pboot.validator, pboot.view; print(pboot.__version__)"
$ pboot-web routes
$ python -m pboot-web --help
```

再跑一遍自己的测试，重点看三处：带 JSON 体的 `POST`（验第 2 条）、用到模板的页面
（验第 3 条）、自定义中间件（验第 3 条）。
