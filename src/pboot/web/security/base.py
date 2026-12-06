from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pboot.web.openapi.models import SecurityBase as SecurityBaseModel


class SecurityBase:
    # 模型类只在这里当类型标注用，真构造在子类 __init__ 里按需导入
    model: "SecurityBaseModel"
    scheme_name: str
