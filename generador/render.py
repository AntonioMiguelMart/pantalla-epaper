"""Dibuja la pantalla de 800x480 en 4 grises (reTerminal E1001).

    dibujar(datos) -> PIL.Image en modo "L" con solo 4 valores: 0, 85, 170, 255

Ejemplo sin conexión:  python3 generador/render.py --ejemplo salida.png [hoy|manana] [hora]
"""
import math
import os
import sys
from PIL import Image, ImageDraw, ImageFont

W, H = 800, 480
BLACK, DARK, LIGHT, WHITE = 0, 85, 170, 255
GRISES = (BLACK, DARK, LIGHT, WHITE)
FUENTES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fuentes")
# Recuadro inferior derecho que rellena la propia pantalla (cocina, batería y hora de actualización)
PANEL_LOCAL = (568, 396, 776, 476)

_cache = {}


def font(estilo, tam):
    k = (estilo, tam)
    if k not in _cache:
        _cache[k] = ImageFont.truetype(os.path.join(FUENTES, f"Inter-{estilo}.otf"), tam)
    return _cache[k]


def eur(v, n=3):
    return f"{v:.{n}f}".replace(".", ",")


def ventana(precios, desde=0, n=3, peor=False):
    m = [(sum(precios[i:i + n]) / n, i) for i in range(desde, len(precios) - n + 1)]
    return (max if peor else min)(m)


def limon(d, cx, cy, k=1.0):
    """Limón de unos 26 px: cuerpo ovalado con un pezón en cada punta, inclinado, con hoja."""
    ang = math.radians(-20)
    ca, sa = math.cos(ang), math.sin(ang)

    def rot(x, y):
        return cx + x * ca - y * sa, cy + x * sa + y * ca

    pts = []
    for i in range(72):
        t = 2 * math.pi * i / 72
        rx = 10.5 * k * (1 + 0.32 * abs(math.cos(t)) ** 14)  # puntas marcadas
        pts.append(rot(rx * math.cos(t), 7.5 * k * math.sin(t)))
    d.polygon(pts, fill=LIGHT, outline=BLACK, width=2)
    d.arc([*rot(-6 * k, -4 * k), *rot(2 * k, 2 * k)], 190, 260, fill=WHITE, width=2)  # brillo
    # Hoja en la punta derecha: dos arcos que se juntan en punta, y el rabito
    base = rot(13 * k, -1 * k)
    hoja = []
    for i in range(13):
        t = i / 12
        hoja.append((base[0] + 12 * k * t, base[1] - 10 * k * t - 4 * k * math.sin(math.pi * t)))
    for i in range(12, -1, -1):
        t = i / 12
        hoja.append((base[0] + 12 * k * t, base[1] - 10 * k * t + 3 * k * math.sin(math.pi * t)))
    d.polygon(hoja, fill=DARK, outline=BLACK)
    d.line([base, (base[0] + 9 * k, base[1] - 7.5 * k)], fill=LIGHT, width=1)  # nervio


def flecha_viento(d, cx, cy, grados, col, t=1.0):
    """Flecha hacia donde sopla el viento (grados = de dónde viene, como en meteorología)."""
    ang = math.radians((grados + 180) % 360)
    dx, dy = math.sin(ang), -math.cos(ang)
    px, py = -dy, dx
    d.polygon([(cx + dx * 7 * t, cy + dy * 7 * t),
               (cx - dx * 5 * t + px * 5 * t, cy - dy * 5 * t + py * 5 * t),
               (cx - dx * 2 * t, cy - dy * 2 * t),
               (cx - dx * 5 * t - px * 5 * t, cy - dy * 5 * t - py * 5 * t)], fill=col)


