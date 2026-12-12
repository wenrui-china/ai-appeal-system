#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

if [ -x "$ROOT_DIR/.venv/bin/python" ]; then
  PY="$ROOT_DIR/.venv/bin/python"
else
  PY="$(command -v python3)"
fi

echo "==> [1/3] 规则包完整性与 SHA-256 校验 (validate_rules.py)"
"$PY" scripts/validate_rules.py

echo "==> [2/3] 全量单元测试与上传/接口集成测试 (unittest)"
PYTHONPATH=src "$PY" -m unittest discover -s tests -v

echo "==> [3/3] 18 案 Golden Set 离线评测与发布门禁 (run_eval.py)"
PYTHONPATH=src "$PY" scripts/run_eval.py --report-out /tmp/appeal_ci_eval_report.md

echo "✅ 全部自动化测试与发布门禁通过！"
