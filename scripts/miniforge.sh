#!/usr/bin/env bash
# miniforge.sh — install Miniforge (conda) under ~/miniforge3, no root.
# Idempotent: does nothing if you already have a conda of your own.
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib.sh"

# The installer helpers find the base env through conda, so a standalone mamba
# does not satisfy them. A conda without mamba does: lib.sh adds mamba to it. A
# conda that isn't yours to change doesn't either (see _conda_find).
if _conda_find; then ok "conda already available: $CONDA_BASE"; exit 0; fi

log "installing Miniforge under ~/miniforge3 (no root)"
url="https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-$(arch).sh"
fetch "$url" "$TMP/miniforge.sh"
bash "$TMP/miniforge.sh" -b -p "$HOME/miniforge3"
ok "Miniforge installed to ~/miniforge3"
warn "'make setup' puts conda and mamba on PATH. For 'conda activate' too, run once: ~/miniforge3/bin/conda init && ~/miniforge3/bin/conda config --set auto_activate_base false  (without the second, base and its python3 are active in every shell)"
