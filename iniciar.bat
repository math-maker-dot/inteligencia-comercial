@echo off
REM Inicia o sistema no Windows. Na primeira vez, cria o ambiente e instala as dependências.
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv || python -m venv .venv
  call .venv\Scripts\activate.bat
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)
if not exist .env copy .env.example .env >nul
start "" http://localhost:8000
uvicorn app.main:app --host 127.0.0.1 --port 8000
