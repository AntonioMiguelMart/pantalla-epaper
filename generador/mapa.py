"""Segunda vista de la pantalla: mapa del tiempo del sureste (Murcia, Almería, Alicante y Albacete).

Se ve al pulsar uno de los botones de la izquierda; al volver a pulsarlo, la pantalla vuelve a la
vista normal. Bordes de provincias: Instituto Geográfico Nacional (CC BY 4.0), vía es-atlas.
"""
import json
import math
import os
import sys

from PIL import Image, ImageDraw

from render import BLACK, DARK, GRISES, LIGHT, WHITE, H, W, flecha_viento, font, iconos_para, limon

AQUI = os.path.dirname(os.path.abspath(__file__))

# Localidades del mapa: (nombre, latitud, longitud, lado preferido de la etiqueta).
# Lados: d derecha, i izquierda, a encima, b debajo. Si no cabe, se prueba en los demás.
LUGARES = [
    ("Murcia", 37.992, -1.130, "i"), ("Cartagena", 37.605, -0.986, "d"), ("Lorca", 37.677, -1.701, "i"),
    ("Caravaca", 38.106, -1.861, "i"), ("Yecla", 38.614, -1.116, "i"), ("Águilas", 37.406, -1.583, "i"),
    ("Torrevieja", 37.978, -0.683, "d"), ("Almería", 36.834, -2.463, "d"), ("El Ejido", 36.776, -2.815, "a"),
    ("Vera", 37.243, -1.859, "i"), ("Mazarrón", 37.598, -1.315, "a"), ("Alicante", 38.345, -0.481, "d"),
    ("Benidorm", 38.541, -0.131, "a"), ("Albacete", 38.995, -1.856, "d"), ("Hellín", 38.510, -1.701, "i"),
    ("Almansa", 38.869, -1.097, "d"), ("Villarrobledo", 39.270, -2.601, "d"), ("Alcaraz", 38.667, -2.490, "i"),
]
# Código INE de cada localidad, para la previsión municipal de AEMET
MUNICIPIOS = {
    "Murcia": "30030", "Cartagena": "30016", "Lorca": "30024", "Caravaca": "30015", "Yecla": "30043",
    "Águilas": "30003", "Torrevieja": "03133", "Almería": "04013", "El Ejido": "04902", "Vera": "04100",
    "Mazarrón": "30026", "Alicante": "03014", "Benidorm": "03031", "Albacete": "02003", "Hellín": "02037",
    "Almansa": "02009", "Villarrobledo": "02081", "Alcaraz": "02008",
}
PROVINCIAS = ("Murcia", "Almería", "Alicante", "Albacete")
# Si un día no caben todas (textos muy anchos), se quitan empezando por el final de esta lista
IMPORTANCIA = ("Murcia", "Alicante", "Almería", "Albacete", "Cartagena", "Mazarrón", "Lorca", "Hellín",
               "Torrevieja", "Benidorm", "Yecla", "Caravaca", "Almansa", "Villarrobledo", "Águilas", "Vera",
               "Alcaraz", "El Ejido")
NOMBRES_PROVINCIA = (  # sitios donde puede ir cada nombre, por orden de preferencia
    ("ALBACETE", ((38.80, -2.05), (39.15, -1.60), (38.55, -2.20), (39.05, -2.20))),
    ("MURCIA", ((38.45, -1.55), (38.25, -1.45), (37.85, -1.45), (38.55, -1.35), (37.80, -1.85))),
    ("ALICANTE", ((38.72, -0.72), (38.60, -0.80), (38.45, -0.85), (38.25, -0.85), (38.80, -0.30), (38.15, -0.95))),
    ("ALMERÍA", ((37.50, -2.45), (37.55, -2.70), (37.05, -2.72), (37.30, -2.30), (37.70, -2.15))),
)

