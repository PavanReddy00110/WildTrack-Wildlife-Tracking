@echo off
python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
set SERIAL_PORT=COM3
set BAUD_RATE=9600
python app.py
pause
