#!/bin/sh
set -eu
python3 -m uvicorn integrations.api:app --host 0.0.0.0 --port 8502 &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true' INT TERM EXIT
python3 -m streamlit run app.py --server.address=0.0.0.0 --server.port=8501
