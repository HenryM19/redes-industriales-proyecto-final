"""
prueba_antirrepeticion.py - Ensaya por JSON-RPC la logica de la Fase 5 (Pasos 33-36), la misma
que implementa Node-RED, para validar Odoo antes de montar el flujo:
  1) no hay solicitud abierta -> se crea            2) alarma sostenida -> NO se crea otra
  3) se cierra la solicitud (etapa de cierre)       4) alarma nueva -> se crea de nuevo
Uso:  python prueba_antirrepeticion.py    (requiere odoo_setup.py ejecutado antes)
"""
import json
import pathlib
import sys

import odoo_jsonrpc as o

ids = json.loads(pathlib.Path(__file__).with_name("equipos_odoo.json").read_text())
uid = o.login()
EQ = ids["tanque"]
fallos = []


def abiertas():
    return o.ejecutar(uid, "maintenance.request", "search_count",
                      [["equipment_id", "=", EQ], ["stage_id.done", "=", False]])


def alarma():
    """Misma regla del flujo: solo crea si no hay una abierta sobre el equipo."""
    if abiertas() > 0:
        return None
    return o.ejecutar(uid, "maintenance.request", "create", [{
        "name": "TR-01 - R2 alarma de nivel (prueba) valor 12.3 %",
        "equipment_id": EQ, "maintenance_type": "corrective", "priority": "2",
        "description": "<p>Valor 12.3 %, umbral [20, 90] %, camino LoRaWAN (prueba)</p>"}])[0]   # create con lista devuelve [id]


def ok(c, m):
    print(("  OK    " if c else "  FALLA ") + m)
    if not c:
        fallos.append(m)


# limpieza: cierra lo que hubiera abierto del tanque
fin = o.ejecutar(uid, "maintenance.stage", "search", [["done", "=", True]])[0]
for r in o.ejecutar(uid, "maintenance.request", "search", [["equipment_id", "=", EQ], ["stage_id.done", "=", False]]):
    o.ejecutar(uid, "maintenance.request", "write", [r], {"stage_id": fin})

r1 = alarma(); ok(r1 is not None and abiertas() == 1, f"1) alarma nueva crea solicitud (id {r1})")
r2 = [alarma() for _ in range(3)]; ok(all(x is None for x in r2) and abiertas() == 1, "2) alarma sostenida (3 ascendentes): no crea otra")
o.ejecutar(uid, "maintenance.request", "write", [r1], {"stage_id": fin}); ok(abiertas() == 0, "3) solicitud cerrada en la etapa de cierre")
r3 = alarma(); ok(r3 is not None and r3 != r1, f"4) alarma nueva tras cerrar crea otra (id {r3})")
campos = o.ejecutar(uid, "maintenance.request", "read", [r3], fields=["name", "equipment_id", "priority", "maintenance_type"])[0]
ok(campos["priority"] == "2" and campos["maintenance_type"] == "corrective", f"campos: {campos}")
o.ejecutar(uid, "maintenance.request", "write", [r3], {"stage_id": fin})   # deja limpio
print("RESULTADO:", "TODO OK" if not fallos else f"{len(fallos)} fallo(s)")
sys.exit(1 if fallos else 0)
