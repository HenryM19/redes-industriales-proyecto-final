@echo off
REM Captura en vivo TODO el trafico de la red de contenedores planta-net y lo muestra en Wireshark (Windows).
REM Los filtros (mbtcp, tcp.port==502, tcp.port==5020, opcua, ...) se aplican luego en Wireshark.
REM Requiere: Docker Desktop y la red planta-net creada (levantar 1_Proceso).
REM El contenedor auxiliar (--net host = red de la VM de Docker) es temporal (--rm) y se borra al cerrar Wireshark.
setlocal
for /f %%i in ('docker network inspect planta-net --format "{{slice .Id 0 12}}"') do set BR=br-%%i
echo Capturando en la interfaz %BR% ...
docker run --rm --net host nicolaka/netshoot tcpdump -i %BR% -nn -s0 -U -w - | "C:\Program Files\Wireshark\Wireshark.exe" -k -i -
