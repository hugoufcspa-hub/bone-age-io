@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Criando ambiente virtual Python...
  py -3.12 -m venv .venv 2>nul || python -m venv .venv
  .venv\Scripts\python.exe -m pip install --upgrade pip
  .venv\Scripts\pip.exe install --prefer-binary -r requirements.txt
)

set BONEAGE_HOST=127.0.0.1
if "%BONEAGE_PORT%"=="" set BONEAGE_PORT=8765

echo ============================================================
echo   BoneAge IO - Idade Ossea (Greulich ^& Pyle) - 100%% Local
echo   Acesse: http://%BONEAGE_HOST%:%BONEAGE_PORT%
echo   Para encerrar: Ctrl+C
echo ============================================================

start "" http://%BONEAGE_HOST%:%BONEAGE_PORT%
.venv\Scripts\uvicorn.exe app.main:app --host %BONEAGE_HOST% --port %BONEAGE_PORT%
