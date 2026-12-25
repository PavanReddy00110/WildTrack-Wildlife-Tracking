#!/usr/bin/env bash
set -e
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
export SERIAL_PORT=/dev/ttyUSB0
export BAUD_RATE=9600
python app.py
