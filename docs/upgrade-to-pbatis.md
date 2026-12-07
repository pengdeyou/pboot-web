# 升级到 pbatis

Pboot 自己不绑 ORM：数据库这层用 `pboot-pbatis`（`Pbatis` 是 SQLAlchemy 的兼容分支，
导入名是 `pbatis`）。从 Flask-SQLAlchemy、或者从早期的 pboot 配置切过来，代码基本不用动，
坑几乎都在配置上——三个键改了名、一个开关必须打开、一个可选依赖决定你能用哪些方法。

## 一、三件必做的事

**1. 应用要开 `flask_context=True`。** `Pbatis` 注册会话清理用的是 `teardown_appcontext`，
不开这个开关会在 `init_app` 当场炸掉：

```console
RuntimeError: teardown_appcontext() needs the Flask request context. Create the
application with Pboot(flask_context=True) to use Flask-style routes, request hooks
and sessions.
```

```python
from pboot import Pboot

app = Pboot(__name__, flask_context=True)
```

这一层不是可选项，代价是每个请求多约 11 µs（见[从 Flask 迁移](migration-from-flask.md)第二节）。

**2. 配置键从 `SQLALCHEMY_*` 换成 `PBATIS_*`。** 没有兼容回退：旧键会被当成普通字符串
静默忽略，然后你看到的是这句——

```console
RuntimeError: Either 'PBATIS_DATABASE_URI' or 'PBATIS_BINDS' must be set.
```

**3. 想要快通道就装 `fast` 额外依赖。**

```console
$ pip install "pboot-pbatis[fast]"
```

不装也能用 `db.session`、`db.Model`、`db.create_all()` 这一整套 ORM；但
`db.query_json`、`db.stream_json`、`db.rows_response`、`db.execute`、`db.prepare`
全部依赖 `pbatis-core`（Rust 扩展），调用时会 `ImportError: pbatis.core 需要原生扩展，
请先安装：pip install pbatis-core`。

## 二、配置键

所有键都在 `db.init_app(app)` 之前设好——`init_app` 只读一次。

| 键 | 默认值 | 作用 |
| --- | --- | --- |
| `PBATIS_DATABASE_URI` | 无 | 默认库的连接串。与 `PBATIS_BINDS` 至少给一个 |
| `PBATIS_BINDS` | `{}` | 多库：bind_key → 连接串或引擎选项字典 |
| `PBATIS_ENGINE_OPTIONS` | `{}` | 只作用于默认库的 `create_engine` 参数 |
| `PBATIS_ECHO` | `False` | 同时打开 `echo` 与 `echo_pool`，排查连接问题用 |
| `PBATIS_RECORD_QUERIES` | `False` | 记录每个请求里执行过的查询，配合 `get_recorded_queries()` |
| `PBATIS_TRACK_MODIFICATIONS` | `False` | 在 `session.commit()` 时发 `models_committed` 信号，开销明显 |
| `PBATIS_FAST_POOL` | `True` | 快通道是否复用连接池 |
| `PBATIS_FAST_POOL_SIZE` | `8` | 快通道池上限，按 `(dsn, 读写, 大小)` 进程内共享 |
| `PBATIS_ARROW` | `"off"` | `off` / `auto` / `on`，可写字典按 bind_key 分域 |

最小可用配置：

```python
app = Pboot(__name__, flask_context=True)
app.config["PBATIS_DATABASE_URI"] = "sqlite:///project.db"

from pboot.pbatis import Pbatis

db = Pbatis()
db.init_app(app)
```

连接串格式与 SQLAlchemy 一致：`dialect+driver://user:password@host:port/dbname`，
SQLite 用三条斜杠（`sqlite:///project.db`），绝对路径再加一条。

## 三、多库（binds）

`PBATIS_BINDS` 的键就是 `bind_key`，`None` 表示默认库；值是连接串，或者带 `"url"` 的
引擎选项字典。

```python
app.config["PBATIS_BINDS"] = {
    None: "postgresql://app:secret@db/app",
    "meta": "sqlite:////srv/data/meta.db",
    "olap": {"url": "clickhouse://ch:8123/analytics", "pool_pre_ping": True},
}
```

```python
db.session.execute(select(User))                     # 默认库
db.query_json("select count(*) from events", bind_key="olap")
```

`Pbatis` 为每个 bind 建一份独立的 `MetaData`；模型上写 `__bind_key__ = "meta"`
就会落到对应的库。**`PBATIS_DATABASE_URI` 与 `PBATIS_ENGINE_OPTIONS` 只管默认库**，
给别的 bind 加选项只能走 `PBATIS_BINDS` 里的字典形式。

## 四、引擎选项与优先级

```python
app.config["PBATIS_ENGINE_OPTIONS"] = {
    "pool_size": 10,
    "max_overflow": 20,
    "pool_pre_ping": True,
    "pool_recycle": 1800,
    "connect_args": {"connect_timeout": 5},
}
```

覆盖顺序（后者盖前者）：`Pbatis(engine_options=...)` 的全局默认 → `PBATIS_BINDS`
里该 bind 的字典 → `PBATIS_ENGINE_OPTIONS` / `PBATIS_DATABASE_URI`（仅默认库）。

两个由扩展补的默认值，不用自己配：

- SQLite 相对路径按 `app.instance_path` 解析，目录不存在会先建；内存库自动用
  `StaticPool` 并关掉 `check_same_thread`。
