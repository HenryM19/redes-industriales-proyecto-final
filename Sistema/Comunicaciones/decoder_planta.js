// Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
// Codec de ChirpStack para el nodo del tanque TR-01 (Device Profile -> Payload codec -> JavaScript).
// Es el decodificador de la practica L10 con dos campos nuevos que pide el proyecto final:
//   ts_nodo : marca de tiempo del nodo (segundos). Con el DS3231 es epoch UTC.
//   ts_iso  : la misma marca en ISO 8601 (solo si ts_nodo parece epoch, es decir > 2017).
//
// Trama del tanque (fPort 10, 9 bytes), la decide el grupo y se declara en el informe:
//   [0]    VER(b7-b4)=1 | ALM_T(b3) | ALM_N(b2) | XV01(b1) | FAN01(b0)   (b1-b0: actuadores que decide el nodo; 0 si no aplica)
//   [1..2] TEMP  decimas de grado C, big-endian
//   [3..4] NIV   decimas de %,       big-endian
//   [5..8] TS    segundos epoch UTC leidos del DS3231, big-endian
//   Alarmas (guia c.3): temperatura fuera de [5,30] C ; nivel fuera de [20,90] %.
//
// Tambien decodifica las tramas de los nodos de prueba de L10 (Heltec 10 B, etc.).

var EPOCH_MIN = 1500000000;   // ~2017: por debajo, el reloj del nodo no esta puesto (segundos desde arranque)

function marca(ts) {
  return { ts_nodo: ts, ts_iso: ts >= EPOCH_MIN ? new Date(ts * 1000).toISOString() : null };
}

function decodeUplink(input) {
  var b = input.bytes;
  var p = input.fPort;

  if ((p === 10 && b.length === 9) || (p === 2 && b.length === 10)) {
    if (((b[0] >> 4) & 0x0F) !== 1) { return { errors: ["version no soportada"] }; }
    var ts = ((b[5] << 24) >>> 0) + (b[6] << 16) + (b[7] << 8) + b[8];
    var d = {
      temperatura: ((b[1] << 8) | b[2]) / 10.0,
      nivel:       ((b[3] << 8) | b[4]) / 10.0,
      alarma_temp: ((b[0] >> 3) & 1) === 1,
      alarma_nivel: ((b[0] >> 2) & 1) === 1,
      valvula_llenado: ((b[0] >> 1) & 1) === 1,
      ventilador: (b[0] & 1) === 1
    };
    var m = marca(ts);
    d.ts_nodo = m.ts_nodo;
    d.ts_iso = m.ts_iso;
    if (p === 2) { d.experimento = b[9]; }       // byte extra del Heltec (experimento ADR)
    return { data: d };
  }
  if (p === 2 && b.length === 2) { return { data: { temperature: (b[0] << 8) | b[1] } }; }
  if (p === 10 && b.length === 4) { return { data: { contador: (b[0] << 8) | b[1], vdd_mV: (b[2] << 8) | b[3] } }; }
  return { errors: ["fPort/longitud no reconocidos: " + p + "/" + b.length] };
}

function encodeDownlink(input) { return { fPort: 10, bytes: [0, 0] }; }
