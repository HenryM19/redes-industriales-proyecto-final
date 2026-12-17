@echo off
rem Inicia la Planta 2 (tanque TR-01): servidor web + puerto serie hacia la Heltec V3.
rem Panel: http://localhost:8092  (elige el puerto COM marcado con estrella)
rem Para parar: Ctrl+C o cerrar esta ventana.
title Planta 2 - Tanque TR-01
cd /d "%~dp0"

rem Si ya hay algo escuchando en 8092, no arrancar otra copia.
netstat -ano | findstr /R /C:":8092 .*LISTENING" >nul
if %errorlevel%==0 (
  echo Ya hay un servidor en el puerto 8092. Abriendo el panel...
  start "" http://localhost:8092
  pause
  exit /b
)

rem Abre el navegador unos segundos despues de arrancar.
start "" /b cmd /c "timeout /t 3 >nul & start http://localhost:8092"

py -3.13 app.py
echo.
echo La planta se detuvo.
pause
