#!/usr/bin/env bash
set -e
python3 -m venv venv
source venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
echo "عدّل .env ثم: bash run.sh"
