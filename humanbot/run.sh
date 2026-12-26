#!/usr/bin/env bash
set -e
source venv/bin/activate
python -m uvicorn app.main:app --host "${HOST:-0.0.0.0}" --port "${PORT:-8080}"
