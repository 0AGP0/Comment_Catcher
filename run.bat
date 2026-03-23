@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Kurulum bulunamadi. Once install_and_run.bat dosyasini calistirin.
  pause
  exit /b 1
)

call ".venv\Scripts\activate.bat"
streamlit run ui.py

endlocal
