"""Genera firmware/pantalla/fuente.h: los caracteres de la fuente Inter que dibuja la propia pantalla.

La pantalla pinta el recuadro de la cocina, la batería y la hora encima de la imagen que descarga.
Para que se vea igual que el resto (que dibuja el generador con Pillow), las letras se rasterizan
aquí con Pillow, se pasan a los mismos 4 grises y se guardan como mapas de 2 bits por píxel.

Uso:  python firmware/generar_fuente.py            (escribe firmware/pantalla/fuente.h)
      python firmware/generar_fuente.py --comprobar (compara con Pillow los textos del recuadro)
"""
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "generador"))
from PIL import Image, ImageDraw  # noqa: E402
from render import BLACK, DARK, GRISES, LIGHT, WHITE, font  # noqa: E402

# (nombre en C, estilo, tamaño). Las mismas que usa render.py para el recuadro, más las de la
# pantalla de configuración del WiFi.
FUENTES = [
    ("F_SEMI13", "SemiBold", 13),
    ("F_BOLD30", "Bold", 30),
    ("F_MED15", "Medium", 15),
    ("F_MED11", "Medium", 11),
    ("F_MED12", "Medium", 12),
    ("F_BOLD26", "Bold", 26),
    ("F_BOLD12", "Bold", 12),
]
CARACTERES = [chr(c) for c in range(32, 127)] + list("ÁÉÍÓÚÜÑáéíóúüñ°·¿¡–«»")
NIVEL = {BLACK: 0, DARK: 1, LIGHT: 2, WHITE: 3}


def cuantizar(v):
    return NIVEL[min(GRISES, key=lambda c: abs(c - v))]


def glifo(f, ch):
    """Mapa del carácter con origen en (0, 0) como lo pone ImageDraw.text: desplazamiento, tamaño, avance."""
    l, t, r, b = f.getbbox(ch)
    adv64 = round(f.getlength(ch) * 64)
    if r <= l or b <= t:
        return 0, 0, 0, 0, adv64, []
    im = Image.new("L", (r - l, b - t), 255)
    ImageDraw.Draw(im).text((-l, -t), ch, font=f, fill=0)
    px = im.load()
    niveles = [cuantizar(px[x, y]) for y in range(b - t) for x in range(r - l)]
    return l, t, r - l, b - t, adv64, niveles


def kerning(f):
    """Ajustes entre pares de letras (en 1/64 de píxel), como los aplica Pillow."""
    ancho = {c: f.getlength(c) for c in CARACTERES}
    pares = {}
    for a in CARACTERES:
        for b in CARACTERES:
            k = round((f.getlength(a + b) - ancho[a] - ancho[b]) * 64)
            if k:
                pares[(ord(a) << 16) | ord(b)] = k
    return pares


def empaquetar(niveles):
    out = bytearray()
    for i in range(0, len(niveles), 4):
        b = 0
        for k in range(4):
            b = (b << 2) | (niveles[i + k] if i + k < len(niveles) else 3)
        out.append(b)
    return bytes(out)


def componer(img, x, y, texto, f):
    """Lo mismo que hace la pantalla (dibujarTexto en pantalla.ino), para comprobarlo aquí."""
    px = img.load()
    pen = 0
    kern = kerning(f)
    previo = None
    for ch in texto:
        if previo is not None:
            pen += kern.get((ord(previo) << 16) | ord(ch), 0)
        previo = ch
        l, t, w, h, adv64, niv = glifo(f, ch)
        gx, gy = x + ((pen + 32) >> 6) + l, y + t
        for j in range(h):
            for i in range(w):
                v = niv[j * w + i]
                if v < 3 and 0 <= gx + i < img.width and 0 <= gy + j < img.height:
                    actual = NIVEL[px[gx + i, gy + j]]
                    px[gx + i, gy + j] = GRISES[min(v, actual)]
        pen += adv64
    return (pen + 32) >> 6