# Zona del mapa: ocupa toda la pantalla; el alto manda y el ancho sale de la proporción.
# El título va en el mar, abajo a la derecha (CAJA_TITULO), y ninguna etiqueta lo pisa.
LON0, LAT0, LAT1 = -3.70, 36.62, 39.50
MX0, MX1, MY0, MY1 = 0, W, 0, H
ESCALA = (MY1 - MY0) / (LAT1 - LAT0)
COSL = math.cos(math.radians((LAT0 + LAT1) / 2))
CAJA_TITULO = (536, 330, W - 12, H - 12)
X_AVISOS = (506, W - 12)  # recuadro de avisos, arriba a la derecha; el alto depende de cuántos haya
CASA = (37.99, -1.03)     # Alquerías: se marca con el limón


def xy(lat, lon):
    return MX0 + (lon - LON0) * COSL * ESCALA, MY0 + (LAT1 - lat) * ESCALA


def _cruza(a, b, margen=2):
    return not (a[2] + margen <= b[0] or b[2] + margen <= a[0] or a[3] + margen <= b[1] or b[3] + margen <= a[1])


def _candidatas(medidas, i, ocupado, puntos):
    """Posiciones posibles de la etiqueta i, de la preferida a la menos, que no se salen del mapa ni
    pisan lo fijo (título, avisos, limón) ni el punto de otra localidad."""
    nombre, x, y, an, al, lado = medidas[i]
    cand = {
        "d": (x + 7, y - al / 2), "i": (x - 7 - an, y - al / 2),
        "a": (x - an / 2, y - 6 - al), "b": (x - an / 2, y + 6),
        "ad": (x + 3, y - 4 - al), "ai": (x - 3 - an, y - 4 - al),
        "bd": (x + 3, y + 4), "bi": (x - 3 - an, y + 4),
        "a<": (x - an + 14, y - 6 - al), "a>": (x - 14, y - 6 - al),
        "b<": (x - an + 14, y + 6), "b>": (x - 14, y + 6),
        "d^": (x + 7, y - al / 2 - 14), "dv": (x + 7, y - al / 2 + 14),
        "i^": (x - 7 - an, y - al / 2 - 14), "iv": (x - 7 - an, y - al / 2 + 14),
    }
    salida = []
    for k in [lado] + [k for k in cand if k != lado]:
        bx, by = cand[k]
        caja = (bx, by, bx + an, by + al)
        if caja[0] < MX0 + 2 or caja[2] > MX1 - 3 or caja[1] < MY0 + 2 or caja[3] > MY1 - 2:
            continue
        if any(_cruza(caja, c) for c in ocupado):
            continue
        if any(_cruza(caja, p, 0) for j, p in enumerate(puntos) if j != i):
            continue
        salida.append(caja)
    return salida


def _buscar(medidas, ocupado, limite):
    """Búsqueda con vuelta atrás y comprobación hacia delante: coloca las etiquetas por orden, cada
    una de su lado preferido al menos preferido y, al ponerla, quita
    a las demás los sitios que pisa; si alguna se queda sin ninguno, ese camino se descarta ya.
    Devuelve {nombre: caja} con todas colocadas, o None si no es posible (o se pasa del límite)."""
    puntos = [(x - 4, y - 4, x + 4, y + 4) for _, x, y, *_ in medidas]
    dominios = {i: _candidatas(medidas, i, ocupado, puntos) for i in range(len(medidas))}
    if any(not v for v in dominios.values()):
        return None
    elegidas, pasos = {}, [0]

    def buscar(dom):
        if not dom:
            return True
        pasos[0] += 1
        if pasos[0] > limite:
            return False
        # Las que ya solo tienen un sitio van primero; si no, por orden de la lista (las principales
        # eligen antes y se quedan en su lado preferido)
        i = min(dom, key=lambda j: (len(dom[j]) > 1, j))
        for caja in dom[i]:
            resto = {}
            for j, cajas in dom.items():
                if j == i:
                    continue
                libres = [c for c in cajas if not _cruza(c, caja)]
                if not libres:
                    break
                resto[j] = libres
            else:
                elegidas[i] = caja
                if buscar(resto):
                    return True
                del elegidas[i]
        return False

    if buscar(dominios):
        return {medidas[i][0]: c for i, c in elegidas.items()}
    return None


