@echo off
cd /d "%~dp0"
pyinstaller --clean --onefile --noconsole --name SolarisClienteGUI ^
  --paths "C:\Users\ADMIN\Desktop\solaris-coin" ^
  --hidden-import=src.blockchain ^
  --hidden-import=src.config ^
  --hidden-import=src.crypto ^
  --hidden-import=src.wallet ^
  --hidden-import=src.transaction ^
  --hidden-import=src.block ^
  --hidden-import=src.market ^
  --hidden-import=qrcode ^
  --hidden-import=qrcode.image.svg ^
  --hidden-import=PIL.ImageTk ^
  cliente_gui.py
if errorlevel 1 goto :fail
if not exist "ClienteGUI\data" mkdir "ClienteGUI\data"
copy /Y "dist\SolarisClienteGUI.exe" "ClienteGUI\SolarisClienteGUI.exe" >nul
echo.
echo EXE pronto: ClienteGUI\SolarisClienteGUI.exe
goto :end
:fail
echo Falha na compilacao.
:end
pause
