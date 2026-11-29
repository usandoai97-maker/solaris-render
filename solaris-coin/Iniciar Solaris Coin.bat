@echo off
set "PYW=C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw"
start "" "%PYW%" "%~dp0solaris_gui.pyw"
