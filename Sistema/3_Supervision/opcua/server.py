# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
"""
opcua-py · servidor OPC UA del laboratorio (asyncua)
GENERADO por el Explorador OPC UA (http://localhost:8600) a partir de opcua/modelo.json.
Si lo edita a mano, el editor lo sobrescribe al guardar: cambie el modelo, no este archivo.
"""
import asyncio
import math
import random

from asyncua import Server, ua
from pymodbus.client import ModbusTcpClient


_modbus = {}


def leer_modbus(host, puerto, unit, funcion, direccion, escala, bits):
    """Pasarela: lee un registro o bit Modbus TCP y lo entrega como valor OPC UA (None si el esclavo no responde)."""
    try:
        c = _modbus.get((host, puerto))
        if c is None or not c.connected:
            c = ModbusTcpClient(host, port=puerto, timeout=1, retries=0)
            c.connect()
            _modbus[(host, puerto)] = c
        r = getattr(c, funcion)(direccion, count=1, device_id=unit)
        if r.isError():
            raise ConnectionError(str(r))
        return bool(r.bits[0]) if bits else r.registers[0] * escala
    except Exception:   # PLC apagado o sin red: el valor queda como estaba
        viejo = _modbus.pop((host, puerto), None)   # descarta la conexion: si el PLC reinicio, el socket guardado ya no sirve
        if viejo is not None:
            try:
                viejo.close()
            except Exception:
                pass
        return None


async def main():
    srv = Server()
    await srv.init()
    srv.set_endpoint('opc.tcp://0.0.0.0:4840/lab/')
    srv.set_server_name('Lab OPC UA Python')
    await srv.set_application_uri('urn:ot-lab:opcua-py')   # debe coincidir con el certificado del servidor
    ns = await srv.register_namespace('http://lab.local')   # índice 2: el primero tras los de la norma
    objetos = srv.nodes.objects   # carpeta Objects (ns=0;i=85)

    # ── Bombeo ──────────────────────────────────────────────────────
    bombeo = await objetos.add_object(f"ns={ns};s=Bombeo", f"{ns}:Bombeo")
    bombeo_bomba = await bombeo.add_variable(f"ns={ns};s=Bombeo.Bomba", f"{ns}:Bomba", 0, ua.VariantType.UInt16)
    bombeo_presion = await bombeo.add_variable(f"ns={ns};s=Bombeo.Presion", f"{ns}:Presion", 0, ua.VariantType.UInt16)   # cuentas
    await bombeo_presion.add_property(f"ns={ns};s=Bombeo.Presion.EngineeringUnits", "EngineeringUnits", 'cuentas')   # unidad visible en UaExpert/Ignition
    await bombeo_presion.add_property(f"ns={ns};s=Bombeo.Presion.EURange", "EURange", ua.Range(Low=0, High=1023))   # rango de ingeniería
    bombeo_orden = await bombeo.add_variable(f"ns={ns};s=Bombeo.Orden", f"{ns}:Orden", 0, ua.VariantType.UInt16)
    bombeo_alarma = await bombeo.add_variable(f"ns={ns};s=Bombeo.Alarma", f"{ns}:Alarma", 0, ua.VariantType.UInt16)

    t = 0.0   # segundos desde el arranque
    async with srv:
        while True:
            # simulación y pasarela: un valor nuevo cada 1000 ms
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 1, 1, False)   # pasarela Modbus: HR 1 de 172.28.0.10:502
            if _v is not None:
                await bombeo_bomba.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 0, 1, False)   # pasarela Modbus: HR 0 de 172.28.0.10:502
            if _v is not None:
                await bombeo_presion.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 4, 1, False)   # pasarela Modbus: HR 4 de 172.28.0.10:502
            if _v is not None:
                await bombeo_orden.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 5, 1, False)   # pasarela Modbus: HR 5 de 172.28.0.10:502
            if _v is not None:
                await bombeo_alarma.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            await asyncio.sleep(1)
            t += 1


asyncio.run(main())
