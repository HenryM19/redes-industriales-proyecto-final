// Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
// =====================================================================
//  Nodo del tanque TR-01 - Heltec WiFi LoRa 32 V3 (ESP32-S3 + SX1262)
//  Proyecto final - Redes de Comunicacion Industrial - DEET, Universidad de Cuenca
//
//  Papel de la Heltec en la Planta 2 (capa 2, CONTROL; equivale al PLC de la Planta 1):
//    PLANTA (panel web en el PC)  --serie-->  HELTEC (control)  --LoRaWAN-->  gateway -> ChirpStack -> Node-RED
//                                 <--serie--
//  1. Recibe por el puerto serie los SENSORES de la planta (nivel y temperatura) cada 1 s.
//  2. DECIDE (control con histeresis) y devuelve por serie los ACTUADORES:
//       XV-01 valvula de llenado: abre si nivel < 40 %, cierra al llegar a 70 %.
//       FAN-01 ventilador:        arranca si temperatura > 28 C, para por debajo de 26 C.
//  3. Cada TX_PERIODO_S segundos envia el estado por LoRaWAN (OTAA, US915 sub-banda 1).
//
//  Protocolo serie (115200 8N1, texto, una linea por mensaje):
//    planta -> Heltec : S,<nivel en decimas de %>,<temperatura en decimas de C>,<epoch UTC en s>
//    Heltec -> planta : A,<XV-01 0|1>,<FAN-01 0|1>
//    Las demas lineas (empiezan por '[') son informativas y la planta las muestra en su consola.
//  Seguridad: si la planta calla mas de T_SIN_PLANTA_MS, la Heltec cierra XV-01, para FAN-01 y deja de
//  enviar por LoRaWAN (Node-RED lo vera como "sin datos").
//
//  Trama LoRaWAN, fPort 10, 9 bytes (big-endian), la decide el grupo (decoder_planta.js):
//    [0]    VER(b7-b4)=1 | ALM_T(b3) | ALM_N(b2) | XV01(b1) | FAN01(b0)
//    [1..2] TEMP en decimas de C   [3..4] NIV en decimas de %   [5..8] TS epoch UTC (s) que da la planta
//  Alarmas (guia c.3): temperatura fuera de [5, 30] C ; nivel fuera de [20, 90] %.
//
//  Credenciales OTAA en credenciales.h (no se suben a ningun repositorio ni se muestran en informes).
//  Librerias: RadioLib >= 7.x, Adafruit SSD1306 + GFX | Placa: "Heltec WiFi LoRa 32(V3)"
// =====================================================================
#include <RadioLib.h>
#include <Preferences.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "credenciales.h"

// --- Pines de la Heltec V3 ---
#define PIN_LORA_SCK   9
#define PIN_LORA_MISO  11
#define PIN_LORA_MOSI  10
#define PIN_LORA_NSS   8
#define PIN_LORA_RST   12
#define PIN_LORA_BUSY  13
#define PIN_LORA_DIO1  14
#define PIN_LED        35
#define PIN_BOTON      0          // boton PRG (activo en bajo)
#define T_LORA_MS     1500UL      // PRG 1,5 s (soltar): LoRa ON/OFF
#define T_APAGAR_MS   3000UL      // PRG 3 s: apagar / encender la Heltec; pulsacion corta: enviar ya
#define PIN_VEXT       36         // LOW = alimenta la OLED
#define PIN_OLED_SDA   17
#define PIN_OLED_SCL   18
#define PIN_OLED_RST   21
#define TCXO_V         1.8f

// --- LoRaWAN ---
#define SUB_BANDA        1        // canales 0-7 (region us915_0 de ChirpStack), la que oye el gateway Microchip
#define REINTENTO_JOIN_S 30
#define TX_PERIODO_S     20       // un envio cada 20 s (el vigilante del tanque en Node-RED tolera 60 s)
#define APP_PORT         10

// --- Control ---
#define NIV_ABRE_DC      400      // XV-01 abre si nivel < 40,0 %
#define NIV_CIERRA_DC    700      // XV-01 cierra al llegar a 70,0 %
#define TEMP_ON_DC       280      // FAN-01 arranca si temperatura > 28,0 C
#define TEMP_OFF_DC      260      // FAN-01 para por debajo de 26,0 C
#define T_SIN_PLANTA_MS  8000UL   // la planta debe hablar al menos cada 8 s

SX1262 radio = new Module(PIN_LORA_NSS, PIN_LORA_DIO1, PIN_LORA_RST, PIN_LORA_BUSY);
const LoRaWANBand_t Region = US915;
LoRaWANNode node(&radio, &Region, SUB_BANDA);
Preferences nvs;
Adafruit_SSD1306 oled(128, 64, &Wire, PIN_OLED_RST);

