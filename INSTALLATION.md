# Installation Guide

## Option 1: Windows Native Quick Start (No Docker Required)

Requirements:
- Windows 10 or Windows 11
- Python 3.11+ (`python --version`)

Steps:
1. Clone the repository:
   ```bat
   git clone https://github.com/test3457890/GHOST-VECTOR-.git
   cd GHOST-VECTOR-
   ```
2. Double-click `Start-GHOST-VECTOR.bat` (or run it from Command Prompt / PowerShell).
   - On first run, it creates `.venv`, installs dependencies from `app/requirements.txt`, creates `config/flags.env` from `config/flags.example.env` (with a random `SECRET_KEY`, a practice `PRIZE_KEY_HASH`, and an initial `ADMIN_PASS` printed in the server window), generates the challenge telemetry files in `data/`, and opens `http://127.0.0.1:8080/board`.
3. To stop the server: run `Stop-GHOST-VECTOR.bat`.
4. To reset all scores, accounts, and challenge files: run `Reset-GHOST-VECTOR.bat` and type `YES` to confirm.
5. To run automated tests and security scans: run `Test-GHOST-VECTOR.bat`.

## Option 2: Docker Deployment (Windows, macOS, Linux)

Requirements:
- Docker and Docker Compose v2

Steps:
1. Copy the example configuration and customize your flags and `SECRET_KEY`:
   ```bash
   cp config/flags.example.env config/flags.env
   ```
2. Set the master coordinate hash for HANDSHAKE.SYS:
   ```bash
   python3 tools/set_prize_key.py
   ```
   Paste the `PRIZE_KEY_HASH=...` line into `config/flags.env`.
3. Build and start the hardened container:
   ```bash
   docker compose up -d --build
   ```
   (On Linux/macOS, `./setup.sh` automates steps 1 and 3.)
4. Open `http://127.0.0.1:8080/board` (or `http://127.0.0.1:8080/` for the standalone Recovery Terminal).
5. To stop: `docker compose down`. To reset data and scores: `docker compose down -v`.

## Option 3: Fresh Environment Verification

To test from a completely clean Python environment:
```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest -v
```
