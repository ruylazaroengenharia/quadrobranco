@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Construindo QuadroBranco.exe ===
echo.

rem Procura a pasta platform-tools (adb): primeiro aqui, depois em Downloads
set "PT="
if exist "%~dp0platform-tools\adb.exe" set "PT=%~dp0platform-tools"
if not defined PT if exist "%USERPROFILE%\Downloads\platform-tools-latest-windows\platform-tools\adb.exe" set "PT=%USERPROFILE%\Downloads\platform-tools-latest-windows\platform-tools"
if not defined PT if exist "%USERPROFILE%\Downloads\platform-tools\adb.exe" set "PT=%USERPROFILE%\Downloads\platform-tools"
if not defined PT (
  echo Nao encontrei a pasta platform-tools com o adb.exe.
  echo Copie a pasta platform-tools para dentro desta pasta e rode de novo.
  pause
  exit /b 1
)
echo Usando adb de: %PT%
echo.

python -m pip install --upgrade pyinstaller -r requirements.txt
if errorlevel 1 ( echo Falha ao instalar o PyInstaller. & pause & exit /b 1 )

python -m PyInstaller --noconfirm --clean --onefile --windowed --name QuadroBranco ^
  --add-binary "%PT%\adb.exe;adb" ^
  --add-binary "%PT%\AdbWinApi.dll;adb" ^
  --add-binary "%PT%\AdbWinUsbApi.dll;adb" ^
  --add-data "vendor\mermaid.min.js;." ^
  --add-data "vendor\jspdf.umd.min.js;." ^
  quadro_app.py
if errorlevel 1 ( echo Falha ao gerar o executavel. & pause & exit /b 1 )

copy /y "dist\QuadroBranco.exe" "%~dp0QuadroBranco.exe" >nul
echo.
echo === Pronto! O arquivo QuadroBranco.exe esta nesta pasta. ===
pause