def colocar_etiquetas(medidas, ocupado=(), limite=60000):
    """medidas: [(nombre, x, y, ancho, alto, lado)] → {nombre: (x0, y0, x1, y1)} sin solapes.

    Busca una colocación de todas; si no existe, quita la localidad menos importante (con su punto)
    y vuelve a probar. Las que se quitan no se dibujan. Mismo resultado con los mismos datos."""
    quedan = list(medidas)
    while quedan:
        r = _buscar(quedan, ocupado, limite)
        if r is not None:
            return r
        fuera = max(quedan, key=lambda m: IMPORTANCIA.index(m[0]) if m[0] in IMPORTANCIA else -1)
        print(f"Mapa: no cabe la etiqueta de {fuera[0]}", file=sys.stderr)
        quedan.remove(fuera)
    return {}


NIVEL_ESTILO = {"amarillo": (LIGHT, BLACK), "naranja": (DARK, WHITE), "rojo": (BLACK, WHITE)}


def _recortar(d, texto, fuente, ancho):
    if d.textlength(texto, font=fuente) <= ancho:
        return texto
    while texto and d.textlength(texto + "…", font=fuente) > ancho:
        texto = texto[:-1]
    return texto.rstrip(" ,·") + "…"


def dibujar_avisos(d, avisos, solo_medir=False, maximo=3):
    """Recuadro de avisos de AEMET arriba a la derecha. Devuelve su caja (o None si no hay nada).

    avisos: lista de avisos_del_dia(); [] = «Sin avisos»; None = no se pudieron leer (no se pone nada)."""
    if avisos is None:
        return None
    x0, x1 = X_AVISOS
    if not avisos:
        t = "Sin avisos de AEMET"
        f = font("SemiBold", 11)
        caja = (x1 - d.textlength(t, font=f) - 20, 10, x1, 32)
        if not solo_medir:
            d.rounded_rectangle(caja, radius=11, fill=WHITE, outline=DARK, width=1)
            d.text((caja[0] + 10, 14), t, font=f, fill=DARK)
        return caja
    mostrados = avisos[:maximo]
    resto = len(avisos) - len(mostrados)
    alto = 30 + 34 * len(mostrados) + (16 if resto else 0)
    caja = (x0, 10, x1, 10 + alto)
    if solo_medir:
        return caja
    d.rounded_rectangle(caja, radius=8, fill=WHITE, outline=BLACK, width=2)
    tx, y = x0 + 12, 18
    d.text((tx, y), "AVISOS DE AEMET", font=font("SemiBold", 12), fill=DARK)
    y += 20
    f_niv, f_fen, f_zon = font("Bold", 11), font("SemiBold", 12), font("Medium", 11)
    for a in mostrados:
        fondo, letra = NIVEL_ESTILO[a["nivel"]]
        etiqueta = a["nivel"].upper()
        an = d.textlength(etiqueta, font=f_niv) + 12
        d.rounded_rectangle([tx, y, tx + an, y + 16], radius=4, fill=fondo, outline=BLACK, width=1)
        d.text((tx + 6, y + 1), etiqueta, font=f_niv, fill=letra)
        linea = _recortar(d, f"{a['fenomeno']} · {a['horario']}", f_fen, x1 - 12 - (tx + an + 8))
        d.text((tx + an + 8, y), linea, font=f_fen, fill=BLACK)
        zonas = _recortar(d, ", ".join(a["zonas"]) or "—", f_zon, x1 - 12 - tx)
        d.text((tx, y + 18), zonas, font=f_zon, fill=DARK)
        y += 34
    if resto:
        d.text((tx, y - 2), f"y {resto} aviso{'s' if resto > 1 else ''} más", font=f_zon, fill=DARK)
    return caja


