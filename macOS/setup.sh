#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
printf '\nInstall Mosquitto separately if this computer hosts the broker.\nRun bash macOS/broker_setup.sh once to create broker credentials.\n'
