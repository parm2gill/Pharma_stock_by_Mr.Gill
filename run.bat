@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python not found & pause & exit /b)
python -m pip install -r requirements.txt
start "" http://localhost:5000
python app.py
