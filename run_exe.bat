@echo off
setlocal
cd /d "%~dp0"

if not exist "dist\CommentScraper\CommentScraper.exe" (
  echo EXE bulunamadi: dist\CommentScraper\CommentScraper.exe
  pause
  exit /b 1
)

start "" "dist\CommentScraper\CommentScraper.exe"
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:8501"

endlocal