def comprobar():
    textos = [("SemiBold", 13, "COCINA"), ("Bold", 30, "21,4°"), ("Bold", 30, "-3,8°"), ("Medium", 15, "58 %"),
              ("Medium", 11, "humedad"), ("Medium", 12, "87 %"), ("Medium", 11, "Actualizado 18:03"),
              ("Bold", 26, "Configurar el WiFi"), ("Medium", 15, "Conéctate a «Pantalla-frigo» y ábrela")]
    peor = 0
    muestras = []
    for estilo, tam, t in textos:
        f = font(estilo, tam)
        a = Image.new("L", (420, 60), 255)
        ImageDraw.Draw(a).text((5, 5), t, font=f, fill=0)
        a = a.point(lambda v: min(GRISES, key=lambda c: abs(c - v)))
        b = Image.new("L", (420, 60), 255)
        ancho = componer(b, 5, 5, t, f)
        dif = sum(1 for p, q in zip(a.tobytes(), b.tobytes()) if p != q)
        tinta = sum(1 for p in a.tobytes() if p != 255)
        muestras.append((a, b))
        peor = max(peor, dif / max(tinta, 1))
        print(f"{estilo} {tam:>2} {t!r:42} píxeles distintos: {dif:4d} de {tinta:5d} con tinta; "
              f"ancho {ancho} (Pillow {round(f.getlength(t))})")
    print(f"peor diferencia: {peor:.1%}")
    hoja = Image.new("L", (850, 62 * len(muestras)), 255)
    for k, (a, b) in enumerate(muestras):
        hoja.paste(a, (0, k * 62)); hoja.paste(b, (430, k * 62))
    hoja.save(os.path.join(os.environ.get("TMPDIR", "/tmp"), "comprobar_fuente.png"))
    return peor


def main():
    if "--comprobar" in sys.argv:
        sys.exit(0 if comprobar() < 0.25 else 1)
    lineas = ["// Generado por firmware/generar_fuente.py a partir de la fuente Inter (SIL Open Font License).",
              "// No editar a mano.",
              "#pragma once", "#include <stdint.h>", "",
              "struct Glifo { uint16_t cp; int8_t dx, dy; uint8_t w, h; uint16_t adv64; uint32_t off; };",
              "struct Kern { uint32_t par; int16_t k64; };",
              "struct Fuente { const Glifo* glifos; uint16_t n; const uint8_t* datos; const Kern* kern; uint16_t nk; };",
              ""]
    total = 0
    for nombre, estilo, tam in FUENTES:
        f = font(estilo, tam)
        datos = bytearray()
        glifos = []
        for ch in sorted(CARACTERES, key=ord):
            l, t, w, h, adv64, niv = glifo(f, ch)
            glifos.append((ord(ch), l, t, w, h, adv64, len(datos)))
            datos += empaquetar(niv)
        total += len(datos) + 12 * len(glifos)
        lineas.append(f"// Inter {estilo} {tam} px: {len(glifos)} caracteres, {len(datos)} bytes")
        lineas.append(f"static const uint8_t {nombre}_DATOS[] = {{")
        for i in range(0, len(datos), 24):
            lineas.append("  " + ",".join(f"0x{b:02x}" for b in datos[i:i + 24]) + ",")
        lineas.append("};")
        lineas.append(f"static const Glifo {nombre}_GLIFOS[] = {{")
        for g in glifos:
            lineas.append("  {%d,%d,%d,%d,%d,%d,%d}," % g)
        lineas.append("};")
        kern = sorted(kerning(f).items())
        total += 6 * len(kern)
        lineas.append(f"static const Kern {nombre}_KERN[] = {{")
        for i in range(0, len(kern), 8):
            lineas.append("  " + "".join("{0x%08x,%d}," % kv for kv in kern[i:i + 8]))
        lineas.append("};")
        lineas.append(f"static const Fuente {nombre} = {{{nombre}_GLIFOS, {len(glifos)}, {nombre}_DATOS, "
                      f"{nombre}_KERN, {len(kern)}}};")
        lineas.append("")
    destino = os.path.join(RAIZ, "firmware", "pantalla", "fuente.h")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lineas))
    print(f"{destino}: {total / 1024:.0f} KB")


if __name__ == "__main__":
    main()
