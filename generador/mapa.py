"""Segunda vista de la pantalla: mapa del tiempo del sureste (Murcia, Almería y Alicante).

Se ve al pulsar uno de los botones de la izquierda; al volver a pulsarlo, la pantalla vuelve a la
vista normal. Bordes de provincias: Instituto Geográfico Nacional (CC BY 4.0), vía es-atlas.
"""
import json
import math
import os
import sys

from PIL import Image, ImageDraw

from render import BLACK, DARK, GRISES, LIGHT, WHITE, H, W, font, iconos_para

AQUI = os.path.dirname(os.path.abspath(__file__))

# Localidades del mapa: (nombre, latitud, longitud, lado de la etiqueta)
LUGARES = [
    ("Murcia", 37.992, -1.130, "i"), ("Cartagena", 37.605, -0.986, "d"), ("Lorca", 37.677, -1.701, "i"),
    ("Caravaca", 38.106, -1.861, "i"), ("Yecla", 38.614, -1.116, "i"), ("Águilas", 37.406, -1.583, "i"),
    ("Torrevieja", 37.978, -0.683, "d"), ("Almería", 36.834, -2.463, "d"), ("El Ejido", 36.776, -2.815, "i"),
    ("Vera", 37.243, -1.859, "i"), ("Mazarrón", 37.598, -1.315, "a"), ("Alicante", 38.345, -0.481, "d"), ("Benidorm", 38.541, -0.131, "i"),
]
PROVINCIAS = ("Murcia", "Almería", "Alicante")

# Zona del mapa (grados) y hueco en pantalla
LON0, LON1, LAT0, LAT1 = -3.15, 0.35, 36.62, 38.98
MX0, MY0, MY1 = 0, 0, H
ESCALA = (MY1 - MY0) / (LAT1 - LAT0)
COSL = math.cos(math.radians((LAT0 + LAT1) / 2))
MX1 = MX0 + (LON1 - LON0) * COSL * ESCALA


def xy(lat, lon):
    return MX0 + (lon - LON0) * COSL * ESCALA, MY0 + (LAT1 - lat) * ESCALA


def dibujar_mapa(datos):
    """datos: {"titulo_dia", "lugares": {nombre: {"icono", "max", "min", "lluvia", "viento"}},
               "generado": "20:40", "modo": "hoy"|"manana"}"""
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    icono, gota = iconos_para(d)
    geo = json.load(open(os.path.join(AQUI, "sureste.json"), encoding="utf-8"))["provincias"]

    # Mar en gris claro; tierra en blanco; bordes de las tres provincias en negro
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

    # Nombre de las provincias, discreto
    f_prov = font("SemiBold", 12)
    for nombre, lat, lon in (("MURCIA", 38.32, -1.55), ("ALMERÍA", 37.25, -2.55), ("ALICANTE", 38.45, -0.85)):
        x, y = xy(lat, lon)
        d.text((x - d.textlength(nombre, font=f_prov) / 2, y), nombre, font=f_prov, fill=DARK)

    # Localidades: icono, nombre y máxima/mínima
    f_n, f_t, f_tn = font("SemiBold", 12), font("Bold", 16), font("SemiBold", 13)
    for nombre, lat, lon, lado in LUGARES:
        info = datos["lugares"].get(nombre)
        if not info:
            continue
        x, y = xy(lat, lon)
        d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=BLACK)
        tmax, tmin = f"{info['max']}°", f"{info['min']}°"
        ancho = max(d.textlength(nombre, font=f_n), d.textlength(tmax, font=f_t) + 4 + d.textlength(tmin, font=f_tn))
        # caja a la derecha (d), a la izquierda (i), encima (a) o debajo (b) del punto
        if lado == "d":
            bx, cy = x + 6, y
        elif lado == "i":
            bx, cy = x - 6 - 30 - ancho, y
        else:
            bx, cy = x - (32 + ancho) / 2, y + (22 if lado == "b" else -22)
        # fondo blanco para que se lea sobre el mar o los bordes
        d.rounded_rectangle([bx - 2, cy - 16, bx + 32 + ancho, cy + 16], radius=4, fill=WHITE)
        icono(info["icono"], bx + 14, cy, k=0.72)
        d.text((bx + 30, cy - 15), nombre, font=f_n, fill=BLACK)
        d.text((bx + 30, cy - 1), tmax, font=f_t, fill=BLACK)
        d.text((bx + 34 + d.textlength(tmax, font=f_t), cy + 2), tmin, font=f_tn, fill=DARK)

    # Panel de la derecha
    px = MX1 + 18
    d.line([(MX1, 0), (MX1, H)], fill=BLACK, width=2)
    d.text((px, 14), "EL TIEMPO HOY" if datos.get("modo", "hoy") == "hoy" else "EL TIEMPO MAÑANA",
           font=font("SemiBold", 13), fill=DARK)
    d.text((px, 30), datos["titulo_dia"], font=font("Bold", 24), fill=BLACK)
    d.text((px, 60), "Murcia · Almería · Alicante", font=font("Medium", 13), fill=BLACK)

    y = 96
    f_c, f_cb = font("SemiBold", 13), font("Bold", 20)
    for nombre in ("Murcia", "Almería", "Alicante"):
        info = datos["lugares"].get(nombre)
        if not info:
            continue
        d.line([(px, y - 8), (W - 18, y - 8)], fill=LIGHT, width=1)
        d.text((px, y), nombre.upper(), font=f_c, fill=DARK)
        icono(info["icono"], px + 20, y + 40, k=1.0)
        d.text((px + 50, y + 22), f"{info['max']}°", font=f_cb, fill=BLACK)
        d.text((px + 50 + d.textlength(f"{info['max']}°", font=f_cb) + 6, y + 27), f"{info['min']}°",
               font=font("SemiBold", 15), fill=DARK)
        gota(px + 128, y + 26)
        d.text((px + 140, y + 25), f"{info['lluvia']} %", font=font("SemiBold", 13), fill=BLACK)
        d.text((px + 128, y + 44), f"viento {info['viento']} km/h", font=font("Medium", 11), fill=BLACK)
        y += 84

    # Pie: cómo volver y hora
    d.rounded_rectangle([px, H - 64, W - 18, H - 40], radius=6, outline=BLACK, width=2)
    t = "Pulsa el botón otra vez para volver"
    f_p = font("SemiBold", 12)
    d.text((px + (W - 18 - px - d.textlength(t, font=f_p)) / 2, H - 59), t, font=f_p, fill=BLACK)
    d.text((px, H - 28), f"Actualizado {datos.get('generado', '')} · Mapa: IGN", font=font("Medium", 11), fill=DARK)
    return img.point(lambda v: min(GRISES, key=lambda c: abs(c - v)))


