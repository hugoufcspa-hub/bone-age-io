@echo off
setlocal
REM Gera o executavel desktop portatil para Windows (dist\BoneAge IO\BoneAge IO.exe + BoneAgeIO-Windows.zip).
REM Requisitos: Windows 10/11 + Python 3.10 a 3.12 (https://www.python.org) com internet apenas durante este build.
cd /d "%~dp0"

echo ============================================================
echo   BoneAge IO - Gerador do Aplicativo Desktop para Windows
echo ============================================================
echo.

if not exist ".venv-build\Scripts\python.exe" (
  echo [1/4] Criando ambiente Python de build...
  py -3.12 -m venv .venv-build 2>nul || py -3.11 -m venv .venv-build 2>nul || python -m venv .venv-build
  if errorlevel 1 (
    echo ERRO: Python 3.10-3.12 nao encontrado.
    echo Instale em https://www.python.org marcando "Add Python to PATH" e execute novamente.
    pause
    exit /b 1
  )
)

echo [2/4] Instalando bibliotecas (PyTorch CPU + DICOM + interface desktop)...
.venv-build\Scripts\python.exe -m pip install --upgrade pip
.venv-build\Scripts\pip.exe install --prefer-binary torch torchvision --index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 (
  echo ERRO ao instalar PyTorch CPU. Verifique sua conexao com a internet.
  pause
  exit /b 1
)
.venv-build\Scripts\pip.exe install --prefer-binary -r requirements-desktop.txt
if errorlevel 1 (
  echo ERRO ao instalar dependencias.
  pause
  exit /b 1
)

if not exist "models\bone-age\model.safetensors" (
  echo [2.5/4] Baixando pesos dos modelos Greulich ^& Pyle...
  .venv-build\Scripts\python.exe scripts\download_models.py
  if errorlevel 1 (
    echo ERRO ao baixar modelos.
    pause
    exit /b 1
  )
)

echo [3/4] Empacotando BoneAge IO.exe (pode levar alguns minutos)...
.venv-build\Scripts\python.exe scripts\build_app.py
if errorlevel 1 (
  echo ERRO ao empacotar o aplicativo.
  pause
  exit /b 1
)

echo [4/4] Gerando arquivo BoneAgeIO-Windows.zip pronto para distribuir...
powershell -NoProfile -Command "if (Test-Path 'BoneAgeIO-Windows.zip') { Remove-Item 'BoneAgeIO-Windows.zip' -Force }; Compress-Archive -Path 'dist\BoneAge IO' -DestinationPath 'BoneAgeIO-Windows.zip'"

echo.
echo ============================================================
echo   PRONTO!
echo   - Para testar agora: abra dist\BoneAge IO\BoneAge IO.exe
echo   - Para levar a outros PCs (sem Python): copie BoneAgeIO-Windows.zip
echo ============================================================
pause
