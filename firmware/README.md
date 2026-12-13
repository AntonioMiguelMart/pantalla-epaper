# Programa de la pantalla (reTerminal E1001)

## Instalarlo

Abre `https://antoniomiguelmart.github.io/pantalla-epaper/instalar.html` en Chrome o Edge, conecta la
pantalla por USB-C y pulsa el botón. La primera vez marca «Erase device» para borrar el programa de fábrica.

Después, la pantalla crea la red WiFi **Pantalla-frigo**: conéctate con el móvil, elige tu WiFi (2,4 GHz)
y guarda. Para cambiar de WiFi más adelante, mantén pulsado el **botón verde** (derecha) 5 segundos.

## Qué hace

1. Se despierta cada hora a las y 10, de 7:10 a 23:10, y además a las 20:45 (precios de mañana).
   De noche no se despierta. El botón verde fuerza una actualización.
2. Lee la temperatura y la humedad (SHT40) y la batería, antes de encender el WiFi.
3. Se conecta, pone la hora (NTP) y descarga `indice.txt`. Busca la imagen de su hora
   (`horas/AAAA-MM-DD_HH.bin`); si no está, usa `pantalla.bin`.
4. Si la imagen ha cambiado, la pinta en 4 grises y encima el recuadro de abajo a la derecha
   (estancia, humedad, batería y «Actualizado HH:MM»). Guarda la imagen en la memoria por si
   luego falla la conexión.
5. Vuelve a dormir (sueño profundo) hasta la siguiente hora.

Una vez al día (y cada vez que se pulsa el botón verde) descarga `firmware/version.txt`; si no coincide con
la versión instalada, descarga `firmware/app.bin`, se lo instala por WiFi y se reinicia. Con la batería por
debajo del 20 % lo deja para otro día. Compilado a mano (versión `local`) no se actualiza solo.

**Mapa del tiempo:** el botón de la izquierda descarga `mapa_hoy.bin` y el del centro
`mapa_manana.bin` (Murcia, Albacete, Alicante y Almería, con los avisos de AEMET) y lo pinta tal cual,
sin el recuadro. Pulsando el mismo botón otra vez vuelve a la vista normal; con el otro cambia de día;
si no, vuelve sola en la siguiente actualización programada.

Si falla la conexión dos veces seguidas, pinta la última imagen con «Sin WiFi» en el recuadro.
Una vez al día limpia la tinta en blanco y negro antes de pintar, para que no queden restos.

## Archivos

| Archivo | Qué es |
| --- | --- |
| `pantalla/pantalla.ino` | El programa |
| `pantalla/config.h` | Ajustes: dirección de las imágenes, horario, nombre de la estancia, red de configuración |
| `pantalla/driver.h` | Placa para la librería Seeed_GFX (`BOARD_SCREEN_COMBO 520`) |
| `pantalla/version.h` | Versión del programa; GitHub pone el commit al compilar |
| `pantalla/fuente.h` | Letras de la fuente Inter que usa el recuadro, generadas con `generar_fuente.py` |
| `generar_fuente.py` | Genera `fuente.h`; con `--comprobar` compara el resultado con Pillow |

## Compilación

La hace GitHub (`.github/workflows/firmware.yml`) cada vez que cambia algo en `firmware/`:
placa `esp32:esp32:XIAO_ESP32S3` con `PSRAM=opi`, librerías **Seeed_GFX** (versión fijada en el flujo)
y **WiFiManager**. El resultado se guarda en la versión `firmware` del repositorio y se publica
junto a la web, en `firmware/`: las cuatro partes para el instalador (`bootloader.bin`, `partitions.bin`,
`boot_app0.bin`, `app.bin`, descritas en `manifest.json` para ESP Web Tools) y `version.txt`.
Instalar por partes no toca la memoria donde se guarda el WiFi.

Para compilarlo a mano en el Arduino IDE: paquete de placas ESP32 de Espressif, placa
`XIAO_ESP32S3`, `PSRAM: OPI PSRAM`, e instalar Seeed_GFX (ZIP desde GitHub) y WiFiManager.

## Pines usados (wiki de Seeed)

Pantalla: SCK 7, MOSI 9, CS 10, DC 11, RST 12, BUSY 13 · Botón verde (KEY0) 3 · Botones de la izquierda (KEY1, KEY2) 4 y 5 · LED 6 (activo a nivel bajo)
· SHT40 en I2C SDA 19 / SCL 20, dirección 0x44 · Batería: ADC 1, activación 21, divisor ×2
· Registro por el puerto serie del USB (GPIO 43/44, 115200 baudios).
