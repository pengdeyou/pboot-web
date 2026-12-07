"""opentelemetry 日志模块的版本兼容。

1.46 起 ``opentelemetry._logs`` 改名为 ``opentelemetry.logs``，旧名字被 import 时会抛
一条 ``DeprecationWarning``。本仓的 pytest 配了 ``filterwarnings = error``，这条告警
足以让收集阶段直接失败（CI 上就是这么红的），所以这里优先用新模块，退回旧模块时
把告警吞掉——那是上游的迁移提示，不是我们要报给用户的问题。
"""

from __future__ import annotations

import warnings

try:  # opentelemetry-api >= 1.46
    from opentelemetry import logs as logs
    from opentelemetry.logs import SeverityNumber as SeverityNumber
except ImportError:  # pragma: no cover - 1.46 之前只有 _logs
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from opentelemetry import _logs as logs
        from opentelemetry._logs import SeverityNumber as SeverityNumber

__all__ = ["SeverityNumber", "logs"]