// --- Estado de la planta (lo que llega por serie) ---
// Un solo escritor (tarea de control). Radio y OLED leen copias por cola.
struct Muestra {
  int16_t nivel, temperatura;
  uint32_t epoch, recibido;
  bool valida, xv, fan;
};
Muestra control = {}, vista = {};
QueueHandle_t muestras;
// --- LoRaWAN ---
bool     unido = false;
volatile bool loraOn = true;     // false: Heltec APAGADA (pantalla, radio y control parados)
volatile bool botonAbajo = false;
volatile bool radioOn = false;     // LoRa apagado al arrancar y al encender; se activa con PRG 1,5 s. El control sigue.
bool     envioYa = false;
uint16_t contador = 0;
uint32_t proxEnvioMs = 0, proxJoinMs = 0, ultAMs = 0, ultOledMs = 0;
char     lineaLora[24] = "LoRa: OFF (PRG 1,5s)";
bool     oledOk = false;

void radioDormir() { radio.sleep(); }
void guardarNonces() { nvs.putBytes("nonces", node.getBufferNonces(), RADIOLIB_LORAWAN_NONCES_BUF_SIZE); }
void cargarNonces() {
  uint8_t buf[RADIOLIB_LORAWAN_NONCES_BUF_SIZE];
  if (nvs.getBytes("nonces", buf, sizeof(buf)) == sizeof(buf)) Serial.printf("[NVS] nonces restaurados (estado %d)\n", node.setBufferNonces(buf));
  else Serial.println("[NVS] sin nonces guardados: primera union");
}

// ---------------------------------------------------------------------  OLED (informativa)
bool actualizarVista() {
  return xQueuePeek(muestras, &vista, 0) == pdTRUE && vista.valida &&
         (uint32_t)(millis() - vista.recibido) < T_SIN_PLANTA_MS;
}

void oledIniciar() {
  pinMode(PIN_VEXT, OUTPUT); digitalWrite(PIN_VEXT, LOW); delay(40);
  Wire.begin(PIN_OLED_SDA, PIN_OLED_SCL); Wire.setClock(400000);
  oledOk = oled.begin(SSD1306_SWITCHCAPVCC, 0x3C, true, false);
  if (oledOk) oled.setTextColor(SSD1306_WHITE);
}
void oledApagar() {
  if (oledOk) { oled.clearDisplay(); oled.display(); oled.ssd1306_command(SSD1306_DISPLAYOFF); }
  digitalWrite(PIN_VEXT, HIGH);                  // corta la alimentacion de la OLED
  Wire.end();
  oledOk = false;
}
void oledDibujar() {
  if (!oledOk) return;
  bool vivo = actualizarVista();
  int16_t nivDC = vista.nivel, tempDC = vista.temperatura;
  bool xv01 = vivo && vista.xv, fan01 = vivo && vista.fan;
  char l[24];
  oled.clearDisplay(); oled.setTextSize(1);
  oled.setCursor(0, 0);  oled.print("TR-01 control (Heltec)");
  oled.setCursor(0, 12); if (vivo) { snprintf(l, sizeof(l), "Nivel %.1f %%  T %.1fC", nivDC / 10.0, tempDC / 10.0); oled.print(l); } else oled.print("PLANTA SIN DATOS");
  oled.setCursor(0, 26); snprintf(l, sizeof(l), "XV-01 %s  FAN-01 %s", xv01 ? "ON " : "off", fan01 ? "ON" : "off"); oled.print(l);
  oled.setCursor(0, 40); oled.print(lineaLora);
  oled.setCursor(0, 54); snprintf(l, sizeof(l), "TX #%u cada %d s", contador, TX_PERIODO_S); oled.print(l);
  oled.display();
}

// ---------------------------------------------------------------------  Control
// Solo se aceptan campos decimales completos dentro del rango, sin truncar.
bool campo(const char*& p, char fin, uint32_t maximo, uint32_t& valor) {
  if (*p < '0' || *p > '9') return false;
  valor = 0;
  do {
    uint32_t dig = *p++ - '0';
    if (valor > (maximo - dig) / 10) return false;
    valor = valor * 10 + dig;
  } while (*p >= '0' && *p <= '9');
  if (*p != fin) return false;
  if (fin) ++p;
  return true;
}

