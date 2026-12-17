<#
 levantar_todo.ps1 - Levanta (o detiene) todas las capas del sistema en el orden correcto.

 Uso (PowerShell, desde esta carpeta):
   .\levantar_todo.ps1             # levanta todo
   .\levantar_todo.ps1 -Detener    # detiene todo (stop: conserva contenedores, red y datos)

 Orden de arranque (cada capa depende de la anterior):
   1_Proceso      crea la red planta-net y la planta simulada (Modbus + panel)
   2_Control      PLC OpenPLC (lee la planta y publica en su puerto 502)
   3_Supervision  OPC UA (opcua-py, opcua-explorer) y Node-RED
   5_Gestion      Odoo + PostgreSQL (primera vez: py -3.13 5_Gestion\odoo_setup.py)
   ChirpStack     pila LoRaWAN de ..\ChirpStack (broker MQTT en el puerto 1884)
   Comunicaciones nodo del tanque simulado

 Se usa "stop" y no "down" a proposito: "down" borraria la red planta-net mientras el PLC o la
 planta sigan apuntando a ella, y habria que recrear sus contenedores.
#>
param([switch]$Detener)
$raiz = $PSScriptRoot
$chirp = Join-Path $raiz "..\ChirpStack\docker-compose.yml"
$capas = @(
    @{ Nombre = "1_Proceso";      Compose = "$raiz\1_Proceso\docker-compose.yml" },
    @{ Nombre = "2_Control";      Compose = "$raiz\2_Control\docker-compose.yml" },
    @{ Nombre = "3_Supervision";  Compose = "$raiz\3_Supervision\docker-compose.yml" },
    @{ Nombre = "5_Gestion";      Compose = "$raiz\5_Gestion\docker-compose.yml" },
    @{ Nombre = "ChirpStack";     Compose = $chirp }
)
# LoRaWAN es hardware real (nodo + gateway): el nodo simulado de Comunicaciones no se levanta aqui.
if ($Detener) { [array]::Reverse($capas) }
foreach ($c in $capas) {
    if (-not (Test-Path $c.Compose)) { Write-Host "[$($c.Nombre)] no se encuentra $($c.Compose)" -ForegroundColor Yellow; continue }
    if ($Detener) {
        Write-Host "== Deteniendo $($c.Nombre)" -ForegroundColor Cyan
        docker compose -f $c.Compose stop
    } else {
        Write-Host "== Levantando $($c.Nombre)" -ForegroundColor Cyan
        docker compose -f $c.Compose up -d --build
    }
}
if (-not $Detener) {
    Write-Host ""
    Write-Host "Planta (panel):      http://localhost:8091"
    Write-Host "OpenPLC:             http://localhost:8085   (usuario y clave que defina)"
    Write-Host "OPC UA:              opc.tcp://localhost:4950/lab/    Explorador: http://localhost:8600"
    Write-Host "Node-RED / tablero:  http://localhost:1880   http://localhost:1880/dashboard/planta"
    Write-Host "Odoo:                http://localhost:8069   (base banco; usuario y clave de su .env)"
    Write-Host "ChirpStack:          http://localhost:8081   broker MQTT localhost:1884"
}
