#!/usr/bin/env bash
# 开发环境一键重建：把 pboot 的 9 个仓库装进同一个 venv。
#
#   tools/dev-venv.sh            # 全量：纯 Python 包 + 两个 Rust 扩展
#   tools/dev-venv.sh --no-rust  # 跳过 Rust 扩展（已编译过时用，几秒钟）
#   tools/dev-venv.sh --python 3.12
#
# 为什么需要这个脚本，而不是直接 uv pip install -e ../pboot-*：
#
# 1. 9 个仓库里有 7 个都往同一个顶层包 ``pboot`` 里塞子包（core / kernel /
#    typing / view / validator / cli / aio）。editable 安装会在 site-packages
#    里各写一个 ``__editable__.*.pth``，谁排前面谁决定 ``import pboot`` 拿到
#    哪一份 ``__init__.py``；按文件名排序 aio 在 web 前面，于是
#    ``from pboot import Pboot`` 直接 AttributeError。这里显式写一个
#    ``000-pboot-web-source.pth`` 把 pboot-web 的 src 顶到最前面，
#    余下的子包靠 ``pboot/__init__.py`` 里的 ``pkgutil.extend_path`` 合并。
# 2. 两个 Rust 扩展要求 rustc >= 1.88（validator-core）和 1.85（server），
#    而这台机器 rustup 的默认工具链是自用的 1.84.0-dev，直接 ``uv pip
#    install -e`` 会在版本检查上失败。脚本自动挑一个够新的工具链并用
#    ``RUSTUP_TOOLCHAIN`` 只作用于这次构建，不动全局默认。
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)   # pboot-web
PROJ=$(cd "$HERE/.." && pwd)                            # pboot-proj

PYVER=3.13
BUILD_RUST=1
while [ $# -gt 0 ]; do
  case "$1" in
    --no-rust) BUILD_RUST=0 ;;
    --python) shift; PYVER=${1:?--python 需要一个版本号} ;;
    --python=*) PYVER=${1#*=} ;;
    -h|--help) sed -n '2,25p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done

VENV="$HERE/.venv"
PY="$VENV/bin/python"

command -v uv >/dev/null || { echo "需要 uv：curl -LsSf https://astral.sh/uv/install.sh | sh" >&2; exit 1; }

if [ ! -x "$PY" ]; then
  echo "==> 建 venv（python $PYVER）"
  uv venv --python "$PYVER" "$VENV"
else
  echo "==> 复用已有 venv：$($PY -V)"
fi

echo "==> 装纯 Python 包（editable）"
uv pip install --python "$PY" \
  -e "$PROJ/pboot-typing" \
  -e "$PROJ/pboot-view" \
  -e "$PROJ/pboot-kernel" \
  -e "$PROJ/pboot-validator" \
  -e "$PROJ/pboot-cli" \
  -e "$PROJ/pboot-aio" \
  -e "$HERE"

# pboot-web 的 src 必须排在所有 __editable__.*.pth 前面（见文件头说明）。
echo "==> 固定 pboot-web 的导入优先级"
SP=$("$PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
printf '%s\n' "$HERE/src" > "$SP/000-pboot-web-source.pth"
# pboot-server（dist 名也叫 pboot）自己写的 pboot.pth 会被 pboot-web 的同名文件
# 覆盖掉，所以它的 python/ 目录也由这里显式登记，`import pboot.server` 才稳定。
printf '%s\n' "$PROJ/pboot-server/python" > "$SP/001-pboot-server.pth"

if [ "$BUILD_RUST" = "1" ]; then
  # 挑一个满足 MSRV 的工具链：优先 $PBOOT_RUST_TOOLCHAIN，否则取已装的最高版本。
  TOOLCHAIN=${PBOOT_RUST_TOOLCHAIN:-}
  if [ -z "$TOOLCHAIN" ]; then
    TOOLCHAIN=$(
      PATH="$HOME/.cargo/bin:$PATH" rustup toolchain list 2>/dev/null \
        | awk '{print $1}' \
        | grep -E '^[0-9]+\.[0-9]+\.[0-9]+-' \
        | sed -E 's/^([0-9]+\.[0-9]+\.[0-9]+)-.*/\1/' \
        | sort -V -u \
        | awk -F. '$1 > 1 || ($1 == 1 && $2 >= 88)' \
        | tail -1
    )
  fi
  if [ -z "$TOOLCHAIN" ]; then
    echo "找不到 rustc >= 1.88，可用 rustup toolchain install 1.100.0 后重试，或用 PBOOT_RUST_TOOLCHAIN 指定" >&2
    exit 1
  fi
  echo "==> 用 rustc $TOOLCHAIN 编 Rust 扩展（validator-core / pboot-server，约 5~8 分钟）"
  export RUSTUP_TOOLCHAIN=$TOOLCHAIN
  export PATH="$HOME/.cargo/bin:$PATH"
  uv pip install --python "$PY" -e "$PROJ/pboot-validator-core"
  CARGO_PROFILE_RELEASE_LTO=false uv pip install --python "$PY" -e "$PROJ/pboot-server"
else
  echo "==> 跳过 Rust 扩展"
fi

echo "==> 装测试依赖"
# opentelemetry 1.46 起把 opentelemetry._logs 标成 DeprecationWarning，而 pytest
# 配置里 filterwarnings=error，所以先钉在 1.46 以下。
uv pip install --python "$PY" \
  pytest pytest-asyncio httpx python-dotenv \
  "opentelemetry-api>=1.44,<1.46"

echo "==> 自检"
PB_WEB_SRC="$HERE/src" "$PY" - <<'PY'
import pboot, pboot.server
import pboot.aio, pboot.cli, pboot.kernel, pboot.typing, pboot.validator, pboot.view
from pboot.validator import _core
assert pboot.Pboot is not None
import os
want = os.path.join(os.environ['PB_WEB_SRC'], 'pboot')
assert os.path.dirname(pboot.__file__) == want, (pboot.__file__, want)
print(f'  pboot        {pboot.__file__}')
print(f'  pboot.kernel {pboot.kernel.__file__}')
print(f'  validator    {_core.__file__}')
print(f'  pboot.server {pboot.server.__file__}')
PY
echo "==> 完成。测试：$VENV/bin/python -m pytest -q"
