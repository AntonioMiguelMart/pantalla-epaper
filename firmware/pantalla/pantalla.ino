/*
 * Pantalla del frigo — reTerminal E1001 (ESP32-S3, tinta electrónica de 7,5", 800x480, 4 grises)
 *
 * Cada vez que se despierta:
 *   1. Lee la temperatura y la humedad (SHT40) y la batería.
 *   2. Se conecta al WiFi y pone la hora en punto (NTP).
 *   3. Descarga indice.txt y busca la imagen de su hora (horas/AAAA-MM-DD_HH.bin, 2 bits por píxel).
 *      Si no la encuentra, usa la última que generó GitHub (pantalla.bin).
 *   4. Si la imagen es nueva, la pinta en 4 grises y encima el recuadro de abajo a la derecha:
 *      estancia, humedad, batería y hora de actualización.
 *   5. Vuelve a dormir hasta la siguiente hora (de noche no se despierta).
 *
 * Botón verde (el de la derecha): pulsación corta = actualizar ya (y buscar programa nuevo);
 * mantenido 5 segundos = configurar el WiFi (la pantalla explica cómo).
 * Botones de la izquierda: mapa del tiempo del sureste. El de la izquierda, el de hoy
 * (mapa_hoy.bin); el del centro, el de mañana (mapa_manana.bin). Pulsando el mismo otra vez se
 * vuelve a la vista normal, con el otro se cambia de día, y si no se toca nada vuelve sola en la
 * siguiente actualización.
 *
 * Una vez al día comprueba si GitHub ha publicado un programa nuevo (firmware/version.txt)
 * y, si lo hay, se lo instala solo por WiFi (firmware/app.bin) y se reinicia.
 */
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <HTTPUpdate.h>
#include <WiFiManager.h>
#include <Wire.h>
#include <LittleFS.h>
#include <time.h>
#include <esp_sleep.h>
#include <driver/rtc_io.h>
#include "TFT_eSPI.h"
#include "config.h"
#include "fuente.h"
#include "version.h"

#ifndef EPAPER_ENABLE
#error "Falta driver.h con BOARD_SCREEN_COMBO 520 (reTerminal E1001)"
#endif

// ---------- Pines del reTerminal E1001 (wiki de Seeed) ----------
static const int PIN_BOTON_VERDE = 3;   // KEY0, el de la derecha; despierta al ESP32
static const int PIN_BOTON_CENTRO = 4;  // KEY1
static const int PIN_BOTON_IZQ = 5;     // KEY2
static const uint64_t MASCARA_MAPA = (1ULL << PIN_BOTON_CENTRO) | (1ULL << PIN_BOTON_IZQ);
static const uint64_t MASCARA_BOTONES = (1ULL << PIN_BOTON_VERDE) | MASCARA_MAPA;
static const int PIN_LED = 6;           // LED, se enciende con LOW
static const int PIN_BAT_ADC = 1;       // tensión de la batería / 2
static const int PIN_BAT_ACTIVAR = 21;  // activa el divisor para medir la batería
static const int PIN_SDA = 19, PIN_SCL = 20;
static const uint8_t SHT40 = 0x44;
#define LOG Serial1                      // GPIO43/44, el puerto serie del USB
#define TXT_(x) #x
#define TXT(x) TXT_(x)

// ---------- Imagen ----------
static const int ANCHO = 800, ALTO = 480;
static const size_t TAM_BIN = ANCHO * ALTO / 4;  // 96.000 bytes
// Recuadro que pinta la pantalla (el mismo que deja libre el generador: PANEL_LOCAL en render.py)
static const int PANEL_X0 = 569, PANEL_Y0 = 394, PANEL_X1 = ANCHO - 1, PANEL_Y1 = ALTO - 1;
enum { NEGRO = 0, OSCURO = 1, CLARO = 2, BLANCO = 3 };