def dibujar_mapa(datos):
    """datos: {"titulo_dia", "generado": "20:40", "modo": "hoy"|"manana",
               "lugares": {nombre: {"icono", "max", "min", "lluvia", "viento", "viento_dir"}}}"""
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    icono, gota = iconos_para(d)
    geo = json.load(open(os.path.join(AQUI, "sureste.json"), encoding="utf-8"))["provincias"]

    # Mar en gris claro; tierra en blanco; bordes de las cuatro provincias en negro
    d.rectangle([MX0, MY0, MX1, MY1], fill=LIGHT)
    for nombre, anillos in geo.items():
        for anillo in anillos:
            d.polygon([xy(lat, lon) for lon, lat in anillo], fill=WHITE)
    for nombre, anillos in geo.items():
        if nombre not in PROVINCIAS:
            for anillo in anillos:
                d.line([xy(lat, lon) for lon, lat in anillo] + [xy(anillo[0][1], anillo[0][0])], fill=LIGHT, width=1)
    for nombre in PROVINCIAS:
        for anillo in geo[nombre]:
            d.line([xy(lat, lon) for lon, lat in anillo] + [xy(anillo[0][1], anillo[0][0])], fill=DARK, width=2)

    # Localidades: icono, nombre, máxima/mínima y viento
    f_n, f_t, f_tn = font("SemiBold", 12), font("Bold", 15), font("SemiBold", 12)
    f_v, f_vu = font("SemiBold", 11), font("Medium", 10)
    medidas, info_de = [], {}
    for nombre, lat, lon, lado in LUGARES:
        info = datos["lugares"].get(nombre)
        if not info:
            continue
        x, y = xy(lat, lon)
        tmax, tmin = f"{info['max']}°", f"{info['min']}°"
        ancho_v = 12 + d.textlength(str(info["viento"]), font=f_v) + d.textlength(" km/h", font=f_vu)
        ancho = 28 + max(d.textlength(nombre, font=f_n),
                         d.textlength(tmax, font=f_t) + 4 + d.textlength(tmin, font=f_tn), ancho_v) + 4
        medidas.append((nombre, x, y, ancho, 44, lado))
        info_de[nombre] = (x, y, info, tmax, tmin)
    # Limón en Alquerías y recuadro de avisos: las etiquetas los esquivan
    lx, ly = xy(*CASA)
    lx += 7  # Murcia está a un dedo: se corre un poco para no tapar su punto
    caja_limon = (lx - 14, ly - 12, lx + 17, ly + 11)
    caja_avisos = dibujar_avisos(d, datos.get("avisos"), solo_medir=True)
    fijos = [CAJA_TITULO, caja_limon] + ([caja_avisos] if caja_avisos else [])
    cajas = colocar_etiquetas(medidas, fijos)
    puntos = [(x - 4, y - 4, x + 4, y + 4) for n, (x, y, *_r) in info_de.items() if n in cajas]

    # Nombre de las provincias, discreto, en el primer hueco que dejen las etiquetas
    f_prov = font("SemiBold", 11)
    for nombre, sitios in NOMBRES_PROVINCIA:
        an = d.textlength(nombre, font=f_prov)
        for lat, lon in sitios:
            x, y = xy(lat, lon)
            caja = (x - an / 2 - 2, y - 1, x + an / 2 + 2, y + 13)
            if not any(_cruza(caja, c) for c in list(cajas.values()) + puntos + fijos):
                d.text((x - an / 2, y), nombre, font=f_prov, fill=DARK)
                break
    for nombre, (x, y, *_r) in info_de.items():
        if nombre in cajas:  # una localidad que no cabe no lleva ni punto
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=BLACK)
    for nombre, (bx0, by0, bx1, by1) in cajas.items():
        x, y, info, tmax, tmin = info_de[nombre]
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=4, fill=WHITE)
        icono(info["icono"], bx0 + 14, by0 + 16, k=0.62)
        tx = bx0 + 28
        d.text((tx, by0 + 1), nombre, font=f_n, fill=BLACK)
        d.text((tx, by0 + 14), tmax, font=f_t, fill=BLACK)
        d.text((tx + 4 + d.textlength(tmax, font=f_t), by0 + 17), tmin, font=f_tn, fill=DARK)
        vy = by0 + 36
        if info.get("viento_dir") is not None:
            flecha_viento(d, tx + 4, vy, info["viento_dir"], BLACK, t=0.7)
        vx = tx + 12
        d.text((vx, vy - 7), str(info["viento"]), font=f_v, fill=BLACK)
        d.text((vx + d.textlength(str(info["viento"]), font=f_v), vy - 5), " km/h", font=f_vu, fill=BLACK)

    d.rounded_rectangle(caja_limon, radius=6, fill=WHITE)
    limon(d, lx - 1, ly + 1, k=0.8)
    dibujar_avisos(d, datos.get("avisos"))

    # Título en el mar, abajo a la derecha
    x0, y0, x1, y1 = CAJA_TITULO
    d.rounded_rectangle([x0, y0, x1, y1], radius=8, fill=WHITE, outline=BLACK, width=2)
    tx = x0 + 14
    d.text((tx, y0 + 10), "EL TIEMPO HOY" if datos.get("modo", "hoy") == "hoy" else "EL TIEMPO MAÑANA",
           font=font("SemiBold", 13), fill=DARK)
    d.text((tx, y0 + 26), datos["titulo_dia"], font=font("Bold", 24), fill=BLACK)
    d.text((tx, y0 + 58), "Temperatura máxima y mínima", font=font("Medium", 11), fill=DARK)
    d.text((tx, y0 + 72), "y viento máximo del día", font=font("Medium", 11), fill=DARK)
    d.line([(tx, y0 + 94), (x1 - 14, y0 + 94)], fill=LIGHT, width=1)
    otro = "mañana" if datos.get("modo", "hoy") == "hoy" else "hoy"
    d.text((tx, y0 + 101), f"Mismo botón: volver · el otro: {otro}", font=font("SemiBold", 12), fill=BLACK)
    d.text((tx, y0 + 119), f"Actualizado {datos.get('generado', '')} · Mapa: IGN", font=font("Medium", 10), fill=DARK)
    return img.point(lambda v: min(GRISES, key=lambda c: abs(c - v)))


