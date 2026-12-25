# WildTrack — Wildlife Tracking Flask Application

WildTrack is a Flask-based web application for a GPS-enabled wildlife tracking prototype. It receives telemetry over a serial connection, displays live device information, and stores tracking sessions for later review.

## Features

- User registration, login, and logout
- SQLite database for user accounts and tracking sessions
- Password hashing using Werkzeug
- Serial telemetry input using PySerial
- Live display of latitude, longitude, movement, geofence status, voltage, and battery percentage
- Live map display for device GPS coordinates
- Historical tracking sessions and route maps using Folium
- CSV export of tracking measurements
- Browser-location fallback clearly separated from the animal's GPS position

## Technology stack

- Python
- Flask
- SQLite
- PySerial
- Folium
- HTML, CSS, and JavaScript
- ESP32/serial-connected tracking hardware

## Telemetry format

The application expects comma-separated serial data in this order:

```text
latitude,longitude,movement,geofencing,voltage,battery_percentage
```

Example:

```text
0.000000,0.000000,1,0,11.95,86
```

The parser accepts six fields, or a trailing comma after the six fields. Malformed lines and coordinates outside valid latitude/longitude ranges are ignored.

| Field | Expected values | Meaning |
|---|---|---|
| Latitude / longitude | Decimal coordinates; `0,0` means no GPS fix | Device GPS position |
| Movement | `0` or `1` | Idle or movement detected |
| Geofencing | `0`, `2`, or `3` | Not initialized, outside, or inside |
| Voltage | Decimal value | Battery voltage reported by the device |
| Battery percentage | `0`–`100` | Battery percentage reported by the device |

**GPS fallback note:** When the device reports `0,0`, the user may request browser location. The application labels this as browser location only; it is not treated as the animal's GPS position and is not saved as an animal tracking point. Browser geolocation generally requires HTTPS or `localhost`.

## Requirements

- Python 3.10 or newer
- A serial-connected ESP32/receiver that sends data in the format above
- The correct serial port for your operating system

Install Python dependencies:

```bash
python -m pip install -r requirements.txt
```

## Run on Windows

1. Connect the ESP32/receiver to the computer.
2. Close Arduino Serial Monitor or any other application using the same COM port.
3. Open this project folder in VS Code or Command Prompt.
4. Create and activate a virtual environment:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation, you can use the environment's Python directly:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

5. Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

6. Set the serial port and start the application. Replace `COM3` with your board's actual port:

```powershell
$env:SERIAL_PORT="COM3"
$env:BAUD_RATE="9600"
$env:SECRET_KEY="replace-with-a-long-random-secret"
python app.py
```

7. Open the application at:

```text
http://127.0.0.1:5000
```

8. Register an account, sign in, open **Live Monitor**, and click **Start tracking**.

## Run on Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

export SERIAL_PORT=/dev/ttyUSB0
export BAUD_RATE=9600
export SECRET_KEY='replace-with-a-long-random-secret'

python app.py
```

Change `/dev/ttyUSB0` to the serial device used by your board (for example, `/dev/ttyACM0`).

## Tracking workflow

1. Register and sign in.
2. Open the live monitor.
3. Connect the tracking device to the configured serial port.
4. Start a tracking session.
5. The application reads valid telemetry and stores measurements while the session is active.
6. Stop the session when finished.
7. Review saved sessions, view the route map, or export measurements as CSV.

The serial port is shared by one running Flask process. This implementation supports one active tracking session at a time on that device. Do not run multiple WSGI workers with the built-in serial-reader thread.

## Configuration

A sample configuration is provided in `.env.example`. The application reads configuration from operating-system environment variables; `.env.example` is a reference template and is not automatically loaded by the application.

| Variable | Purpose | Example |
|---|---|---|
| `SERIAL_PORT` | Serial port connected to the device | `COM3` |
| `BAUD_RATE` | Serial communication speed | `9600` |
| `SECRET_KEY` | Flask session signing key | A long random secret |
| `PORT` | Local web server port | `5000` |
| `DATABASE_PATH` | Optional SQLite database path | `wildlife_tracking.db` |

## Project structure

```text
WildTrack/
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
├── .env.example
├── run_windows.bat
├── run_linux.sh
├── serial_test_reference.py
├── templates/
└── static/
    ├── css/
    └── js/
```

## Security and deployment notes

- User passwords are stored as Werkzeug password hashes.
- Keep `.env` files, real credentials, and secret keys out of version control.
- The SQLite database is generated locally and is excluded from the Git repository.
- This project is a prototype. Before public deployment, configure a strong secret key, HTTPS, CSRF protection, and an appropriate production architecture for serial-device access.
- Map tiles and Google Fonts may require an internet connection.

## License

Add a license if you intend to publish this project for reuse. Until then, all rights are reserved by the project authors.
