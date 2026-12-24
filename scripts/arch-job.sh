#!/bin/sh
# CRIMB_JOB_CMD 用。Arch の仮想環境を CRIMB_ARCH_PYTHON で指定する。
set -eu

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
job_dir=$(CDPATH='' cd -- "$1" && pwd)
set -- "$job_dir"/input.*
video=$1
height=$(cat "$job_dir/height-cm.txt")
"${CRIMB_ARCH_PYTHON:-python3}" -u "$script_dir/arch/analyze.py" "$video" "$height" "$job_dir"
"${CRIMB_ARCH_PYTHON:-python3}" "$script_dir/arch/preview.py" "$video" || true