def _open_meteo_mapa(dias):
    """{(nombre, fecha): datos} de Open-Meteo (respaldo de AEMET), con una sola petición."""
    from datos import _get_json, icono_wmo
    import urllib.parse
    q = urllib.parse.urlencode({
        "latitude": ",".join(str(l[1]) for l in LUGARES), "longitude": ",".join(str(l[2]) for l in LUGARES),
        "timezone": "Europe/Madrid", "forecast_days": 3,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "wind_speed_10m_max,wind_direction_10m_dominant",
    })
    respuesta = _get_json(f"https://api.open-meteo.com/v1/forecast?{q}")
    if isinstance(respuesta, dict):
        respuesta = [respuesta]
    salida = {}
    for (nombre, *_), r in zip(LUGARES, respuesta):
        dd = r["daily"]
        for dia in dias:
            if dia.isoformat() not in dd["time"]:
                continue
            i = dd["time"].index(dia.isoformat())
            salida[(nombre, dia)] = {
                "icono": icono_wmo(dd["weather_code"][i]),
                "max": round(dd["temperature_2m_max"][i]), "min": round(dd["temperature_2m_min"][i]),
                "lluvia": round(dd["precipitation_probability_max"][i] or 0),
                "viento": round(dd["wind_speed_10m_max"][i] or 0),
                "viento_dir": (dd.get("wind_direction_10m_dominant") or [None] * len(dd["time"]))[i],
            }
    return salida


