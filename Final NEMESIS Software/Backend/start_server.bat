@echo off
call venv\Scripts\activate
echo Installing dependencies...
pip install -r requirements.txt
echo Starting Server...
python unified_server.py
pause
