#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "[1/4] Setting up Python virtual environment..."
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt

echo "[2/4] Installing frontend dependencies..."
(cd frontend && npm install)

echo "[3/4] Generating synthetic DPR test fixtures..."
.venv/bin/python scripts/generate_fixtures.py

echo "[4/4] Checking Ollama (optional local LLM)..."
if command -v ollama >/dev/null 2>&1; then
  echo "Ollama detected. To pull recommended lightweight model: ollama pull qwen2.5:3b"
else
  echo "Ollama not installed. Deterministic extraction and validation work offline without Ollama."
fi

echo "Setup complete. Run ./scripts/run_dev.sh to start backend + frontend."
