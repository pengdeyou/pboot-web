"""遥测「有没有真的配置」的判定。

这一层判错的代价很高：``enabled()`` 一旦返回 True，每个请求都要跑一遍
遥测链路（取 logger、建 ``_RequestTelemetry``、包 send），实测把 15µs/请求
抬到 50µs。而 deferred provider 的模块路径会随 opentelemetry 的 minor
版本搬家，所以这里按「类名 + 包根」判定，并对新旧路径都做回归。
"""

from __future__ import annotations

import pytest

from pboot.web.telemetry._api import _unconfigured


def _fake_provider(name: str, module: str) -> object:
    cls = type(name, (), {})
    cls.__module__ = module
    return cls()


@pytest.mark.parametrize(
    ("name", "module"),
    [
        ("ProxyTracerProvider", "opentelemetry.trace"),
        ("_ProxyMeterProvider", "opentelemetry.metrics._internal"),
        # opentelemetry-api 1.46 起日志 provider 换了模块
        ("ProxyLoggerProvider", "opentelemetry._logs._internal"),
        ("ProxyLoggerProvider", "opentelemetry.logs._internal"),
    ],
)
def test_deferred_provider_is_treated_as_unconfigured(name: str, module: str) -> None:
    assert _unconfigured(_fake_provider(name, module)) is True


@pytest.mark.parametrize(
    ("name", "module"),
    [
        # 厂商代理不是 deferred，不能被当成「没配置」
        ("ProxyLoggerProvider", "acme.otel.logs"),
        ("LoggerProvider", "opentelemetry.sdk._logs"),
        ("TracerProvider", "opentelemetry.sdk.trace"),
        ("object", "builtins"),
    ],
)
def test_real_provider_is_not_mistaken_for_deferred(name: str, module: str) -> None:
    assert _unconfigured(_fake_provider(name, module)) is False
