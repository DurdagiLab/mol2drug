#!/usr/bin/env bash
# Native run on Apple Silicon (MPS, CPU fallback). Not executed in the authoring sandbox.
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export PYTORCH_ENABLE_MPS_FALLBACK=1   # unsupported MPS ops run on CPU instead of crashing
export OCSR_DEVICE="${OCSR_DEVICE:-auto}"   # auto = cuda > mps > cpu
# Both engines, in this order: the first one listed is the reading the app shows, and the pair is
# what makes the agreement check possible. Set OCSR_ENGINES=molscribe to run one (the service then
# reports tier "single" on every image, which is honest but gives the user nothing to compare).
export OCSR_ENGINES="${OCSR_ENGINES:-molscribe,molnextr}"
# First start downloads the checkpoints (MolScribe ~0.4 GB, MolNexTR 1.13 GB) into the HuggingFace
# cache and can take a long while on a slow link. MOLSCRIBE_CKPT / MOLNEXTR_CKPT override with a
# local path.
exec uvicorn app.main:app --host 0.0.0.0 --port 9000