// ---------- Lo que se recuerda durante el sueño profundo ----------
RTC_DATA_ATTR char claveMostrada[24] = "";
RTC_DATA_ATTR char versionMostrada[16] = "";
RTC_DATA_ATTR time_t objetivo = 0;       // a qué hora tocaba despertarse
RTC_DATA_ATTR int diaLimpieza = -1;      // día del año de la última limpieza en blanco y negro
RTC_DATA_ATTR uint8_t fallosSeguidos = 0;
RTC_DATA_ATTR int diaRevision = -1;      // día del año de la última búsqueda de programa nuevo
RTC_DATA_ATTR uint8_t mapaVisto = 0;     // 0 vista normal, 1 mapa de hoy, 2 mapa de mañana

EPaper epaper;
static uint8_t* fb = nullptr;   // memoria de la pantalla en modo 4 grises (4 bits por píxel)

struct Lecturas {
  bool sensorOk = false;
  float temp = 0, hum = 0;
  float voltios = 0;
  int bateria = -1;
};
static Lecturas lect;

// =====================================================================
// Dibujo sobre la memoria de 4 bits por píxel (el píxel par en los 4 bits altos)
// =====================================================================
static inline void ponerPixel(int x, int y, uint8_t v) {
  if (x < 0 || y < 0 || x >= ANCHO || y >= ALTO) return;
  uint8_t* p = &fb[(y * ANCHO + x) >> 1];
  if (!(x & 1)) *p = (*p & 0x0F) | (v << 4);
  else *p = (*p & 0xF0) | v;
}

static inline uint8_t leerPixel(int x, int y) {
  uint8_t b = fb[(y * ANCHO + x) >> 1];
  return (x & 1) ? (b & 0x0F) : (b >> 4);
}

static void rectangulo(int x0, int y0, int x1, int y1, uint8_t v) {  // relleno, extremos incluidos
  for (int y = y0; y <= y1; y++)
    for (int x = x0; x <= x1; x++) ponerPixel(x, y, v);
}

static void rectanguloRedondeado(int x0, int y0, int x1, int y1, int r, uint8_t v) {
  for (int y = y0; y <= y1; y++)
    for (int x = x0; x <= x1; x++) {
      int dx = x < x0 + r ? x0 + r - x : (x > x1 - r ? x - (x1 - r) : 0);
      int dy = y < y0 + r ? y0 + r - y : (y > y1 - r ? y - (y1 - r) : 0);
      if (dx * dx + dy * dy <= r * r) ponerPixel(x, y, v);
    }
}

static void marco(int x0, int y0, int x1, int y1, int grosor, uint8_t v) {  // como Pillow: hacia dentro
  for (int k = 0; k < grosor; k++) {
    rectangulo(x0 + k, y0 + k, x1 - k, y0 + k, v);
    rectangulo(x0 + k, y1 - k, x1 - k, y1 - k, v);
    rectangulo(x0 + k, y0 + k, x0 + k, y1 - k, v);
    rectangulo(x1 - k, y0 + k, x1 - k, y1 - k, v);
  }
}

static uint32_t siguienteCaracter(const char*& s) {  // UTF-8 -> punto de código
  uint8_t c = (uint8_t)*s++;
  if (c < 0x80) return c;
  if ((c & 0xE0) == 0xC0 && *s) return ((c & 0x1F) << 6) | ((uint8_t)*s++ & 0x3F);
  if ((c & 0xF0) == 0xE0 && s[0] && s[1]) {
    uint32_t cp = ((c & 0x0F) << 12) | (((uint8_t)s[0] & 0x3F) << 6) | ((uint8_t)s[1] & 0x3F);
    s += 2;
    return cp;
  }
  return '?';
}

static const Glifo* buscarGlifo(const Fuente& f, uint32_t cp) {
  int lo = 0, hi = f.n - 1;
  while (lo <= hi) {
    int m = (lo + hi) / 2;
    if (f.glifos[m].cp == cp) return &f.glifos[m];
    if (f.glifos[m].cp < cp) lo = m + 1; else hi = m - 1;
  }
  return cp == '?' ? nullptr : buscarGlifo(f, '?');
}

static int kern(const Fuente& f, uint32_t a, uint32_t b) {
  uint32_t par = (a << 16) | b;
  int lo = 0, hi = f.nk - 1;
  while (lo <= hi) {
    int m = (lo + hi) / 2;
    if (f.kern[m].par == par) return f.kern[m].k64;
    if (f.kern[m].par < par) lo = m + 1; else hi = m - 1;
  }
  return 0;
}

