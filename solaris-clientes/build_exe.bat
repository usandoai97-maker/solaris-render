@echo off
cd /d "%~dp0"
pyinstaller --clean --onefile --noconsole --name SolarisCliente ^
  --paths "C:\Users\ADMIN\Desktop\solaris-coin" ^
  --hidden-import=src.blockchain ^
  --hidden-import=src.config ^
  --hidden-import=src.crypto ^
  --hidden-import=src.wallet ^
  --hidden-import=src.transaction ^
  --hidden-import=src.block ^
  --hidden-import=src.market ^
  server.py
if errorlevel 1 goto :fail
if not exist "Cliente" mkdir "Cliente"
copy /Y "dist\SolarisCliente.exe" "Cliente\SolarisCliente.exe" >nul
echo.
echo EXE pronto: Cliente\SolarisCliente.exe
goto :end
:fail
echo Falha na compilacao.
:end
pause