void procesarLinea(const char* p) {
  if (*p++ != 'S' || *p++ != ',') return;
  uint32_t n, t, e;
  if (!campo(p, ',', 1000, n)) return;
  bool negativa = *p == '-';
  if (negativa) ++p;
  if (!campo(p, ',', negativa ? 500 : 1000, t) || !campo(p, 0, UINT32_MAX, e)) return;
  control.nivel = n;
  control.temperatura = negativa ? -(int16_t)t : (int16_t)t;
  control.epoch = e;
  control.recibido = millis();
  control.valida = true;
}

void atenderSerie() {
  static char buf[64];
  static size_t n = 0;
  static bool descartar = false;
  static uint32_t ultimoByte = 0;
  if (n && (uint32_t)(millis() - ultimoByte) > 1000) descartar = true;
  // Trabajo acotado para no bloquear el vigilante con ruido continuo.
  for (int i = 0; i < 256 && Serial.available(); ++i) {
    int c = Serial.read();
    if (c < 0) break;
    ultimoByte = millis();
    if (c == '\n' || c == '\r') {
      if (n && !descartar) { buf[n] = 0; procesarLinea(buf); }
      n = 0;
      descartar = false;
    } else if (n >= sizeof(buf) - 1 || c < 32 || c > 126) {
      descartar = true;
    } else if (!descartar) buf[n++] = (char)c;
  }
}

void controlar() {
  uint32_t ahora = millis();
  bool antesXV = control.xv, antesFan = control.fan;
  if (!control.valida || (uint32_t)(ahora - control.recibido) >= T_SIN_PLANTA_MS) {
    control.valida = control.xv = control.fan = false;
  } else {
    if (control.nivel < NIV_ABRE_DC) control.xv = true;
    else if (control.nivel >= NIV_CIERRA_DC) control.xv = false;
    if (control.temperatura > TEMP_ON_DC) control.fan = true;
    else if (control.temperatura < TEMP_OFF_DC) control.fan = false;
  }
  xQueueOverwrite(muestras, &control);
  if (!ultAMs || antesXV != control.xv || antesFan != control.fan || (uint32_t)(ahora - ultAMs) >= 1000) {
    Serial.printf("A,%d,%d\n", control.xv, control.fan);
    ultAMs = ahora;
  }
}

