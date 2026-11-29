@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  Solaris Coin - instalacao automatica
echo ============================================
echo.

if not exist "..\solaris-coin\src\market.py" goto :semNucleo

set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"

where python >nul 2>nul
if errorlevel 1 goto :instalarPython
set "PY=python"
goto :dependencias

:instalarPython
if exist "%PY%" goto :dependencias
echo Python nao encontrado. Baixando Python 3.12...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile '%TEMP%\python-3.12.10-amd64.exe' -UseBasicParsing"
if errorlevel 1 goto :erro
echo Instalando Python...
"%TEMP%\python-3.12.10-amd64.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_launcher=1
if errorlevel 1 goto :erro
if not exist "%PY%" goto :erro
echo Python instalado.

:dependencias
echo Instalando dependencias...
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :erro

echo Abrindo Solaris Coin...
"%PY%" cliente_gui.pyw
goto :fim

:semNucleo
echo ERRO: a pasta solaris-coin deve estar ao lado de solaris-clientes.
echo Descompacte o arquivo solaris-render.zip mantendo as duas pastas juntas.
goto :fim

:erro
echo Falha na instalacao. Verifique a conexao com a internet e tente novamente.

:fim
pause