// Escribe como ImageDraw.text((x, y), texto) de Pillow; devuelve el ancho en píxeles.
// invertido = letras blancas sobre fondo negro.
static int texto(int x, int y, const char* s, const Fuente& f, bool dibujar = true, bool invertido = false) {
  int32_t pluma = 0;  // en 1/64 de píxel
  uint32_t previo = 0;
  while (*s) {
    uint32_t cp = siguienteCaracter(s);
    if (previo) pluma += kern(f, previo, cp);
    previo = cp;
    const Glifo* g = buscarGlifo(f, cp);
    if (!g) continue;
    if (dibujar) {
      int gx = x + ((pluma + 32) >> 6) + g->dx, gy = y + g->dy;
      const uint8_t* d = f.datos + g->off;
      for (int j = 0, i = 0; j < g->h; j++)
        for (int k = 0; k < g->w; k++, i++) {
          uint8_t v = (d[i >> 2] >> (6 - 2 * (i & 3))) & 3;
          int px = gx + k, py = gy + j;
          if (v >= BLANCO || px < 0 || py < 0 || px >= ANCHO || py >= ALTO) continue;
          if (!invertido && v < leerPixel(px, py)) ponerPixel(px, py, v);
          else if (invertido && BLANCO - v > leerPixel(px, py)) ponerPixel(px, py, BLANCO - v);
        }
    }
    pluma += g->adv64;
  }
  return (pluma + 32) >> 6;
}

// Copia la imagen de 2 bits por píxel (4 píxeles por byte, el primero en los bits altos)
static void copiarImagen(const uint8_t* bin) {
  for (size_t i = 0; i < TAM_BIN; i++) {
    uint8_t b = bin[i];
    fb[2 * i] = (((b >> 6) & 3) << 4) | ((b >> 4) & 3);
    fb[2 * i + 1] = (((b >> 2) & 3) << 4) | (b & 3);
  }
}

static void decimal(char* out, size_t n, float v) {  // 21.4 -> "21,4"
  snprintf(out, n, "%.1f", v);
  for (char* p = out; *p; p++)
    if (*p == '.') *p = ',';
}

// Recuadro de abajo a la derecha (mismas posiciones que el bloque panel_local de render.py)
static void pintarRecuadro(const char* pie) {
  rectangulo(PANEL_X0, PANEL_Y0, PANEL_X1, PANEL_Y1, BLANCO);
  const int xr = 580;
  texto(xr, 400, NOMBRE_ESTANCIA, F_SEMI13);
  char t[24];
  if (lect.sensorOk) {
    decimal(t, sizeof t, lect.temp);
    strcat(t, "°");
    texto(xr, 416, t, F_BOLD30);
    snprintf(t, sizeof t, "%d %%", (int)lroundf(lect.hum));
    texto(xr + 92, 426, t, F_MED15);
    texto(xr + 92, 444, "humedad", F_MED11);
  } else {
    texto(xr, 416, "--", F_BOLD30);
  }
  if (lect.bateria >= 0) {
    const int bx = 690, by = 403;
    marco(bx, by, bx + 26, by + 12, 2, OSCURO);
    rectangulo(bx + 26, by + 4, bx + 29, by + 8, OSCURO);
    rectangulo(bx + 3, by + 3, bx + 3 + 20 * lect.bateria / 100, by + 9, lect.bateria <= 15 ? NEGRO : OSCURO);
    snprintf(t, sizeof t, "%d %%", lect.bateria);
    texto(bx + 34, by - 2, t, F_MED12);
  }
  if (lect.bateria >= 0 && lect.bateria <= 15) {
    // Batería baja: franja negra bien visible en lugar de la hora de actualización
    const int x1 = 776;
    rectanguloRedondeado(xr, 459, x1, 476, 5, NEGRO);
    const char* aviso = "CARGAR LA BATERÍA";
    int w = texto(0, 0, aviso, F_BOLD12, false);
    texto(xr + (x1 - xr - w) / 2, 461, aviso, F_BOLD12, true, true);
  } else {
    texto(xr, 458, pie, F_MED11);
  }
}

