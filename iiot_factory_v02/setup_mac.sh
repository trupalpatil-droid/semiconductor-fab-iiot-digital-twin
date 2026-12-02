#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
printf '\nSetup complete. In two terminals, activate with source .venv/bin/activate.\nTerminal 1: python edge_processor.py\nTerminal 2: python factory_simulation.py\n'