def datos_mapa(dia, titulo_dia, modo, generado):
    """Tiempo del día `dia` en las localidades del mapa (Open-Meteo, una sola petición)."""
    from datos import _get_json, icono_wmo
    import urllib.parse
    q = urllib.parse.urlencode({
        "latitude": ",".join(str(l[1]) for l in LUGARES), "longitude": ",".join(str(l[2]) for l in LUGARES),
        "timezone": "Europe/Madrid", "forecast_days": 3,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
    })
    respuesta = _get_json(f"https://api.open-meteo.com/v1/forecast?{q}")
    if isinstance(respuesta, dict):
        respuesta = [respuesta]
    lugares = {}
    for (nombre, *_), r in zip(LUGARES, respuesta):
        dd = r["daily"]
        if dia.isoformat() not in dd["time"]:
            continue
        i = dd["time"].index(dia.isoformat())
        lugares[nombre] = {
            "icono": icono_wmo(dd["weather_code"][i]),
            "max": round(dd["temperature_2m_max"][i]), "min": round(dd["temperature_2m_min"][i]),
            "lluvia": round(dd["precipitation_probability_max"][i] or 0),
            "viento": round(dd["wind_speed_10m_max"][i] or 0),
        }
    return {"titulo_dia": titulo_dia, "modo": modo, "generado": generado, "lugares": lugares}


def ejemplo_mapa():
    lugares = {
        "Murcia": ("poco_nuboso", 22, 9, 10, 12), "Cartagena": ("poco_nuboso", 20, 11, 10, 18),
        "Lorca": ("sol", 21, 7, 0, 10), "Caravaca": ("nubes", 16, 3, 20, 14), "Yecla": ("nubes", 15, 2, 20, 16),
        "Águilas": ("sol", 20, 12, 0, 15), "Torrevieja": ("poco_nuboso", 20, 11, 10, 20),
        "Almería": ("sol", 20, 12, 0, 22), "El Ejido": ("sol", 19, 11, 0, 20), "Vera": ("sol", 20, 9, 0, 16), "Mazarrón": ("sol", 20, 11, 0, 18),
        "Alicante": ("lluvia", 19, 10, 60, 25), "Benidorm": ("lluvia", 18, 10, 70, 28),
    }
    return {"titulo_dia": "Lunes 14 dic", "modo": "hoy", "generado": "20:40",
            "lugares": {k: {"icono": v[0], "max": v[1], "min": v[2], "lluvia": v[3], "viento": v[4]}
                        for k, v in lugares.items()}}


if __name__ == "__main__":
    salida = sys.argv[1] if len(sys.argv) > 1 else "mapa.png"
    dibujar_mapa(ejemplo_mapa()).save(salida)
