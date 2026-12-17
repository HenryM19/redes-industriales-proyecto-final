# Capa 4 · Planificación (MES)

Proyecto final · Redes de Comunicación Industrial · DEET, Universidad de Cuenca.

En la pirámide CIM de la guía del proyecto (IEC 62264-1), el nivel 3 (MES, escala de minutos) **no es un
producto aparte**: lo cumple la pestaña **«Gestión» de Node-RED**. Esa pestaña aplica las reglas R1 (alarma de
la bomba sostenida más de 10 s) y R2 (ascendente del tanque con alarma), la antirrepetición (`search_count` en
Odoo) y la creación de la solicitud de mantenimiento. El tablero de Node-RED es nivel 2 (supervisión).

Por eso esta carpeta no tiene contenedores propios: el flujo vive en `3_Supervision/nodered-data/flows.json`
y Odoo (nivel 4) en `5_Gestion`. No hay producción por lotes, órdenes de fabricación ni trazabilidad de lotes,
que es lo que haría un MES industrial completo.