def iconos_para(d):
    """Funciones de dibujo de iconos (icono del tiempo y gota) sobre el ImageDraw d."""
    def sol(cx, cy, r):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=BLACK)
        for k in range(8):
            a = k * math.pi / 4
            d.line([(cx + math.cos(a) * (r + 2), cy + math.sin(a) * (r + 2)),
                    (cx + math.cos(a) * (r + 5), cy + math.sin(a) * (r + 5))], fill=BLACK, width=2)

    def luna(cx, cy, r):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=BLACK)
        d.ellipse([cx - r + r * 0.7, cy - r - r * 0.3, cx + r + r * 0.7, cy + r - r * 0.3], fill=WHITE)

    def nube(cx, cy, s, col=DARK):
        partes = [(cx - s * 0.55, cy - s * 0.05, s * 0.38), (cx - s * 0.1, cy - s * 0.3, s * 0.5),
                  (cx + s * 0.45, cy - s * 0.05, s * 0.38)]
        caja = [cx - s * 0.95, cy - s * 0.1, cx + s * 0.85, cy + s * 0.35]
        for (px, py, r) in partes:
            d.ellipse([px - r - 2, py - r - 2, px + r + 2, py + r + 2], fill=BLACK)
        d.rounded_rectangle([caja[0] - 2, caja[1] - 2, caja[2] + 2, caja[3] + 2], radius=int(s * 0.2), fill=BLACK)
        for (px, py, r) in partes:
            d.ellipse([px - r, py - r, px + r, py + r], fill=col)
        d.rounded_rectangle(caja, radius=int(s * 0.2), fill=col)

    def icono(tipo, cx, cy, k=1.0):
        if tipo == "sol":
            sol(cx, cy, 9 * k)
        elif tipo == "luna":
            luna(cx, cy, 8 * k)
        elif tipo == "luna_nubes":
            luna(cx - 5 * k, cy - 5 * k, 7 * k); nube(cx + 5 * k, cy + 5 * k, 12 * k, col=WHITE)
        elif tipo == "poco_nuboso":
            sol(cx - 5 * k, cy - 6 * k, 8 * k); nube(cx + 6 * k, cy + 6 * k, 13 * k, col=WHITE)
        elif tipo == "nubes":
            nube(cx, cy, 17 * k, col=LIGHT)
        else:  # lluvia
            nube(cx, cy - 5 * k, 16 * k, col=DARK)
            for o in (-8, 0, 8):
                d.line([(cx + o * k, cy + 9 * k), (cx + o * k - 4 * k, cy + 17 * k)], fill=BLACK, width=2)

    def gota(x, yy, col=DARK):
        d.polygon([(x + 4, yy), (x, yy + 7), (x + 8, yy + 7)], fill=col)
        d.ellipse([x, yy + 4, x + 8, yy + 12], fill=col)
    return icono, gota