- MySQL/MariaDB 自动补 `charset=utf8mb4`，队列池下默认 `pool_recycle=7200`——
  就是为了躲开 `2013: Lost connection to MySQL server during query`。

## 五、SQLite 的两个坑

**相对路径不是相对当前目录。** `sqlite:///project.db` 会落到 `app.instance_path`
（默认是包/入口脚本旁边的 `instance/`，可用 `Pboot(__name__, instance_path=...)` 改），
目录不存在时扩展会先建出来。`ls` 当前目录找不到文件，不等于配置没生效。

**内存库不能走快通道。** `sqlite:///:memory:` 是进程内私有连接，跨连接看不到表，
快通道直接拒绝：

```console
RuntimeError: 快通道不共享进程内连接，sqlite 的 :memory: 库走不了；请改用文件库
（sqlite:///path/to.db）或普通 session 查询。
```

测试里想两头都要就写临时文件库（`tmp_path` + `sqlite:///{tmp_path}/t.db`）。

## 六、快通道的两组开关

`db.query_json` / `db.execute` 这类方法绕过 session，直接用 `pbatis-core` 的原生通道，
配置只影响性能和出口格式，不影响语义。

`PBATIS_FAST_POOL` / `PBATIS_FAST_POOL_SIZE`：池化后省掉每次建连的固定开销，实测
SQLite 单行查询 P50 425 µs → 60 µs、PostgreSQL 57 ms → 10 ms、MySQL 38 ms → 6 ms。
池在进程内按 dsn 共享，读写各一条；单次绕过用 `db.query_json(sql, pool=False)`，
改配置或测试收尾用 `pbatis.fast.close_pools()`。

`PBATIS_ARROW`：决定 `db.rows_response()` 出去的是 JSON 还是 Arrow。

| 取值 | 行为 |
| --- | --- |
| `"off"`（默认） | 永远 JSON，与升级前逐字节一致 |
| `"auto"` | 只有 ClickHouse 这类服务端自己就能出 Arrow 的方言走 Arrow，其余仍是 JSON |
| `"on"` | 方言支持就出 Arrow，不支持退回 JSON |

```python
app.config["PBATIS_ARROW"] = {"default": "off", "olap": "auto"}
app.config["PBATIS_ARROW"] = "auto"        # 全局一个值也行
```

视图里还能单次覆盖：`db.rows_response(sql, fmt="json")`；`fmt="arrow"` 在不支持的方言上
直接 `ValueError`，不悄悄降级。Arrow 省的从来不是服务端时间——1 万行 5 列实测 JSON
16.8 ms / 874 KB，Arrow 22.3 ms / 613 KB，收益在客户端解码，所以默认是 `off`。

## 七、什么时候生效

| 配置 | 读取时机 |
| --- | --- |
| `PBATIS_DATABASE_URI`、`PBATIS_BINDS`、`PBATIS_ENGINE_OPTIONS`、`PBATIS_ECHO`、`PBATIS_RECORD_QUERIES`、`PBATIS_TRACK_MODIFICATIONS` | `init_app` 时一次，之后改 config 不再生效。同一个 app 不能注册第二个 `Pbatis`（`RuntimeError: A 'Pbatis' instance has already been registered`），换库等于重启进程 |
| `PBATIS_FAST_POOL`、`PBATIS_FAST_POOL_SIZE`、`PBATIS_ARROW` | 每次调用时读 `current_app.config`，运行期改立刻生效 |

`db.engine`、`db.session`、`db.engines` 都要求应用上下文；脚本里用
`with app.app_context():` 包一层。

## 八、版本要求

| 组件 | 要求 | 说明 |
| --- | --- | --- |
| `pboot-web` | `>=7.0.5` | `flask_context` 与上下文 API |
| `pbatis` | `>=1.3.1` | ORM 本体 |
| `pbatis-core` | 装了 `fast` 就是 `>=0.11.0` | 快通道原生扩展 |

能力与最低 `pbatis-core` 版本（装了更老的扩展会缺方法，`stream_json` 之类的老扩展上
会明确提示升级）：

| 能力 | 引入版本 |
| --- | --- |
| `db.query_json` / `query_count` / `json_response` | `pbatis-core 0.7` |
| `db.execute` / `execute_many` / `transaction` | `0.8` |
| Arrow 出口（`rows_response`、`PBATIS_ARROW`） | `0.9.2` |
| 日期 / 金额参数、自增主键、语句缓存 | `0.9.3` – `0.10` |
| `db.stream_json`（分块查询） | `0.11` |

## 九、升级检查清单

- [ ] `Pboot(...)` 加了 `flask_context=True`。
- [ ] `grep -rn "SQLALCHEMY_" .` 清零，逐个改成 `PBATIS_`；顺手确认没有拼错的键——
      拼错不会报错，只会报「Either 'PBATIS_DATABASE_URI' or 'PBATIS_BINDS' must be set」。
- [ ] 所有 `app.config[...] = ...` 都写在 `db.init_app(app)` 之前。
- [ ] 用到 `db.query_json` / `stream_json` / `rows_response` / `execute` 的环境装了
      `pboot-pbatis[fast]`，且 `pbatis-core>=0.11.0`。
- [ ] 测试库不是 `sqlite:///:memory:`，或者这些入口只走 session。
- [ ] 想按 bind 分域配 Arrow / 池大小，确认写的是 `PBATIS_BINDS` 而不是只配了默认库。
- [ ] 大结果集换成 `db.stream_json`（视图直接 `return` 即可分块），前端按 NDJSON 逐行读。
