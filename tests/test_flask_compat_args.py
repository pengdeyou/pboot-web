"""兼容层里三个从 Flask 搬来的出入口的回归测试。

都是 pboot-pbatis 接进来时踩到的：字典形式的查询串、``args.get(type=)``、
``abort(description=)``，以及实例目录作为构造参数。
"""

from __future__ import annotations

import pytest

from pboot import Pboot, abort, request
from pboot.web.datastructures import Args
from pboot.web.exceptions import HTTPException


def test_instance_path_is_a_constructor_argument(tmp_path):
    app = Pboot("pboot_test", instance_path=str(tmp_path / "inst"))

    assert app.instance_path == str(tmp_path / "inst")
    assert (app.instance_path).endswith("inst")


def test_instance_path_defaults_next_to_the_package():
    app = Pboot("pboot_test")

    assert app.instance_path == Pboot("pboot_test").instance_path
    assert app.instance_path.endswith("instance")


def test_abort_raises_the_pboot_http_exception():
    with pytest.raises(HTTPException) as exc_info:
        abort(403)

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Forbidden"


def test_abort_accepts_flask_description():
    with pytest.raises(HTTPException) as exc_info:
        abort(404, description="这本书不存在")

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "这本书不存在"


def test_abort_detail_from_positional_argument():
    with pytest.raises(HTTPException) as exc_info:
        abort(400, "bad payload")

    assert exc_info.value.detail == "bad payload"


def test_args_get_type_converts(app):
    with app.test_request_context("/?page=3&bad=abc&flag=1"):
        assert request.args.get("page", 1, type=int) == 3
        # 转不过去时回默认值，而不是把异常抛给调用方
        assert request.args.get("bad", 7, type=int) == 7
        assert request.args.get("missing", 9, type=int) == 9
        assert request.args.get("bad") == "abc"


def test_args_getlist_type(app):
    with app.test_request_context("/?n=1&n=2&n=x"):
        assert request.args.getlist("n") == ["1", "2", "x"]
        # 单个值转不了就跳过，不影响其它值
        assert request.args.getlist("n", type=int) == [1, 2]


def test_args_is_a_multidict(app):
    with app.test_request_context("/?a=1&a=2&b=3"):
        assert isinstance(request.args, Args)
        assert request.args.to_dict() == {"a": "2", "b": "3"}
        assert request.args.to_dict(flat=False) == {"a": ["1", "2"], "b": ["3"]}


def test_test_request_context_encodes_a_dict(app):
    with app.test_request_context(query_string={"page": None, "per_page": 10}):
        # None 在 HTTP 里没有对应写法，直接丢掉，不能变成字符串 "None"
        assert dict(request.args) == {"per_page": "10"}


def test_test_request_context_expands_lists(app):
    with app.test_request_context(query_string={"tag": ["a", "b"], "n": 2}):
        assert request.args.getlist("tag") == ["a", "b"]
        assert request.args.get("n") == "2"
