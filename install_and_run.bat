@echo off
setlocal
cd /d "%~dp0"

echo [1/4] Python kontrol ediliyor...
if exist ".venv\Scripts\python.exe" (
  set "PY_CMD=.venv\Scripts\python.exe"
  goto :venv_ready
)

set "PY_CMD="
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 --version >nul 2>nul
  if %errorlevel%==0 set "PY_CMD=py -3"
)
if not defined PY_CMD (
  where python >nul 2>nul
  if %errorlevel%==0 set "PY_CMD=python"
)
if not defined PY_CMD (
  echo Python bulunamadi. Lutfen Python kurup tekrar deneyin.
  echo Indirme: https://www.python.org/downloads/windows/
  pause
  exit /b 1
)

:venv_ready
echo [2/4] Sanal ortam hazirlaniyor...
if not exist ".venv\Scripts\python.exe" (
  %PY_CMD% -m venv .venv
  if %errorlevel% neq 0 (
    echo Sanal ortam olusturulamadi.
    pause
    exit /b 1
  )
)

echo [3/4] Gereksinimler yukleniyor...
call ".venv\Scripts\activate.bat"
python -m pip install -U pip
pip install -r requirements.txt
if %errorlevel% neq 0 (
  echo Paket kurulumu sirasinda hata olustu.
  pause
  exit /b 1
)

if not exist "config.yaml" if exist "config.example.yaml" copy /y "config.example.yaml" "config.yaml" >nul
if not exist "keywords.csv" if exist "keywords.example.csv" copy /y "keywords.example.csv" "keywords.csv" >nul

echo [4/4] Uygulama baslatiliyor...
streamlit run ui.py

endlocal
