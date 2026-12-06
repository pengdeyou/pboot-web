#!/usr/bin/env python3
"""校验 pyproject.toml 里的分类器是否被 PyPI 接受。

PyPI 对非法分类器会直接返回 400，上传前先跑一遍这个脚本。

用法:
    python tools/check-classifiers.py
"""

from __future__ import annotations

import re
import sys
import tomllib
import urllib.request
from pathlib import Path

CLASSIFIERS_URL = "https://pypi.org/classifiers/"


def fetch_classifiers() -> set[str]:
    """获取 PyPI 的全部分类器。"""
    with urllib.request.urlopen(CLASSIFIERS_URL, timeout=30) as response:
        html = response.read().decode("utf-8")

    return {
        m.group(1).strip()
        for m in re.finditer(r'data-clipboard-target="source">([^<]+)</a>', html)
    }


def main() -> int:
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    classifiers = data["project"].get("classifiers", [])

    try:
        valid = fetch_classifiers()
    except OSError as e:
        print(f"ERROR: cannot fetch the classifier list: {e}")
        return 2

    invalid = [c for c in classifiers if c not in valid]

    if invalid:
        print("ERROR: these classifiers are not accepted by PyPI:")
        for c in invalid:
            print(f"   - {c}")
        return 1

    print(f"OK: all {len(classifiers)} classifiers are valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
