# Capa 4 · Planificación (MES)

## En qué consiste

En la pirámide CIM de la guía (IEC 62264-1), el nivel 3, MES, con escala de minutos, **no es un producto aparte** en este proyecto: lo cumple la pestaña **Gestión de Node-RED**. Por eso esta carpeta no tiene contenedores ni programas propios.

![Pestaña Gestión de Node-RED, que cumple el nivel MES.](img/nr_flujo_gestion.png)
*Pestaña Gestión de Node-RED, que cumple el nivel MES.*

## Cómo funciona

La pestaña Gestión aplica las reglas R1 (alarma de la bomba sostenida más de 10 s) y R2 (ascendente del tanque con alarma), comprueba la antirrepetición con `search_count` en Odoo y crea la solicitud de mantenimiento. El tablero de Node-RED, en cambio, es nivel 2 (supervisión).

El flujo vive en `3_Supervision/nodered-data/flows.json` y Odoo, el nivel 4, en `5_Gestion`. No hay producción por lotes, órdenes de fabricación ni trazabilidad de lotes, que es lo que haría un MES industrial completo.

## Requisitos y uso

No hay nada que instalar ni arrancar aquí: basta con tener levantadas las capas `3_Supervision` y `5_Gestion`.