def datos_mapas(dias, generado):
    """Tiempo de las localidades del mapa para varios días: previsión municipal de AEMET de cada
    una y, donde falte algo, Open-Meteo.

    dias: [(fecha, titulo_dia, modo)] → [{"titulo_dia", "modo", "generado", "lugares"}] en el mismo orden."""
    import aemet
    fechas = [f for f, *_ in dias]
    try:
        base = _open_meteo_mapa(fechas)
    except Exception as e:  # noqa: BLE001 — sin Open-Meteo, solo AEMET
        print(f"Open-Meteo del mapa no disponible: {type(e).__name__}: {e}")
        base = {}
    de_aemet, fallos = 0, []
    for nombre, *_ in LUGARES:
        try:
            raiz = aemet.xml(aemet.DIARIA.format(m=MUNICIPIOS[nombre]))
            if not aemet.es_municipio(raiz, nombre, MUNICIPIOS[nombre]):
                fallos.append(f"{nombre} (el fichero es de {raiz.findtext('nombre')})")
                continue
            diaria = aemet.diaria(raiz)
        except Exception as e:  # noqa: BLE001
            fallos.append(f"{nombre} ({type(e).__name__})")
            continue
        usado = False
        for f in fechas:
            x = {k: v for k, v in diaria.get(f, {}).items() if k != "horas"}
            completo = all(k in x for k in ("icono", "max", "min", "lluvia", "viento"))
            if (nombre, f) in base:
                base[(nombre, f)].update({k: v for k, v in x.items() if v is not None})
                usado = usado or bool(x)
            elif completo:
                base[(nombre, f)] = dict(x)
                usado = True
        de_aemet += usado
    print(f"Mapa: {de_aemet}/{len(LUGARES)} localidades con AEMET"
          + (f"; sin AEMET: {', '.join(fallos)}" if fallos else ""))
    salida = []
    for fecha, titulo_dia, modo in dias:
        lugares = {n: base[(n, fecha)] for n, *_ in LUGARES if (n, fecha) in base}
        salida.append({"titulo_dia": titulo_dia, "modo": modo, "generado": generado, "lugares": lugares})
    return salida


def ejemplo_mapa():
    lugares = {
        "Murcia": ("poco_nuboso", 22, 9, 10, 12, 90), "Cartagena": ("poco_nuboso", 20, 11, 10, 18, 70),
        "Lorca": ("sol", 21, 7, 0, 10, 250), "Caravaca": ("nubes", 16, 3, 20, 14, 280),
        "Yecla": ("nubes", 15, 2, 20, 16, 300), "Águilas": ("sol", 20, 12, 0, 15, 240),
        "Torrevieja": ("poco_nuboso", 20, 11, 10, 20, 60), "Almería": ("sol", 20, 12, 0, 22, 260),
        "El Ejido": ("sol", 19, 11, 0, 20, 260), "Vera": ("sol", 20, 9, 0, 16, 230),
        "Mazarrón": ("sol", 20, 11, 0, 18, 220), "Alicante": ("lluvia", 19, 10, 60, 25, 40),
        "Benidorm": ("lluvia", 18, 10, 70, 28, 30), "Albacete": ("nubes", 13, 0, 10, 24, 290),
        "Hellín": ("poco_nuboso", 17, 4, 10, 15, 280), "Almansa": ("nubes", 13, 1, 20, 30, 310),
        "Villarrobledo": ("nubes", 12, -1, 10, 26, 270), "Alcaraz": ("poco_nuboso", 13, 1, 10, 20, 260),
    }
    return {"titulo_dia": "Lunes 14 dic", "modo": "hoy", "generado": "20:40",
            "lugares": {k: {"icono": v[0], "max": v[1], "min": v[2], "lluvia": v[3], "viento": v[4], "viento_dir": v[5]}
                        for k, v in lugares.items()}}


if __name__ == "__main__":
    salida = sys.argv[1] if len(sys.argv) > 1 else "mapa.png"
    dibujar_mapa(ejemplo_mapa()).save(salida)
