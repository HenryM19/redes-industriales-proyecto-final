@echo off
setlocal
title Dashboard industrial - Universidad de Cuenca
pushd "%~dp0" || (echo No se pudo abrir la carpeta del panel. & pause & exit /b 1)
py -3.13 app.py --abrir %*
set "resultado=%errorlevel%"
popd
if not "%resultado%"=="0" (
    echo Comprueba Python 3.13, los archivos del panel y el puerto indicado.
    pause
)
exit /b %resultado%