def dibujar(datos):
    modo = datos["modo"]
    hoy = modo == "hoy"
    HORA = datos["hora"]
    P = datos["precios"]
    TEMP, LLUVIA, ICONOS = datos["temp"], datos["lluvia"], datos["iconos"]

    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)

    media = sum(P) / len(P)
    desde = min(HORA, 21) if hoy else 0
    mejor_v, mejor_i = ventana(P, desde)
    peor_v, peor_i = ventana(P, desde, peor=True)

    # ---------- Cabecera ----------
    d.text((24, 10), "LUZ HOY" if hoy else "LUZ MAÑANA", font=font("SemiBold", 13), fill=DARK)
    d.text((24, 26), datos["titulo_dia"], font=font("Bold", 26), fill=BLACK)
    # (El precio de la hora actual ya no va arriba: se ve en la gráfica, marcado con "ahora")
    # A la derecha de la cabecera, dos grupos separados por una línea:
    # temperatura (▲ máxima, ▼ mínima) | amanecer y atardecer (cada hora centrada bajo su etiqueta)
    tmx, tmn = datos.get("max_min") or (round(max(datos["temp"])), round(min(datos["temp"])))
    f_cl = font("SemiBold", 12)                       # etiquetas
    f_tb, f_tn = font("Bold", 20), font("SemiBold", 20)  # máxima y mínima
    f_sh = font("SemiBold", 19)                       # horas del sol
    temps = [(True, f"{tmx}°", f_tb), (False, f"{tmn}°", f_tn)]
    ancho_t = max(d.textlength("TEMPERATURA", font=f_cl),
                  sum(11 + d.textlength(v, font=f) for _, v, f in temps) + 10)
    sol_horas = datos.get("sol")  # ("8:08", "17:47")
    soles = [("AMANECE", sol_horas[0]), ("ATARDECE", sol_horas[1])] if sol_horas else []
    anchos_s = [max(d.textlength(e, font=f_cl), d.textlength(h, font=f_sh)) for e, h in soles]
    ancho_s = sum(anchos_s) + 14 * (len(soles) - 1) if soles else 0
    SEP = 26  # espacio para la línea separadora
    total = ancho_t + (SEP + ancho_s if soles else 0)
    izq = 24 + d.textlength(datos["titulo_dia"], font=font("Bold", 26)) + 18
    x0 = max(W - 24 - total, izq)  # pegado a la derecha

    d.text((x0, 12), "TEMPERATURA", font=f_cl, fill=DARK)
    x = x0
    for arriba, valor, f_v in temps:
        ty = 39
        if arriba:
            d.polygon([(x, ty + 5), (x + 8, ty + 5), (x + 4, ty - 3)], fill=BLACK)
        else:
            d.polygon([(x, ty - 3), (x + 8, ty - 3), (x + 4, ty + 5)], fill=BLACK)
        d.text((x + 11, 29), valor, font=f_v, fill=BLACK)
        x += 11 + d.textlength(valor, font=f_v) + 10
    if soles:
        xl = x0 + ancho_t + SEP / 2
        d.line([(xl, 14), (xl, 52)], fill=LIGHT, width=2)
        x = x0 + ancho_t + SEP
        for (etiqueta, hhmm), a in zip(soles, anchos_s):
            d.text((x + (a - d.textlength(etiqueta, font=f_cl)) / 2, 12), etiqueta, font=f_cl, fill=DARK)
            d.text((x + (a - d.textlength(hhmm, font=f_sh)) / 2, 30), hhmm, font=f_sh, fill=BLACK)
            x += a + 14

    # En el centro, entre la fecha y el bloque de la derecha: con la luz de mañana, el tramo y el
    # precio de la hora actual (que no está en la gráfica); si no, la localidad con su limón
    luz = datos.get("luz_ahora")
    lugar = datos.get("lugar")
    if luz:
        f_et, f_tr, f_pr, f_un = font("SemiBold", 12), font("Bold", 13), font("Bold", 20), font("SemiBold", 13)
        etiqueta = f"AHORA · {luz['hora']}-{luz['hora'] + 1} h"
        tramo, precio = luz["tramo"].upper(), eur(luz["precio"])
        an_tr = d.textlength(tramo, font=f_tr) + 14
        ancho_pr = d.textlength(precio, font=f_pr) + d.textlength(" €/kWh", font=f_un)
        wl = max(d.textlength(etiqueta, font=f_et), an_tr + 8 + ancho_pr)
        izq = 24 + d.textlength(datos["titulo_dia"], font=font("Bold", 26)) + 16
        xl = min(max(W / 2 - wl / 2, izq), x0 - 16 - wl)
        d.text((xl, 12), etiqueta, font=f_et, fill=DARK)
        fondo, letra = {"punta": (BLACK, WHITE), "llano": (DARK, WHITE)}.get(luz["tramo"], (LIGHT, BLACK))
        d.rounded_rectangle([xl, 31, xl + an_tr, 50], radius=5, fill=fondo, outline=BLACK, width=1)
        d.text((xl + 7, 32), tramo, font=f_tr, fill=letra)
        xp = xl + an_tr + 8
        d.text((xp, 27), precio, font=f_pr, fill=BLACK)
        d.text((xp + d.textlength(precio, font=f_pr), 34), " €/kWh", font=f_un, fill=BLACK)
    elif lugar:
        f_lu = font("SemiBold", 18)
        wl = 40 + d.textlength(lugar, font=f_lu)
        izq = 24 + d.textlength(datos["titulo_dia"], font=font("Bold", 26)) + 16
        der = x0 - 16
        xl = min(max(W / 2 - wl / 2, izq), der - wl)
        limon(d, xl + 12, 39, k=1.15)
        d.text((xl + 40, 27), lugar, font=f_lu, fill=BLACK)

    # ---------- Eje horario común ----------
    X0, X1 = 58, 776
    SLOT = (X1 - X0) / 24

    def xc(h):
        return X0 + h * SLOT + SLOT / 2

    # ---------- Gráfica de precios ----------
    y0, y1 = 88, 232  # deja sitio encima de las barras para el precio y la marca de "ahora"
    # Escala con margen: la barra más alta llega como mucho al 87 % de la altura, para que su precio
    # y la marca de "ahora" no choquen con la cabecera
    vmax = max(0.45, math.ceil(max(P) * 1.15 * 20) / 20)

    def yp(v):
        return y1 - max(v, 0) / vmax * (y1 - y0)

    f_ax = font("Medium", 11)
    d.text((24, y0 - 9), "€/kWh", font=f_ax, fill=BLACK)  # junto al eje, para no chocar con "ahora" a las 0 h
    g = 0.1
    while g < vmax:
        yy = round(yp(g))
        for xx in range(X0, X1, 6):
            d.line([(xx, yy), (xx + 2, yy)], fill=LIGHT)
        lab = eur(g, 1)
        d.text((X0 - 8 - d.textlength(lab, font=f_ax), yy - 7), lab, font=f_ax, fill=BLACK)
        g = round(g + 0.1, 2)

    bw = SLOT * 0.68
    i_min = min(range(desde, 24), key=lambda i: P[i])
    i_max = max(range(desde, 24), key=lambda i: P[i])
    f_val = font("Bold", 12)
    f_pre = font("SemiBold", 11)   # precio encima de cada barra
    f_pre_b = font("Bold", 11)     # el de la hora actual, la más barata y la más cara
    for i, p in enumerate(P):
        bx = xc(i) - bw / 2
        pasada = hoy and i < HORA
        if pasada:  # horas ya pasadas: solo contorno
            d.rectangle([bx, yp(p), bx + bw, y1], outline=LIGHT, width=2)
        else:
            col = BLACK if mejor_i <= i < mejor_i + 3 else DARK if peor_i <= i < peor_i + 3 else LIGHT
            d.rectangle([bx, yp(p), bx + bw, y1], fill=col)
        actual = hoy and i == HORA
        if actual:
            d.rectangle([bx - 3, yp(p) - 3, bx + bw + 3, y1], outline=BLACK, width=2)
        # Precio con 2 decimales, centrado sobre la barra
        lab = eur(p, 2)
        fl = f_pre_b if (actual or i in (i_min, i_max)) else f_pre
        ly = yp(p) - (18 if actual else 15)
        d.text((xc(i) - d.textlength(lab, font=fl) / 2, ly), lab, font=fl, fill=LIGHT if pasada else BLACK)
        if actual:
            ty = ly - 10
            d.polygon([(xc(i) - 5, ty), (xc(i) + 5, ty), (xc(i), ty + 7)], fill=BLACK)
            d.text((xc(i) - d.textlength("ahora", font=f_val) / 2, ty - 15), "ahora", font=f_val, fill=BLACK)
    d.line([(X0, y1), (X1, y1)], fill=BLACK, width=2)
    for h in range(24):  # todas las horas; la actual en negrita
        f_h = font("Bold", 12) if hoy and h == HORA else font("Medium", 12)
        lab = f"{h}h"
        d.text((xc(h) - d.textlength(lab, font=f_h) / 2, y1 + 5), lab, font=f_h,
               fill=LIGHT if hoy and h < HORA else BLACK)

    icono, gota = iconos_para(d)

    # ---------- Tiempo del día mostrado, por horas ----------
    # Alineado con las barras de precio: icono, temperatura y probabilidad de lluvia de cada hora;
    # viento por tramos de 3 horas (el máximo del tramo). Lo que ya ha pasado, en gris.
    aviso = datos.get("aviso")  # {"nivel": "amarillo", "texto": "..."}; solo cuando hay aviso
    if aviso:  # filas algo más juntas para dejar sitio a la franja del aviso
        Y_ICONO, Y_TEMP, Y_LLUVIA, Y_VIENTO = 268, 285, 307, 336
    else:      # el reparto de siempre
        Y_ICONO, Y_TEMP, Y_LLUVIA, Y_VIENTO = 273, 292, 317, 354
    d.text((24, Y_ICONO - 6), "HOY" if hoy else datos["titulo_dia"][:3].upper(), font=font("SemiBold", 11), fill=BLACK)
    iconos_hora = datos.get("iconos_hora")
    if iconos_hora:
        for h, tipo in enumerate(iconos_hora):
            icono(tipo, xc(h), Y_ICONO, k=0.62)
    else:
        for h, tipo in sorted(ICONOS.items()):
            icono(tipo, xc(h), Y_ICONO, k=0.7)

    t_red = [round(t) for t in TEMP]
    for h, t in enumerate(t_red):  # la máxima y la mínima, en negrita
        pasada = hoy and h < HORA
        fl = font("Bold", 15) if t in (max(t_red), min(t_red)) else font("SemiBold", 15)
        lab = f"{t}°"
        d.text((xc(h) - d.textlength(lab, font=fl) / 2 + 2, Y_TEMP), lab, font=fl, fill=LIGHT if pasada else BLACK)

    def flecha(cx_, cy_, grados, col, t=1.0):
        flecha_viento(d, cx_, cy_, grados, col, t)

    TRAMOS = range(0, 24, 3)
    f_num, f_num_b, f_uni = font("SemiBold", 12), font("Bold", 12), font("Medium", 10)
    # separadores finos entre tramos
    for b in TRAMOS[1:]:
        xs = X0 + b * SLOT
        for yy in range(Y_VIENTO - 2, Y_VIENTO + 14, 4):
            d.point((xs, yy), fill=LIGHT)

    VIENTO = datos.get("viento")  # km/h de cada hora
    if VIENTO:
        DIR = datos.get("viento_dir") or [None] * 24  # de dónde viene, en grados
        maximos = [round(max(VIENTO[b:b + 3])) for b in TRAMOS]
        futuros = [m for b, m in zip(TRAMOS, maximos) if not (hoy and b + 3 <= HORA)]
        v_top = max(futuros or maximos)
        for b, v in zip(TRAMOS, maximos):
            pasada = hoy and b + 3 <= HORA
            col = LIGHT if pasada else BLACK
            fv = f_num_b if (not pasada and v == v_top) else f_num
            ancho = 13 + d.textlength(f"{v}", font=fv) + d.textlength(" km/h", font=f_uni)
            x = xc(b + 1) - ancho / 2
            if DIR[b + 1] is not None:
                flecha(x + 4, Y_VIENTO + 7, DIR[b + 1], col, t=0.72)
            d.text((x + 13, Y_VIENTO), f"{v}", font=fv, fill=col)
            d.text((x + 13 + d.textlength(f"{v}", font=fv), Y_VIENTO + 2), " km/h", font=f_uni, fill=col)
        d.text((24, Y_VIENTO + 1), "viento", font=f_ax, fill=BLACK)

    # Probabilidad de lluvia de cada hora (%): nada si es 0; 50 % o más en negrita
    for h, ll in enumerate(LLUVIA):
        ll = round(ll)
        pasada = hoy and h < HORA
        if ll == 0:  # sin probabilidad de lluvia no se pone nada
            continue
        col = LIGHT if pasada else BLACK
        fl = font("Bold", 15) if (ll >= 50 and not pasada) else font("SemiBold", 15)
        d.text((xc(h) - d.textlength(f"{ll}", font=fl) / 2, Y_LLUVIA), f"{ll}", font=fl, fill=col)
    gota(24, Y_LLUVIA + 2, col=DARK)
    d.text((36, Y_LLUVIA + 3), "%", font=f_ax, fill=BLACK)

    # ---------- Aviso meteorológico (solo si hay) ----------
    if aviso:
        ya = 361
        d.rounded_rectangle([24, ya, X1, ya + 20], radius=6, fill=BLACK)
        # triángulo de aviso
        d.polygon([(34, ya + 16), (44, ya + 16), (39, ya + 4)], fill=WHITE)
        d.line([(39, ya + 8), (39, ya + 12)], fill=BLACK, width=2)
        t1 = f"AVISO {aviso['nivel'].upper()}"
        f1, f2 = font("Bold", 13), font("SemiBold", 13)
        d.text((52, ya + 3), t1, font=f1, fill=WHITE)
        d.text((52 + d.textlength(t1, font=f1), ya + 3), f" · {aviso['texto']}", font=f2, fill=WHITE)

    # ---------- Próximos días ----------
    d.line([(24, 392), (776, 392)], fill=LIGHT, width=1)
    for k, (dia, tipo, tmx, tmn, ll) in enumerate(datos["semana"][:5]):
        cx = 24 + k * 108
        d.text((cx, 400), dia, font=font("SemiBold", 15), fill=BLACK)
        icono(tipo, cx + 20, 440)
        d.text((cx + 46, 418), f"{tmx}°", font=font("Bold", 21), fill=BLACK)
        d.text((cx + 48, 444), f"{tmn}°", font=font("Medium", 15), fill=BLACK)
        gota(cx + 46, 404)
        d.text((cx + 58, 401), f"{round(ll)} %", font=font("Medium", 12), fill=BLACK)

    # ---------- Panel local (lo dibuja la pantalla; aquí solo en las vistas previas) ----------
    xr = PANEL_LOCAL[0] + 12
    d.line([(xr - 12, 400), (xr - 12, 468)], fill=LIGHT, width=1)
    pl = datos.get("panel_local")
    if pl:
        d.text((xr, 400), pl.get("nombre", "PASILLO"), font=font("SemiBold", 13), fill=BLACK)
        d.text((xr, 416), f"{eur(pl['temp'], 1)}°", font=font("Bold", 30), fill=BLACK)
        d.text((xr + 92, 426), f"{pl['hum']} %", font=font("Medium", 15), fill=BLACK)
        d.text((xr + 92, 444), "humedad", font=font("Medium", 11), fill=BLACK)
        bx, by = 690, 403
        d.rectangle([bx, by, bx + 26, by + 12], outline=DARK, width=2)
        d.rectangle([bx + 26, by + 4, bx + 29, by + 8], fill=DARK)
        d.rectangle([bx + 3, by + 3, bx + 3 + int(20 * pl["bat"] / 100), by + 9], fill=DARK)
        d.text((bx + 34, by - 2), f"{pl['bat']} %", font=font("Medium", 12), fill=BLACK)
        if pl["bat"] <= 15:  # batería baja: aviso bien visible en lugar de la hora
            d.rounded_rectangle([xr, 459, X1, 476], radius=5, fill=BLACK)
            t = "CARGAR LA BATERÍA"
            d.text((xr + (X1 - xr - d.textlength(t, font=font("Bold", 12))) / 2, 461), t, font=font("Bold", 12), fill=WHITE)
        else:
            d.text((xr, 458), f"Actualizado {pl['hora']}", font=font("Medium", 11), fill=BLACK)
    elif datos.get("generado"):
        # Sin firmware propio (p. ej. SenseCraft): se muestra cuándo se generó la imagen,
        # para ver de un vistazo si está al día.
        d.text((xr, 404), "ACTUALIZADO", font=font("SemiBold", 12), fill=BLACK)
        d.text((xr, 420), datos["generado"], font=font("Bold", 30), fill=BLACK)

    return img.point(lambda v: min(GRISES, key=lambda c: abs(c - v)))


