#!/bin/bash
#SBATCH --job-name=iov-demo-live-h100
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=48G
#SBATCH --time=01:30:00
#SBATCH --output=logs/%x-%j.out

# Optional Step-2 Live H100 Inference Server for the T19 Interactive Demo.
# Runs strictly inside a 1-GPU Slurm allocation on a compute node.
# Loads Qwen/Qwen3.5-9B (bf16) once + all 5 frozen Seed-41 LoRA adapters (~20 GiB / 96 GiB VRAM).
#
# From your laptop on university Wi-Fi, forward the printed compute-node port:
#   ssh -N -L 8001:<COMPUTE_NODE>:8001 acn_group1@<CLUSTER_LOGIN>
# Then launch the local demo app with:
#   python scripts/run_demo.py --bundle-dir artifacts/local/demo_bundle/seed_41 --live-url http://127.0.0.1:8001

set -euo pipefail
BASE=/data/student_storage/acn_group1
export HF_HOME="$BASE/.cache/huggingface"
export TMPDIR="$BASE/tmp"
export TRITON_CACHE_DIR="$BASE/.cache/triton"
export TOKENIZERS_PARALLELISM=false
export PYTHONUNBUFFERED=1

PY="$BASE/venvs/iov/bin/python"
REPO="$BASE/iov"
RUN_DIR="$REPO/artifacts/local/t41_final_142_35/seed_41"
PORT="${DEMO_LIVE_PORT:-8001}"
HOST_NODE="$(hostname -s)"

mkdir -p "$REPO/logs"
cd "$REPO"

echo "============================================================"
echo "IoV Demo Live H100 Server (Slurm Job $SLURM_JOB_ID)"
echo "Compute Node : $HOST_NODE | Port: $PORT"
echo "Tunnel cmd   : ssh -N -L ${PORT}:${HOST_NODE}:${PORT} acn_group1@<CLUSTER_LOGIN>"
echo "Laptop cmd   : python scripts/run_demo.py --bundle-dir artifacts/local/demo_bundle/seed_41 --live-url http://127.0.0.1:${PORT}"
echo "============================================================"
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv

exec "$PY" -u scripts/demo_live_h100_server.py \
    --run-dir "$RUN_DIR" \
    --frozen-manifest "$RUN_DIR/frozen_candidate_manifest.json" \
    --host 0.0.0.0 \
    --port "$PORT"
