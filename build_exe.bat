@echo off
setlocal
cd /d "%~dp0"

echo [1/2] PyInstaller kontrol/kurulum...
python -m pip install -U pyinstaller
if %errorlevel% neq 0 (
  echo PyInstaller kurulumu basarisiz.
  exit /b 1
)

echo [2/2] EXE build basliyor...
python -m PyInstaller --noconfirm --clean "CommentScraper.spec"
if %errorlevel% neq 0 (
  echo Build hatasi.
  exit /b 1
)

echo.
echo Build tamamlandi:
echo %cd%\dist\CommentScraper\CommentScraper.exe
endlocal
