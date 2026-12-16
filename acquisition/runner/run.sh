#!/usr/bin/env bash
set -euo pipefail
umask 077
export PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
export VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 HF_HUB_DISABLE_TELEMETRY=1 PIP_NO_CACHE_DIR=1
runner_dir="$(cd -- "$(dirname -- "$0")" && pwd -P)"
if [[ -n "${A100_PYTHON:-}" ]]; then
    exec "$A100_PYTHON" -u "$runner_dir/suite.py" "$@"
fi
for interpreter in python3.12 python3.11 python3; do
    if command -v "$interpreter" >/dev/null && "$interpreter" -c 'import sys; sys.exit(sys.version_info[:2] not in [(3,11),(3,12)])'; then
        exec "$interpreter" -u "$runner_dir/suite.py" "$@"
    fi
done
echo "需要 Python 3.11 或 3.12。可将 A100_PYTHON 设为其路径。" >&2
exit 2
