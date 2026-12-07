"""OpenAPI 里不依赖 pydantic 模型构造的那几个类型。

``openapi/models.py`` 会当场构造四十来个 pydantic 模型，实测要 150 ms 以上；而这些
类型在导入期就被 ``params``、``security`` 引用，把整个模型的导入成本拖进了
``import core``。这里只放枚举和 TypedDict，没有模型构造，导入近乎免费。
"""

from enum import Enum
from typing import Any

from pboot.typing import TypedDict
from pboot.validator import AnyUrl


class Example(TypedDict, total=False):
    summary: str | None
    description: str | None
    value: Any | None
    externalValue: AnyUrl | None

    __pboot_config__ = {"extra": "allow"}  # type: ignore[misc]  # ty: ignore[invalid-typed-dict-statement]


class ParameterInType(Enum):
    query = "query"
    header = "header"
    path = "path"
    cookie = "cookie"


class SecuritySchemeType(Enum):
    apiKey = "apiKey"
    http = "http"
    oauth2 = "oauth2"
    openIdConnect = "openIdConnect"


class APIKeyIn(Enum):
    query = "query"
    header = "header"
    cookie = "cookie"