// Pantalla blanca con un título y unas líneas (configuración del WiFi, errores)
static void pintarMensaje(const char* titulo, const char* const* lineas, int n) {
  memset(fb, (BLANCO << 4) | BLANCO, ANCHO * ALTO / 2);
  texto(40, 40, titulo, F_BOLD26);
  int y = 100;
  for (int i = 0; i < n; i++, y += 30) texto(40, y, lineas[i], F_MED15);
}

// =====================================================================
// Tinta electrónica
// =====================================================================
static bool prepararPantalla(bool limpiar) {
  epaper.begin();
  if (limpiar) {
    epaper.fillScreen(TFT_WHITE);
    epaper.update();
  }
  epaper.initGrayMode(GRAY_LEVEL4);
  fb = (uint8_t*)epaper.getPointer();
  if (!fb) {
    LOG.println("[pantalla] sin memoria para el modo 4 grises (¿PSRAM desactivada?)");
    return false;
  }
  return true;
}

static void refrescar() {
  uint32_t t0 = millis();
  epaper.update();  // refresco completo en 4 grises; luego la pantalla se duerme sola
  LOG.printf("[pantalla] refrescada en %lu ms\n", (unsigned long)(millis() - t0));
}

static bool tocaLimpieza(const struct tm& ahora) {
#if LIMPIEZA_DIARIA
  if (diaLimpieza != ahora.tm_yday) {
    diaLimpieza = ahora.tm_yday;
    return true;
  }
#endif
  return false;
}

// =====================================================================
// Sensores
// =====================================================================
static uint8_t crcSensirion(const uint8_t* d) {
  uint8_t crc = 0xFF;
  for (int i = 0; i < 2; i++) {
    crc ^= d[i];
    for (int b = 0; b < 8; b++) crc = (crc & 0x80) ? (crc << 1) ^ 0x31 : (crc << 1);
  }
  return crc;
}

static void leerSensores() {
  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.beginTransmission(SHT40);
  Wire.write(0xFD);  // medida de alta precisión
  if (Wire.endTransmission() == 0) {
    delay(12);
    uint8_t b[6];
    if (Wire.requestFrom((int)SHT40, 6) == 6) {
      for (int i = 0; i < 6; i++) b[i] = Wire.read();
      if (crcSensirion(b) == b[2] && crcSensirion(b + 3) == b[5]) {
        lect.temp = -45.0f + 175.0f * ((b[0] << 8) | b[1]) / 65535.0f;
        lect.hum = constrain(-6.0f + 125.0f * ((b[3] << 8) | b[4]) / 65535.0f, 0.0f, 100.0f);
        lect.sensorOk = true;
      }
    }
  }
  // Batería: el divisor la deja a la mitad
  pinMode(PIN_BAT_ACTIVAR, OUTPUT);
  digitalWrite(PIN_BAT_ACTIVAR, HIGH);
  delay(10);
  uint32_t mv = 0;
  for (int i = 0; i < 8; i++) mv += analogReadMilliVolts(PIN_BAT_ADC);
  digitalWrite(PIN_BAT_ACTIVAR, LOW);
  lect.voltios = mv / 8 / 1000.0f * 2;
  // Curva aproximada de una batería de litio de 1 celda
  static const float V[] = {3.30, 3.50, 3.60, 3.65, 3.70, 3.75, 3.80, 3.90, 4.00, 4.10, 4.20};
  static const int P[] = {0, 5, 12, 20, 30, 40, 50, 65, 80, 90, 100};
  if (lect.voltios < 2.5f) {
    lect.bateria = -1;  // sin lectura
  } else if (lect.voltios <= V[0]) {
    lect.bateria = 0;
  } else if (lect.voltios >= V[10]) {
    lect.bateria = 100;
  } else {
    for (int i = 1; i < 11; i++)
      if (lect.voltios <= V[i]) {
        lect.bateria = P[i - 1] + (int)((lect.voltios - V[i - 1]) / (V[i] - V[i - 1]) * (P[i] - P[i - 1]));
        break;
      }
  }
  LOG.printf("[sensores] %.2f °C, %.1f %% (ok=%d); batería %.2f V = %d %%\n", lect.temp, lect.hum,
             lect.sensorOk, lect.voltios, lect.bateria);
}

