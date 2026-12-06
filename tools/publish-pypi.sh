#!/usr/bin/env bash
# pboot PyPI 发布脚本
#
# 用法:
#   export TWINE_USERNAME='__token__'
#   export TWINE_PASSWORD='pypi-xxxxxxxxxxxxxxxx'
#   ./tools/publish-pypi.sh            # 上传到正式 PyPI
#   ./tools/publish-pypi.sh --test     # 上传到 TestPyPI
#
# 也可以直接打 tag 走 GitHub Actions 受信发布:
#   git tag v4.0.0 && git push --tags
set -euo pipefail

REPO="https://pypi.org/legacy/"
if [[ "${1:-}" == "--test" ]]; then
  REPO="https://test.pypi.org/legacy/"
  echo ">>> 目标: TestPyPI"
else
  echo ">>> 目标: PyPI (正式)"
fi

if [[ -z "${TWINE_PASSWORD:-}" ]]; then
  echo "!! 未设置 TWINE_PASSWORD。请先执行:"
  echo "   export TWINE_USERNAME='__token__'"
  echo "   export TWINE_PASSWORD='pypi-xxxxxxxxxxxxxxxxxxxx'"
  echo "或者打 tag 走 GitHub Actions 受信发布。"
  exit 1
fi

PACKAGE_DIR="${PBOOT_PACKAGE_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"

echo ">>> 校验分类器"
python3 tools/check-classifiers.py

echo ">>> 检查 twine"
python3 -m pip install --quiet --upgrade twine build

echo ">>> 构建 $PACKAGE_DIR"
cd "$PACKAGE_DIR"
rm -rf dist build
python3 -m build >/dev/null

echo ">>> 校验产物"
ls -l dist/
python3 -m twine check dist/*

echo ">>> 上传"
python3 -m twine upload --non-interactive \
  --repository-url "$REPO" dist/*

echo ""
echo ">>> 完成: https://pypi.org/project/pboot/"
