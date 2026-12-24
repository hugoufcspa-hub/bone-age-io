@echo off
setlocal
REM Executa o BoneAge IO em janela propria no Windows (sem precisar compilar o .exe).
REM Requisito: Python 3.10 a 3.12 instalado (https://www.python.org) com "py launcher".
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Criando ambiente local Python pela primeira vez...
  py -3.12 -m venv .venv 2>nul || py -3.11 -m venv .venv 2>nul || python -m venv .venv
  if errorlevel 1 (
    echo Python 3.10-3.12 nao encontrado. Instale em https://www.python.org marcando "Add Python to PATH".
    pause
    exit /b 1
  )
  .venv\Scripts\python.exe -m pip install --upgrade pip
  .venv\Scripts\pip.exe install torch torchvision --index-url https://download.pytorch.org/whl/cpu
  .venv\Scripts\pip.exe install -r requirements.txt pywebview
  if errorlevel 1 (
    echo Falha ao instalar dependencias. Verifique a conexao com a internet.
    pause
    exit /b 1
  )
)

start "" .venv\Scripts\pythonw.exe desktop.py