// =====================================================================
// Red
// =====================================================================
static bool descargar(const String& url, uint8_t* buf, size_t capacidad, size_t& len) {
  WiFiClientSecure cli;
  cli.setInsecure();  // solo se descargan imágenes públicas; no se envía nada
  HTTPClient http;
  http.setTimeout(15000);
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  if (!http.begin(cli, url)) return false;
  int code = http.GET();
  if (code != HTTP_CODE_OK) {
    LOG.printf("[red] %s -> HTTP %d\n", url.c_str(), code);
    http.end();
    return false;
  }
  int total = http.getSize();
  Stream* s = http.getStreamPtr();
  len = 0;
  uint32_t t0 = millis();
  while (len < capacidad && (total < 0 || len < (size_t)total) && millis() - t0 < 30000) {
    size_t hay = s->available();
    if (hay) {
      len += s->readBytes(buf + len, std::min(hay, capacidad - len));
    } else if (!http.connected()) {
      break;
    } else {
      delay(5);
    }
  }
  http.end();
  return total < 0 ? len > 0 : len == (size_t)total;
}

static String descargarTexto(const String& url) {
  static char buf[8192];
  size_t len = 0;
  if (!descargar(url, (uint8_t*)buf, sizeof buf - 1, len)) return "";
  buf[len] = 0;
  return String(buf);
}

static bool conectarWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin();  // red guardada al configurarla
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 20000) delay(100);
  bool ok = WiFi.status() == WL_CONNECTED;
  LOG.printf("[wifi] %s (%s) en %lu ms\n", ok ? "conectado" : "sin conexión", WiFi.SSID().c_str(),
             (unsigned long)(millis() - t0));
  return ok;
}

static bool ponerHora() {
  configTzTime(ZONA_HORARIA, "es.pool.ntp.org", "pool.ntp.org", "time.google.com");
  struct tm t;
  bool ok = getLocalTime(&t, 10000) && t.tm_year + 1900 >= 2025;
  LOG.printf("[hora] %s\n", ok ? "sincronizada" : "sin hora");
  return ok;
}

static void apagarWiFi() {
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
}

// =====================================================================
// Dormir
// =====================================================================
static time_t siguienteDespertar(time_t ahora) {
  struct tm base;
  localtime_r(&ahora, &base);
  time_t mejor = 0;
  for (int d = 0; d <= 1; d++) {
    for (int h = HORA_PRIMERA; h <= HORA_ULTIMA + 1; h++) {
      int hh = h, mm = MINUTO;
      if (h == HORA_ULTIMA + 1) { hh = EXTRA_HORA; mm = EXTRA_MINUTO; }  // el despertar extra de la tarde
      struct tm c = base;
      c.tm_mday += d;
      c.tm_hour = hh;
      c.tm_min = mm;
      c.tm_sec = 0;
      c.tm_isdst = -1;
      time_t e = mktime(&c);
      if (e > ahora + 60 && (!mejor || e < mejor)) mejor = e;
    }
  }
  return mejor ? mejor : ahora + 3600;
}

static bool algunBotonPulsado() {
  return digitalRead(PIN_BOTON_VERDE) == LOW || digitalRead(PIN_BOTON_CENTRO) == LOW ||
         digitalRead(PIN_BOTON_IZQ) == LOW;
}

static void dormirSegundos(uint64_t segundos) {
  uint32_t t0 = millis();
  while (algunBotonPulsado() && millis() - t0 < 10000) delay(10);  // que no se despierte solo al soltarlo
  LOG.flush();
  for (int pin : {PIN_BOTON_VERDE, PIN_BOTON_CENTRO, PIN_BOTON_IZQ}) {
    rtc_gpio_pullup_en((gpio_num_t)pin);
    rtc_gpio_pulldown_dis((gpio_num_t)pin);
  }
  esp_sleep_enable_ext1_wakeup(MASCARA_BOTONES, ESP_EXT1_WAKEUP_ANY_LOW);
  esp_sleep_enable_timer_wakeup(segundos * 1000000ULL);
  esp_deep_sleep_start();
}