def a_bin(img):
    """Empaqueta la imagen en 2 bits por píxel (4 píxeles por byte, el primero en los bits altos).

    Valores: 0 = negro, 1 = gris oscuro, 2 = gris claro, 3 = blanco. Filas de 800 píxeles = 200 bytes.
    """
    nivel = {BLACK: 0, DARK: 1, LIGHT: 2, WHITE: 3}
    px = img.load()
    out = bytearray()
    for y in range(H):
        for x in range(0, W, 4):
            b = 0
            for k in range(4):
                b = (b << 2) | nivel[px[x + k, y]]
            out.append(b)
    return bytes(out)


# ---------------------------------------------------------------------------
# Datos de ejemplo para vistas previas sin conexión
# ---------------------------------------------------------------------------
def ejemplo(modo="hoy", hora=9):
    hoy_p = [0.2126, 0.2130, 0.2130, 0.2130, 0.2138, 0.2203, 0.2410, 0.3002, 0.2667, 0.1711, 0.1612, 0.1246,
             0.1216, 0.1223, 0.0496, 0.0704, 0.1606, 0.2818, 0.3876, 0.4010, 0.4055, 0.3855, 0.2678, 0.2562]
    man_p = [0.190, 0.191, 0.180, 0.174, 0.174, 0.179, 0.205, 0.272, 0.341, 0.252, 0.175, 0.089,
             0.088, 0.088, 0.018, 0.019, 0.019, 0.097, 0.320, 0.393, 0.418, 0.417, 0.323, 0.293]
    t_hoy = [16.0, 15.5, 15.0, 14.6, 14.3, 14.0, 13.9, 14.2, 15.5, 17.5, 19.5, 21.0,
             22.3, 23.2, 23.8, 24.0, 23.5, 22.3, 20.6, 19.2, 18.3, 17.6, 17.0, 16.5]
    t_man = [15.8, 15.2, 14.7, 14.3, 14.0, 13.7, 13.5, 13.8, 15.0, 16.8, 18.6, 20.0,
             21.0, 21.7, 22.0, 22.1, 21.6, 20.5, 19.0, 17.8, 17.0, 16.4, 15.9, 15.5]
    ll_hoy = [5, 5, 5, 5, 0, 0, 0, 0, 0, 5, 5, 10, 10, 15, 25, 35, 40, 30, 20, 10, 5, 5, 5, 5]
    ll_man = [10, 10, 15, 20, 25, 30, 35, 40, 45, 40, 30, 20, 15, 10, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5]
    i_hoy = {0: "luna", 3: "luna", 6: "luna_nubes", 9: "poco_nuboso", 12: "nubes", 15: "nubes", 18: "poco_nuboso", 21: "luna"}
    i_man = {0: "luna_nubes", 3: "nubes", 6: "lluvia", 9: "lluvia", 12: "nubes", 15: "poco_nuboso", 18: "poco_nuboso", 21: "luna"}
    semana = [("Mar", "lluvia", 22, 13, 45), ("Mié", "poco_nuboso", 23, 13, 10), ("Jue", "poco_nuboso", 24, 14, 5),
              ("Vie", "poco_nuboso", 26, 15, 5), ("Sáb", "lluvia", 24, 14, 80), ("Dom", "nubes", 24, 13, 35)]
    viento = [6, 5, 5, 4, 4, 5, 6, 8, 11, 14, 17, 19, 22, 24, 25, 23, 20, 16, 12, 10, 9, 8, 7, 6]
    v_dir = [300, 300, 290, 290, 280, 280, 270, 250, 200, 160, 140, 120, 110, 110, 100, 100, 110, 120, 140, 200,
             260, 280, 290, 300]
    ih_hoy = (["luna"] * 6 + ["luna_nubes"] * 2 + ["poco_nuboso"] * 2 + ["nubes"] * 3 + ["lluvia"] * 3
              + ["nubes"] * 2 + ["poco_nuboso"] + ["luna_nubes"] * 2 + ["luna"] * 3)
    ih_man = (["luna_nubes"] * 3 + ["nubes"] * 3 + ["lluvia"] * 4 + ["nubes"] * 3 + ["poco_nuboso"] * 2
              + ["sol"] * 3 + ["luna"] * 6)
    base = {"modo": modo, "hora": hora, "ahora_precio": hoy_p[hora], "viento": viento, "viento_dir": v_dir,
            "sol": ("8:08", "17:47"),
            "panel_local": {"temp": 21.4, "hum": 58, "bat": 87, "hora": f"{hora:02d}:02"}}
    if modo == "hoy":
        return {**base, "titulo_dia": "Lunes 26 oct", "precios": hoy_p, "temp": t_hoy, "lluvia": ll_hoy,
                "iconos": i_hoy, "iconos_hora": ih_hoy, "semana": semana[:5]}
    return {**base, "titulo_dia": "Martes 27 oct", "precios": man_p, "temp": t_man, "lluvia": ll_man,
            "iconos": i_man, "iconos_hora": ih_man, "semana": semana[1:6]}


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--ejemplo":
        modo = sys.argv[3] if len(sys.argv) > 3 else "hoy"
        hora = int(sys.argv[4]) if len(sys.argv) > 4 else (9 if modo == "hoy" else 21)
        dibujar(ejemplo(modo, hora)).save(sys.argv[2])
        print("ok", sys.argv[2])
    else:
        print(__doc__)
