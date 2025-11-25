@echo off
echo Starting Fahad AI Suite...
REM --- Do not hardcode secrets here. Create a .env file (see .env.example) or
REM set OPENAI_API_KEY and FLASK_SECRET in your environment before running.
REM Activate virtual environment if present, then start app
if exist ".venv\Scripts\activate.bat" (
	call .venv\Scripts\activate
)

python app.py
pause