static void dormir(time_t ahora, bool horaValida) {
  apagarWiFi();
  digitalWrite(PIN_LED, HIGH);
  uint64_t segundos;
  if (horaValida) {
    objetivo = siguienteDespertar(ahora);
    segundos = objetivo - ahora;
    struct tm t;
    localtime_r(&objetivo, &t);
    LOG.printf("[sueño] hasta las %02d:%02d (%llu s)\n", t.tm_hour, t.tm_min, (unsigned long long)segundos);
  } else {
    objetivo = 0;
    segundos = 3600;  // sin hora: se reintenta dentro de una hora
    LOG.println("[sueño] 1 hora (sin hora válida)");
  }
  dormirSegundos(segundos);
}

// =====================================================================
// Configuración del WiFi desde el móvil
// =====================================================================
static bool pulsacionLarga() {
  if (digitalRead(PIN_BOTON_VERDE) != LOW) return false;
  uint32_t t0 = millis();
  while (digitalRead(PIN_BOTON_VERDE) == LOW) {
    digitalWrite(PIN_LED, ((millis() - t0) / 250) % 2 ? HIGH : LOW);
    if (millis() - t0 >= SEGUNDOS_PULSACION_CONFIG * 1000UL) {
      digitalWrite(PIN_LED, LOW);
      return true;
    }
    delay(10);
  }
  digitalWrite(PIN_LED, HIGH);
  return false;
}

static bool configurarWiFi() {
  static const char* const lineas[] = {
    "1. Con el móvil, conéctate a la red WiFi «" RED_CONFIG "».",
    "2. Se abrirá una página. Si no, abre el navegador y entra en 192.168.4.1",
    "3. Pulsa «Configure WiFi», elige tu red (de 2,4 GHz) y escribe la contraseña.",
    "4. Pulsa «Save». La pantalla se actualizará sola en un minuto.",
    "",
    "Tienes " TXT(MINUTOS_CONFIG) " minutos. Para repetirlo más adelante, mantén pulsado",
    "el botón verde (el de la derecha) durante " TXT(SEGUNDOS_PULSACION_CONFIG) " segundos.",
    "",
    "Versión del programa: " VERSION_PROGRAMA,
  };
  if (prepararPantalla(true)) {
    pintarMensaje("Configurar el WiFi", lineas, sizeof lineas / sizeof lineas[0]);
    refrescar();
  }
  WiFiManager wm;
  wm.setConfigPortalTimeout(MINUTOS_CONFIG * 60);
  wm.setConnectTimeout(20);
  wm.setTitle("Pantalla del frigo");
  bool ok = wm.startConfigPortal(RED_CONFIG);
  LOG.printf("[wifi] configuración %s\n", ok ? "guardada" : "sin terminar");
  return ok;
}

// =====================================================================
// Programa principal
// =====================================================================
static bool mostrarGuardada(const char* pie, const struct tm* ahora) {
  File f = LittleFS.open("/ultima.bin", "r");
  if (!f || f.size() != TAM_BIN) return false;
  uint8_t* bin = (uint8_t*)ps_malloc(TAM_BIN);
  if (!bin) return false;
  f.read(bin, TAM_BIN);
  f.close();
  bool ok = prepararPantalla(ahora && tocaLimpieza(*ahora));
  if (ok) {
    copiarImagen(bin);
    pintarRecuadro(pie);
    refrescar();
    mapaVisto = 0;
  }
  free(bin);
  return ok;
}

// =====================================================================
// Actualización del programa por WiFi
// =====================================================================
static void revisarPrograma(bool forzar, const struct tm& ahora) {
  if (strcmp(VERSION_PROGRAMA, "local") == 0) return;  // compilado a mano: no se toca
  if (!forzar && diaRevision == ahora.tm_yday) return;   // una vez al día, o con el botón
  diaRevision = ahora.tm_yday;
  String publicada = descargarTexto(String(URL_BASE) + "firmware/version.txt?t=" + String((uint32_t)time(nullptr)));
  publicada.trim();
  LOG.printf("[programa] instalado %s, publicado %s\n", VERSION_PROGRAMA, publicada.c_str());
  if (publicada.length() < 7 || publicada == VERSION_PROGRAMA) return;
  if (lect.bateria >= 0 && lect.bateria < 20) {
    LOG.println("[programa] batería baja: lo intentará otro día");
    return;
  }
  WiFiClientSecure cli;
  cli.setInsecure();
  httpUpdate.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  httpUpdate.setLedPin(PIN_LED, LOW);
  httpUpdate.rebootOnUpdate(true);  // si va bien, se reinicia con el programa nuevo y repinta
  t_httpUpdate_return r = httpUpdate.update(cli, String(URL_BASE) + "firmware/app.bin?v=" + publicada);
  LOG.printf("[programa] no se ha actualizado (%d): %s\n", (int)r, httpUpdate.getLastErrorString().c_str());
  digitalWrite(PIN_LED, HIGH);
}

