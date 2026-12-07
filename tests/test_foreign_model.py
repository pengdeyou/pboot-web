"""把真 pydantic 的模型混进 pboot 应用时，要立刻报清楚，不能静默当成 query 参数。

pboot 的校验层是 pboot.validator。外部校验库的模型既不继承
validator.BaseModel，也没有对应的 core schema 钩子，参数解析会把它判成"标量"，
最终报出来的是 ``{"loc": ["query", "item"], "type": "missing"}`` —— 与真正的原因无关。

注意：这个文件故意不用 ``from __future__ import annotations``。注解一旦变成字符串，
模型类就必须能在模块全局里解析到，函数内定义的类会解析失败，测的就不是这里想测的东西。
"""

import pytest
from pboot.validator import BaseModel

from pboot import Pboot
from pboot.web.exceptions import ForeignModelError

pydantic = pytest.importorskip("pydantic", reason="需要装了真 pydantic 才有对照物")


class RealItem(pydantic.BaseModel):
    name: str


class ForkItem(BaseModel):
    name: str


def test_real_pydantic_model_is_rejected_with_a_clear_error() -> None:
    app = Pboot()

    with pytest.raises(ForeignModelError, match="validator"):

        @app.post("/items")
        def create(item: RealItem) -> dict:  # pragma: no cover - 注册期就抛
            return {}


def test_real_pydantic_model_as_response_model_is_rejected() -> None:
    app = Pboot()

    with pytest.raises(ForeignModelError, match="validator"):

        @app.get("/items", response_model=RealItem)
        def read() -> dict:  # pragma: no cover - 注册期就抛
            return {}


def test_fork_model_is_fine() -> None:
    app = Pboot()

    @app.post("/items")
    def create(item: ForkItem) -> dict:
        return {"name": item.name}

    client = app.test_client()
    assert client.post("/items", json={"name": "w"}).json() == {"name": "w"}