void tareaControl(void*) {
  for (;;) {
    atenderSerie();
    if (loraOn) controlar();
    else { control.valida = control.xv = control.fan = false; }       // apagada: no responde a la planta
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

// ---------------------------------------------------------------------  LoRaWAN
bool intentarUnion() {
  Serial.println("[JOIN] intentando union OTAA ...");
  snprintf(lineaLora, sizeof(lineaLora), "LoRa: uniendo...");
  int16_t st = node.activateOTAA();
  guardarNonces();
  if (st == RADIOLIB_LORAWAN_NEW_SESSION) {
    unido = true; node.setADR(true);
    Serial.printf("[JOIN] Union completada. DevAddr %08lX\n", (unsigned long)node.getDevAddr());
    snprintf(lineaLora, sizeof(lineaLora), "LoRa: unido");
    return true;
  }
  Serial.printf("[JOIN] rechazado o sin respuesta (codigo %d)\n", st);
  snprintf(lineaLora, sizeof(lineaLora), "LoRa: sin union (%d)", st);
  return false;
}
void enviarTrama() {
  if (!actualizarVista()) return;
  int16_t nivDC = vista.nivel, tempDC = vista.temperatura;
  bool xv01 = vista.xv, fan01 = vista.fan;
  uint8_t almT = (tempDC < 50 || tempDC > 300) ? 1 : 0;           // fuera de [5, 30] C
  uint8_t almN = (nivDC < 200 || nivDC > 900) ? 1 : 0;            // fuera de [20, 90] %
  uint32_t ts = vista.epoch + (millis() - vista.recibido) / 1000UL;
  uint8_t d[9];
  d[0] = (0x1 << 4) | (almT << 3) | (almN << 2) | ((xv01 ? 1 : 0) << 1) | (fan01 ? 1 : 0);
  d[1] = (uint16_t)tempDC >> 8; d[2] = tempDC & 0xFF; d[3] = nivDC >> 8; d[4] = nivDC & 0xFF;
  d[5] = ts >> 24; d[6] = (ts >> 16) & 0xFF; d[7] = (ts >> 8) & 0xFF; d[8] = ts & 0xFF;
  Serial.printf("[TX] #%u nivel=%.1f %% temp=%.1f C almN=%u almT=%u XV01=%d FAN01=%d ts=%lu ...\n",
                contador, nivDC / 10.0, tempDC / 10.0, almN, almT, xv01, fan01, (unsigned long)ts);
  digitalWrite(PIN_LED, HIGH);
  LoRaWANEvent_t evUp, evDown;
  int16_t st = node.sendReceive(d, sizeof(d), APP_PORT, false, &evUp, &evDown);
  digitalWrite(PIN_LED, LOW);
  radioDormir();
  if (st < RADIOLIB_ERR_NONE) {
    Serial.printf("[TX] error %d\n", st);
    snprintf(lineaLora, sizeof(lineaLora), "LoRa: error %d", st);
  } else {
    contador++;
    uint32_t fcnt = evUp.fCnt ? evUp.fCnt - 1 : 0;      // RadioLib devuelve el contador ya incrementado; ChirpStack muestra el de la trama
    Serial.printf("[TX] enviado: fCnt=%lu DR=%u f=%.1f MHz ToA=%lu ms\n", (unsigned long)fcnt, evUp.datarate, evUp.freq, (unsigned long)node.getLastToA());
    snprintf(lineaLora, sizeof(lineaLora), "LoRa: DR%u FCnt %lu", evUp.datarate, (unsigned long)fcnt);
  }
}

// ---------------------------------------------------------------------  Boton PRG
// Heltec apagada : mantener 3 s = ENCENDER (pantalla, control y LoRa; union nueva).
// Heltec encendida: mantener 1,5 s y soltar = LoRa ON/OFF; mantener 3 s = APAGAR todo.
//                   pulsacion corta = enviar ya (si esta unida).
void pantallaMensaje(const char* l1, const char* l2) {
  if (!oledOk) oledIniciar();
  if (!oledOk) return;
  oled.clearDisplay(); oled.setTextSize(2);
  oled.setCursor(0, 14); oled.print(l1);
  oled.setCursor(0, 36); oled.print(l2);
  oled.display();
}
void barraBoton(uint32_t d) {
  if (!oledOk) oledIniciar();                      // apagada: enciende la pantalla solo para la barra
  if (!oledOk) return;
  int ancho = (int)(120UL * (d > T_APAGAR_MS ? T_APAGAR_MS : d) / T_APAGAR_MS);
  oled.clearDisplay(); oled.setTextSize(1);
  oled.setCursor(0, 4);
  if (!loraOn)                  oled.print(d >= T_APAGAR_MS ? "Suelta: ENCENDER" : "Mantener: ENCENDER");
  else if (d >= T_APAGAR_MS)    oled.print("Suelta: APAGAR Heltec");
  else if (d >= T_LORA_MS)      oled.print(radioOn ? "Soltar: LoRa OFF" : "Soltar: LoRa ON");
  else                          oled.print("1,5 s LoRa / 3 s apagar");
  oled.drawRect(2, 30, 124, 14, SSD1306_WHITE);
  oled.fillRect(4, 32, ancho, 10, SSD1306_WHITE);
  if (loraOn) { int m = 4 + (int)(120UL * T_LORA_MS / T_APAGAR_MS); oled.drawFastVLine(m, 26, 22, SSD1306_WHITE); }
  oled.display();
}
void accionApagar() {
  radioDormir(); unido = false;
  control.valida = control.xv = control.fan = false;
  loraOn = false;
  snprintf(lineaLora, sizeof(lineaLora), "LoRa: APAGADO");
  Serial.println("[BOTON] Heltec APAGADA: sin control ni LoRa (la planta pasa a estado seguro)");
  digitalWrite(PIN_LED, HIGH); delay(150); digitalWrite(PIN_LED, LOW);
  pantallaMensaje("Heltec", "APAGADA"); delay(900);
  oledApagar();
}
void accionEncender() {
  unido = false; radioOn = false; ultAMs = 0;       // enciende con LoRa apagado
  snprintf(lineaLora, sizeof(lineaLora), "LoRa: OFF (PRG 1,5s)");
  loraOn = true;
  Serial.println("[BOTON] Heltec ENCENDIDA con LoRa APAGADO (1,5 s para activarlo)");
  digitalWrite(PIN_LED, HIGH); delay(150); digitalWrite(PIN_LED, LOW);
  pantallaMensaje("Heltec", "ENCENDIDA"); delay(900);
}
void accionLoRa() {
  radioOn = !radioOn;
  unido = false;
  if (radioOn) { proxJoinMs = millis(); snprintf(lineaLora, sizeof(lineaLora), "LoRa: uniendo..."); }
  else { radioDormir(); snprintf(lineaLora, sizeof(lineaLora), "LoRa: OFF (PRG 1,5 s)"); }
  Serial.printf("[BOTON] LoRa %s\n", radioOn ? "ENCENDIDO (nueva union)" : "APAGADO (el control sigue)");
  digitalWrite(PIN_LED, HIGH); delay(150); digitalWrite(PIN_LED, LOW);
  pantallaMensaje("LoRa", radioOn ? "ON" : "OFF"); delay(900);
}

void atenderBoton() {
  static bool abajo = false, hecho = false;
  static uint32_t t0 = 0, ultBarra = 0;
  bool p = digitalRead(PIN_BOTON) == LOW;
  uint32_t ahora = millis();
  if (p && !abajo) { abajo = true; botonAbajo = true; hecho = false; t0 = ahora; return; }
  if (p && abajo && !hecho) {
    uint32_t d = ahora - t0;
    if (d >= T_APAGAR_MS) {                          // 3 s: apagar o encender la Heltec
      hecho = true;
      if (loraOn) accionApagar(); else accionEncender();
    } else if (d > 250 && (uint32_t)(ahora - ultBarra) >= 60) {
      ultBarra = ahora; barraBoton(d);
    }
    return;
  }
  if (!p && abajo) {
    uint32_t d = ahora - t0;
    abajo = false; botonAbajo = false;
    if (!hecho && loraOn && d >= T_LORA_MS) accionLoRa();           // 1,5 s a 3 s: LoRa ON/OFF
    else if (!hecho && loraOn && d >= 40 && d < 250 && radioOn && unido) { envioYa = true; Serial.println("[BOTON] envio inmediato"); }
    if (loraOn) oledDibujar(); else oledApagar();                    // quita la barra
  }
}

// ---------------------------------------------------------------------
void setup() {
  Serial.setRxBufferSize(1024);
  Serial.begin(115200);
  Serial.print("\n[INICIO] Nodo del tanque TR-01 (Heltec V3)\nA,0,0\n");
  muestras = xQueueCreate(1, sizeof(Muestra));
  if (!muestras || xTaskCreate(tareaControl, "control", 4096, nullptr, 2, nullptr) != pdPASS) {
    Serial.println("[ERROR] sin tarea de control");
    while (true) delay(1000);
  }
  delay(1200);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BOTON, INPUT_PULLUP);
  oledIniciar();
  SPI.begin(PIN_LORA_SCK, PIN_LORA_MISO, PIN_LORA_MOSI, PIN_LORA_NSS);
  int16_t st = radio.begin(915.0, 125.0, 7, 5, RADIOLIB_LORAWAN_LORA_SYNC_WORD, 10, 8, TCXO_V);
  if (st != RADIOLIB_ERR_NONE) { Serial.printf("[ERROR] radio.begin %d\n", st); while (true) delay(1000); }
  radio.setDio2AsRfSwitch(true);
  radio.setCurrentLimit(140);
  nvs.begin("lorawan", false);
  st = node.beginOTAA(LW_JOIN_EUI, LW_DEV_EUI, LW_APP_KEY, LW_APP_KEY);      // 1.0.x: NwkKey = AppKey
  if (st != RADIOLIB_ERR_NONE) { Serial.printf("[ERROR] beginOTAA %d\n", st); while (true) delay(1000); }
  cargarNonces();
  proxJoinMs = millis(); proxEnvioMs = millis();
  oledDibujar();
}

void loop() {
  uint32_t ahora = millis();
  bool dato = actualizarVista();
  atenderBoton();
  if (!loraOn || !radioOn) {                                     // Heltec o LoRa apagados por el operador
    proxJoinMs = proxEnvioMs = ahora;
  } else if (dato) {                                                   // solo se usa la radio si la planta esta hablando
    if (!unido) {
      if (!proxJoinMs || (int32_t)(ahora - proxJoinMs) >= 0) {
        if (intentarUnion()) proxEnvioMs = millis() + 2000;
        else { radioDormir(); proxJoinMs = millis() + REINTENTO_JOIN_S * 1000UL; }
      }
    } else if (envioYa || (int32_t)(ahora - proxEnvioMs) >= 0) {
      envioYa = false;
      enviarTrama();
      proxEnvioMs = millis() + TX_PERIODO_S * 1000UL;
    }
  }
  else {
    envioYa = false;
    if ((int32_t)(ahora - proxJoinMs) >= 0) proxJoinMs = ahora;
    if ((int32_t)(ahora - proxEnvioMs) >= 0) proxEnvioMs = ahora;
  }
  if (!botonAbajo && loraOn && millis() - ultOledMs >= 1000) { oledDibujar(); ultOledMs = millis(); }
  delay(10);
}
