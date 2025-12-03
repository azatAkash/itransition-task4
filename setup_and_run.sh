#!/usr/bin/env bash
# setup_and_run.sh
# Usage:
#   ./setup_and_run.sh [--git <repo_url>] [--dataset DATA1|DATA2|DATA3] [--run-dashboard] [--port 8501]
#
# Examples:
#   ./setup_and_run.sh --dataset DATA1
#   ./setup_and_run.sh --git https://github.com/me/repo.git --dataset DATA2 --run-dashboard --port 8502

set -euo pipefail

# defaults
GIT_URL=""
DATASET=""
RUN_DASHBOARD=0
STREAMLIT_PORT=8501
VENV_DIR=".venv_setup"

print_help() {
  cat <<EOF
setup_and_run.sh

Options:
  --git <repo_url>        Optional: git clone repository into ./repo_clone (used instead of current working dir).
  --dataset <DATA1|DATA2|DATA3>  Optional: dataset name passed to create_data (not strictly required).
  --run-dashboard         If present, start streamlit dashboard in background after data creation.
  --port <port>           Port for Streamlit (default: 8501).
  -h, --help              Show this help.
EOF
}

# parse args
while [[ $# -gt 0 ]]; do
  case "$1" in
    --git)
      GIT_URL="$2"
      shift 2
      ;;
    --dataset)
      DATASET="$2"
      shift 2
      ;;
    --run-dashboard)
      RUN_DASHBOARD=1
      shift
      ;;
    --port)
      STREAMLIT_PORT="$2"
      shift 2
      ;;
    -h|--help)
      print_help
      exit 0
      ;;
    *)
      echo "Unknown arg: $1"
      print_help
      exit 2
      ;;
  esac
done

# optional clone
WORKDIR="$(pwd)"
if [[ -n "$GIT_URL" ]]; then
  echo "[1/7] Cloning repo: $GIT_URL"
  TARGET_DIR="repo_clone"
  if [[ -d "$TARGET_DIR" ]]; then
    echo "  -> $TARGET_DIR already exists. Pulling latest instead."
    (cd "$TARGET_DIR" && git pull) || true
  else
    git clone "$GIT_URL" "$TARGET_DIR"
  fi
  WORKDIR="$(cd "$TARGET_DIR" && pwd)"
  echo "  -> working directory: $WORKDIR"
else
  echo "[1/7] Using current working directory: $WORKDIR"
fi

cd "$WORKDIR"

# check Python
if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is not installed or not on PATH. Install Python 3.9+ and rerun."
  exit 3
fi

PYTHON="$(command -v python3)"

# create venv
echo "[2/7] Creating/activating virtualenv at: $VENV_DIR"
if [[ ! -d "$VENV_DIR" ]]; then
  "$PYTHON" -m venv "$VENV_DIR"
fi
# shellcheck disable=SC1090
source "$VENV_DIR/bin/activate"

# ensure pip up-to-date
pip install --upgrade pip setuptools wheel >/dev/null

# ensure requirements.txt exists (write a recommended one if missing)
if [[ ! -f requirements.txt ]]; then
  echo "[3/7] requirements.txt not found. Writing recommended requirements.txt"
  cat > requirements.txt <<'REQ'
pandas
pyyaml
python-dateutil
matplotlib
plotly
streamlit
duckdb
fastparquet
REQ
else
  echo "[3/7] Found requirements.txt"
fi

# install deps
echo "[4/7] Installing Python dependencies (this may take a few minutes)..."
pip install -r requirements.txt

# check for create_data.py / dashboard.py; if missing, warn and exit
if [[ ! -f create_data.py ]]; then
  echo "ERROR: create_data.py not found in $WORKDIR. Place the provided create_data.py here and rerun."
  exit 4
fi

if [[ ! -f dashboard.py ]]; then
  echo "WARNING: dashboard.py not found. The create step will run but dashboard won't be startable until dashboard.py is present."
fi

# run the data creation script
echo "[5/7] Running data creation (create_data.py). This populates data_cleaned/ ..."
# If dataset is provided, export it as env var for the script (create_data.py processes DATA1/DATA2/DATA3 by default).
if [[ -n "$DATASET" ]]; then
  echo "  -> dataset requested: $DATASET"
  python create_data.py || { echo "create_data.py failed"; deactivate || true; exit 5; }
else
  python create_data.py || { echo "create_data.py failed"; deactivate || true; exit 5; }
fi

echo "[6/7] Data creation finished. Check the 'data_cleaned' folder."

# optionally run dashboard
if [[ "$RUN_DASHBOARD" -eq 1 ]]; then
  if [[ ! -f dashboard.py ]]; then
    echo "ERROR: dashboard.py not found. Cannot start Streamlit dashboard."
    deactivate || true
    exit 6
  fi
  echo "[7/7] Starting Streamlit dashboard on port $STREAMLIT_PORT (logs -> streamlit.log)"
  # start in background using nohup, redirect stdout/stderr to streamlit.log
  nohup streamlit run dashboard.py --server.port "$STREAMLIT_PORT" > streamlit.log 2>&1 &
  PID=$!
  echo "Streamlit started in background with PID: $PID"
  echo "Watch logs with: tail -f streamlit.log"
else
  echo "[7/7] Dashboard not started (use --run-dashboard to start it automatically)."
fi

# final message
echo "Setup complete. Virtualenv: $WORKDIR/$VENV_DIR"
echo "To activate environment manually: source $WORKDIR/$VENV_DIR/bin/activate"
echo "To start dashboard later: streamlit run dashboard.py --server.port $STREAMLIT_PORT"