void setup() {
  LOG.begin(115200, SERIAL_8N1, 44, 43);
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, HIGH);
  pinMode(PIN_BOTON_VERDE, INPUT);  // ya tienen resistencia a positivo en la placa
  pinMode(PIN_BOTON_CENTRO, INPUT);
  pinMode(PIN_BOTON_IZQ, INPUT);
  setenv("TZ", ZONA_HORARIA, 1);
  tzset();

  esp_sleep_wakeup_cause_t causa = esp_sleep_get_wakeup_cause();
  uint64_t botones = causa == ESP_SLEEP_WAKEUP_EXT1 ? esp_sleep_get_ext1_wakeup_status() : 0;
  bool porBoton = (botones & (1ULL << PIN_BOTON_VERDE)) != 0;  // el verde
  bool porMapa = (botones & MASCARA_MAPA) != 0;                 // uno de la izquierda
  bool porReloj = causa == ESP_SLEEP_WAKEUP_TIMER;
  // Izquierda = mapa de hoy; centro = mapa de mañana; el mismo otra vez = volver.
  // Con el reloj, el verde o al encender, siempre vista normal.
  uint8_t pedido = (botones & (1ULL << PIN_BOTON_IZQ)) ? 1 : (botones & (1ULL << PIN_BOTON_CENTRO)) ? 2 : 0;
  uint8_t verMapa = (porMapa && pedido != mapaVisto) ? pedido : 0;
  const char* claveMapa = verMapa == 2 ? "mapa_manana" : "mapa_hoy";
  LOG.printf("\n[inicio] %s · programa %s\n",
             porMapa ? (verMapa == 1 ? "botón: mapa de hoy" : verMapa == 2 ? "botón: mapa de mañana" : "botón: vuelta")
                     : porBoton ? "botón" : porReloj ? "reloj" : "encendido",
             VERSION_PROGRAMA);

  leerSensores();  // lo primero, antes de que el WiFi caliente la placa
  bool forzar = !porReloj;  // al encender o con el botón se pinta siempre
  bool config = !porMapa && (porBoton || !porReloj) && pulsacionLarga();
  LittleFS.begin(true);

  // Con el WiFi apagado no se puede leer la red guardada (y parecería que hay una): se enciende antes
  WiFi.mode(WIFI_STA);
  WiFiManager wmc;
  bool conectado;
  if (config || !wmc.getWiFiIsSaved()) {
    conectado = configurarWiFi();
    forzar = true;
  } else {
    conectado = conectarWiFi();
    // Recién encendida (o recién instalada), si la red guardada no responde, se ofrece configurarla
    if (!conectado && !porReloj && !porBoton && !porMapa) conectado = configurarWiFi();
  }

  time_t ahora = time(nullptr);
  bool horaOk = conectado && ponerHora();
  ahora = time(nullptr);
  struct tm local;
  localtime_r(&ahora, &local);

  // Despertar adelantado (el reloj interno se desvía un poco): se vuelve a dormir hasta su hora.
  // Si estaba en el mapa, este despertar sí sirve para volver a la vista normal.
  if (porReloj && horaOk && objetivo && ahora < objetivo - 90 && !mapaVisto) {
    LOG.println("[inicio] me he despertado antes de tiempo");
    apagarWiFi();
    dormirSegundos(objetivo - ahora);
  }

  char pie[40];
  if (!conectado || !horaOk) {
    fallosSeguidos++;
    // Al primer fallo no se toca la pantalla; al segundo seguido (o si se ha pedido con el botón) se avisa
    if (forzar || fallosSeguidos == 2) {
      strlcpy(pie, conectado ? "Sin hora de internet" : "Sin WiFi", sizeof pie);
      if (!mostrarGuardada(pie, nullptr) && prepararPantalla(false)) {
        static const char* const l[] = {
          "No he podido conectarme a internet.",
          "Comprueba que el WiFi llega hasta aquí y que es de 2,4 GHz.",
          "Para configurar otra red, mantén pulsado el botón verde 5 segundos.",
        };
        pintarMensaje("Sin conexión", l, 3);
        refrescar();
      }
    }
    dormir(ahora, false);
  }

  revisarPrograma(porBoton, local);  // si hay programa nuevo, se instala y se reinicia

  // Imagen de esta hora (o el mapa)
  char clave[24];
  strftime(clave, sizeof clave, "%Y-%m-%d_%H", &local);
  String indice = descargarTexto(String(URL_BASE) + "indice.txt?t=" + String((uint32_t)ahora));
  String ruta = "pantalla.bin", version = "";
  int desde = 0;
  while (desde < (int)indice.length()) {
    int fin = indice.indexOf('\n', desde);
    if (fin < 0) fin = indice.length();
    String linea = indice.substring(desde, fin);
    desde = fin + 1;
    int esp = linea.indexOf(' ');
    if (esp < 0) continue;
    String k = linea.substring(0, esp), v = linea.substring(esp + 1);
    v.trim();
    if (k == "actual" && version == "") version = v;
    if (verMapa && k == claveMapa) {
      ruta = k + ".bin";
      version = v;
      break;
    }
    if (!verMapa && k == clave) {
      ruta = "horas/" + k + ".bin";
      version = v;
      break;
    }
  }
  if (verMapa && ruta != String(claveMapa) + ".bin") {
    LOG.printf("[mapa] %s no está publicado: se queda la vista normal\n", claveMapa);
    verMapa = 0;
  }
  LOG.printf("[imagen] %s versión %s\n", ruta.c_str(), version.c_str());
  if (porMapa || mapaVisto) forzar = true;  // al entrar en un mapa o al volver de él siempre se pinta

  bool nueva = version == "" || strcmp(version.c_str(), versionMostrada) != 0 || strcmp(clave, claveMostrada) != 0;
  if (!forzar && !nueva) {
    LOG.println("[imagen] sin cambios");
    fallosSeguidos = 0;
    dormir(ahora, true);
  }

  uint8_t* bin = (uint8_t*)ps_malloc(TAM_BIN);
  size_t len = 0;
  String url = String(URL_BASE) + ruta + "?v=" + (version.length() ? version : String((uint32_t)ahora));
  bool ok = bin && descargar(url, bin, TAM_BIN, len) && len == TAM_BIN;
  strftime(pie, sizeof pie, "Actualizado %H:%M", &local);
  if (ok && verMapa) {
    fallosSeguidos = 0;
    if (prepararPantalla(false)) {
      copiarImagen(bin);  // el mapa va tal cual, sin el recuadro
      refrescar();
      mapaVisto = verMapa;
      strlcpy(claveMostrada, claveMapa, sizeof claveMostrada);  // así la próxima actualización vuelve a precios
    }
  } else if (ok) {
    fallosSeguidos = 0;
    mapaVisto = 0;
    File f = LittleFS.open("/ultima.bin", "w");
    if (f) {
      f.write(bin, TAM_BIN);
      f.close();
    }
    if (prepararPantalla(tocaLimpieza(local))) {
      copiarImagen(bin);
      pintarRecuadro(pie);
      refrescar();
      strlcpy(claveMostrada, clave, sizeof claveMostrada);
      strlcpy(versionMostrada, version.c_str(), sizeof versionMostrada);
    }
  } else {
    LOG.printf("[imagen] descarga fallida (%u bytes)\n", (unsigned)len);
    fallosSeguidos++;
    if (forzar || fallosSeguidos == 2) mostrarGuardada("Sin imagen nueva", &local);
  }
  if (bin) free(bin);
  dormir(ahora, true);
}

void loop() {}
