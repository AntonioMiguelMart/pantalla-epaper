"""Descarga de datos: precios PVPC (Red Eléctrica) y previsión del tiempo (Open-Meteo)."""
import json
import os
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Madrid")
LAT, LON = 37.99, -1.03  # Alquerías (Murcia)
UA = {"User-Agent": "pantalla-epaper/1.0 (+https://github.com)", "Accept": "application/json"}


def _get_json(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# Precios PVPC 2.0TD (Península), en €/kWh, 24 valores por día (hora local 0..23)
# ---------------------------------------------------------------------------
def _a_24_horas(pares):
    """pares: lista de (datetime con zona, valor €/MWh). Devuelve 24 valores €/kWh por hora local.

    Agrupa los cuartos de hora en horas y resuelve los días de cambio de hora:
    con 25 h se promedia la hora repetida; con 23 h se rellena la que falta con la anterior.
    """
    por_hora = defaultdict(list)
    for dt, v in pares:
        if v is None:
            continue
        por_hora[dt.astimezone(TZ).hour].append(float(v) / 1000.0)
    if len(por_hora) < 23:
        return None
    precios = []
    for h in range(24):
        if por_hora.get(h):
            precios.append(sum(por_hora[h]) / len(por_hora[h]))
        elif precios:
            precios.append(precios[-1])
        else:
            return None
    if not all(-0.5 < p < 3.0 for p in precios):
        return None
    return precios


def _redata(dia: date):
    """API pública REData de Red Eléctrica (sin token)."""
    q = urllib.parse.urlencode({
        "start_date": f"{dia.isoformat()}T00:00",
        "end_date": f"{dia.isoformat()}T23:59",
        "time_trunc": "hour",
        "geo_trunc": "electric_system",
        "geo_limit": "peninsular",
        "geo_ids": "8741",
    })
    j = _get_json(f"https://apidatos.ree.es/es/datos/mercados/precios-mercados-tiempo-real?{q}")
    for item in j.get("included", []):
        titulo = (item.get("attributes", {}).get("title") or item.get("type") or "").upper()
        if "PVPC" in titulo:
            vals = item["attributes"].get("values", [])
            pares = [(datetime.fromisoformat(v["datetime"]), v.get("value")) for v in vals]
            pares = [(dt, v) for dt, v in pares if dt.astimezone(TZ).date() == dia]
            return _a_24_horas(pares)
    return None


def _esios_archivo(dia: date):
    """Fichero diario público del PVPC en ESIOS (formato histórico, sin token)."""
    j = _get_json(f"https://api.esios.ree.es/archives/70/download_json?locale=es&date={dia.isoformat()}")
    filas = j.get("PVPC") or []
    pares = []
    for f in filas:
        if f.get("Dia") and f["Dia"] != dia.strftime("%d/%m/%Y"):
            continue
        h = int(f["Hora"][:2])
        v = f.get("PCB") or f.get("GEN")
        if v is None:
            continue
        v = float(str(v).replace(".", "").replace(",", "."))
        pares.append((datetime(dia.year, dia.month, dia.day, h, tzinfo=TZ), v))
    return _a_24_horas(pares)


def _esios_token(dia: date):
    """API ESIOS con token personal (solo si existe la variable ESIOS_TOKEN)."""
    token = os.environ.get("ESIOS_TOKEN")
    if not token:
        return None
    q = urllib.parse.urlencode({"start_date": f"{dia.isoformat()}T00:00", "end_date": f"{dia.isoformat()}T23:59"})
    j = _get_json(f"https://api.esios.ree.es/indicators/1001?{q}",
                  headers={"x-api-key": token, "Accept": "application/json; application/vnd.esios-api-v1+json"})
    vals = [v for v in j["indicator"]["values"] if v.get("geo_id") in (8741, None)]
    pares = [(datetime.fromisoformat(v["datetime"]), v.get("value")) for v in vals]
    pares = [(dt, v) for dt, v in pares if dt.astimezone(TZ).date() == dia]
    return _a_24_horas(pares)


# Tramos de la tarifa 2.0TD (península): sábados, domingos y festivos nacionales de fecha fija son
# valle todo el día; el resto, valle de 0 a 8, punta de 10 a 14 y de 18 a 22, y llano lo demás.
FESTIVOS_NACIONALES = {(1, 1), (1, 6), (5, 1), (8, 15), (10, 12), (11, 1), (12, 6), (12, 8), (12, 25)}


def tramo_2_0td(fecha: date, hora: int) -> str:
    if fecha.weekday() >= 5 or (fecha.month, fecha.day) in FESTIVOS_NACIONALES or hora < 8:
        return "valle"
    if 10 <= hora < 14 or 18 <= hora < 22:
        return "punta"
    return "llano"


def precios_pvpc(dia: date):
    """Devuelve (precios[24], fuente) o (None, motivo) si aún no están publicados o fallan las fuentes."""
    errores = []
    for nombre, fn in (("REData", _redata), ("ESIOS archivo", _esios_archivo), ("ESIOS token", _esios_token)):
        try:
            p = fn(dia)
            if p:
                return p, nombre
            errores.append(f"{nombre}: sin datos")
        except Exception as e:  # noqa: BLE001 — se prueba la siguiente fuente
            errores.append(f"{nombre}: {type(e).__name__}: {e}")
    return None, "; ".join(errores)


# ---------------------------------------------------------------------------
# Tiempo (Open-Meteo, gratis y sin registro)
# ---------------------------------------------------------------------------
def icono_wmo(code, es_dia=True):
    code = int(code or 0)
    if code == 0:
        return "sol" if es_dia else "luna"
    if code in (1, 2):
        return "poco_nuboso" if es_dia else "luna_nubes"
    if code in (3, 45, 48):
        return "nubes"
    return "lluvia"  # llovizna, lluvia, chubascos, nieve y tormenta


def _hora_corta(iso):
    """'2026-12-13T08:06' -> '8:06' (None si no hay dato)."""
    if not iso:
        return None
    t = datetime.fromisoformat(iso)
    return f"{t.hour}:{t.minute:02d}"


def tiempo():
    q = urllib.parse.urlencode({
        "latitude": LAT, "longitude": LON, "timezone": "Europe/Madrid", "forecast_days": 7,
        "hourly": "temperature_2m,precipitation_probability,weather_code,is_day,wind_speed_10m,wind_direction_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
    })
    j = _get_json(f"https://api.open-meteo.com/v1/forecast?{q}")
    hh = j["hourly"]
    horas = defaultdict(dict)
    for i, t in enumerate(hh["time"]):
        dt = datetime.fromisoformat(t)
        horas[dt.date()][dt.hour] = {
            "temp": hh["temperature_2m"][i],
            "lluvia": hh["precipitation_probability"][i] or 0,
            "icono": icono_wmo(hh["weather_code"][i], bool(hh["is_day"][i])),
            # km/h y grados (de dónde viene); None si Open-Meteo no los da
            "viento": (hh.get("wind_speed_10m") or [None] * len(hh["time"]))[i],
            "dir": (hh.get("wind_direction_10m") or [None] * len(hh["time"]))[i],
        }
    dd = j["daily"]
    dias = []
    for i, t in enumerate(dd["time"]):
        dias.append({
            "fecha": date.fromisoformat(t),
            "icono": icono_wmo(dd["weather_code"][i]),
            "max": round(dd["temperature_2m_max"][i]),
            "min": round(dd["temperature_2m_min"][i]),
            "lluvia": dd["precipitation_probability_max"][i] or 0,
            "amanece": _hora_corta((dd.get("sunrise") or [None] * len(dd["time"]))[i]),
            "atardece": _hora_corta((dd.get("sunset") or [None] * len(dd["time"]))[i]),
        })
    return horas, dias


# ---------------------------------------------------------------------------
# Previsión de AEMET para Alquerías (municipio de Murcia, del que es pedanía).
# Open-Meteo se quedaba corto en la Vega (14-dic-2026, 8:50: 4° en pantalla, 7° reales; AEMET 9°),
# así que el tiempo sale de AEMET donde lo haya y Open-Meteo queda de respaldo.
# ---------------------------------------------------------------------------
MUNICIPIO_AEMET = "30030"


def _memoria_a_python(memoria):
    salida = {}
    for f, hs in (memoria or {}).items():
        try:
            salida[date.fromisoformat(f)] = {int(h): dict(x) for h, x in hs.items()}
        except (ValueError, TypeError, AttributeError):
            continue
    return salida


def _interpolar(puntos, h):
    """Temperatura a la hora h entre los puntos conocidos {hora: t} (fuera de ellos, el más cercano)."""
    antes = [k for k in puntos if k <= h]
    despues = [k for k in puntos if k >= h]
    if antes and despues:
        a, b = max(antes), min(despues)
        return puntos[a] if a == b else puntos[a] + (puntos[b] - puntos[a]) * (h - a) / (b - a)
    return puntos[max(antes)] if antes else puntos[min(despues)]


def esqueleto(hoy, n_dias=7):
    """Estructura vacía de tiempo() para cuando Open-Meteo no responde: la rellena AEMET."""
    horas = {hoy + timedelta(days=k): {h: {"temp": None, "lluvia": None, "icono": None, "viento": None, "dir": None}
                                       for h in range(24)} for k in range(2)}
    dias = [{"fecha": hoy + timedelta(days=k), "icono": None, "max": None, "min": None, "lluvia": 0,
             "amanece": None, "atardece": None} for k in range(n_dias)]
    return horas, dias


def _rellenar_vecinos(horas_dia, clave):
    """Huecos (None) de una clave con el valor de la hora más cercana que lo tenga."""
    con = [h for h, x in horas_dia.items() if x.get(clave) is not None]
    if not con:
        return
    for h, x in horas_dia.items():
        if x.get(clave) is None:
            x[clave] = horas_dia[min(con, key=lambda k: abs(k - h))][clave]


def aplicar_aemet(horas, dias, municipio=MUNICIPIO_AEMET, ahora=None, memoria=None):
    """Pone en `horas` y `dias` (los de tiempo()) lo que da AEMET: por hora temperatura, icono y
    viento (hoy y mañana); por día máxima, mínima, icono y lluvia (7 días). La lluvia por horas se
    queda de Open-Meteo (AEMET solo la da por bloques de 6 horas) salvo que no la haya.

    AEMET va quitando de su previsión horaria las horas ya pasadas, así que se guarda lo que da
    en cada publicación (`memoria`, publicada en aemet_horas.json) y las horas pasadas conservan
    el último valor que dio. Si de alguna hora no hay nada, su temperatura se saca de los puntos de
    referencia de la diaria (6, 12, 18 y 24 h) y las horas vecinas; Open-Meteo solo queda para los
    días de los que AEMET no da nada. Si la horaria falla, lanza la excepción sin tocar nada.

    Devuelve (línea para el registro, memoria nueva para publicar)."""
    import aemet
    ahora = ahora or datetime.now(TZ)
    previas = {f: {h: x["temp"] for h, x in hs.items()} for f, hs in horas.items()}
    raiz = aemet.xml(aemet.HORARIA.format(m=municipio))
    nueva, sol = aemet.horaria(raiz), aemet.sol(raiz)
    memo = _memoria_a_python(memoria)
    for fecha, hs in nueva.items():
        for h, x in hs.items():
            memo.setdefault(fecha, {}).setdefault(h, {}).update(x)
    memo = {f: hs for f, hs in memo.items() if f >= ahora.date() - timedelta(days=1)}
    try:
        diaria = aemet.diaria(aemet.xml(aemet.DIARIA.format(m=municipio)))
    except Exception as e:  # noqa: BLE001 — sin la diaria, máximas y mínimas salen de la horaria
        print(f"Previsión diaria de AEMET no disponible: {type(e).__name__}: {e}")
        diaria = {}
    for fecha in horas:
        hs = memo.get(fecha, {})
        for h, x in hs.items():
            if h in horas[fecha]:
                for clave in ("temp", "icono", "viento", "dir"):
                    if clave in x:
                        horas[fecha][h][clave] = x[clave]
                # La lluvia, hora a hora, sigue de Open-Meteo: AEMET solo da bloques de 6 horas, que
                # se usan si Open-Meteo no ha respondido
                if "lluvia" in x and horas[fecha][h].get("lluvia") is None:
                    horas[fecha][h]["lluvia"] = x["lluvia"]
        puntos = {h: x["temp"] for h, x in hs.items() if "temp" in x}
        refs = diaria.get(fecha, {}).get("horas", {})
        for h, t in refs.items():
            puntos.setdefault(h, t)
        ayer = memo.get(fecha - timedelta(days=1), {})
        if 23 in ayer and "temp" in ayer[23]:
            puntos.setdefault(-1, ayer[23]["temp"])
        if puntos:
            for h, x in horas[fecha].items():
                if h not in hs or "temp" not in hs[h]:
                    x["temp"] = _interpolar(puntos, h)
        for clave in ("icono", "viento", "dir"):  # solo hay huecos sin Open-Meteo
            _rellenar_vecinos(horas[fecha], clave)
        for x in horas[fecha].values():
            if x.get("lluvia") is None:
                x["lluvia"] = 0
    for d in dias:
        x = diaria.get(d["fecha"], {})
        if "max" in x:
            d["max"], d["min"] = x["max"], x["min"]
        else:
            temps = [y["temp"] for y in memo.get(d["fecha"], {}).values() if "temp" in y]
            if len(temps) >= 20:
                d["max"], d["min"] = round(max(temps)), round(min(temps))
        for clave in ("icono", "lluvia"):
            if clave in x:
                d[clave] = x[clave]
        if not d.get("amanece") and d["fecha"] in sol:
            d["amanece"], d["atardece"] = sol[d["fecha"]]
    f, h = ahora.date(), ahora.hour
    om, ae = previas.get(f, {}).get(h), memo.get(f, {}).get(h, {}).get("temp")
    hoy = next((d for d in dias if d["fecha"] == f), None)
    guardadas = sum(1 for hh, x in memo.get(f, {}).items()
                    if "temp" in x and "temp" not in nueva.get(f, {}).get(hh, {}))
    linea = (f"Temperatura {h}:00 — AEMET {ae if ae is not None else '—'}°, Open-Meteo "
             f"{round(om, 1) if om is not None else '—'}° · hoy máx/mín {hoy['max'] if hoy else '—'}/"
             f"{hoy['min'] if hoy else '—'} · AEMET: {sum(len(v) for v in nueva.values())} horas nuevas, "
             f"{guardadas} de hoy guardadas, {len(diaria)} días")
    salida = {f.isoformat(): {str(hh): x for hh, x in sorted(hs.items())} for f, hs in sorted(memo.items())}
    return linea, salida


def por_horas(horas_dia):
    """Convierte {hora: {...}} en listas de 24 valores (rellenando huecos con el vecino)."""
    temp, lluvia, iconos = [], [], {}
    ultimo = None
    for h in range(24):
        x = horas_dia.get(h) or ultimo
        if x is None:
            x = next(iter(horas_dia.values()))
        temp.append(x["temp"]); lluvia.append(x["lluvia"]); ultimo = x
        if h % 3 == 0:
            iconos[h] = x["icono"]
    return temp, lluvia, iconos


def iconos_por_horas(horas_dia):
    """Icono del tiempo de cada una de las 24 horas."""
    out, ultimo = [], None
    for h in range(24):
        x = horas_dia.get(h) or ultimo or next(iter(horas_dia.values()))
        ultimo = x
        out.append(x["icono"])
    return out


def viento_por_horas(horas_dia):
    """Velocidad (km/h) y dirección (grados) de cada hora; (None, None) si no hay datos de viento."""
    vel, dirs, ultimo = [], [], None
    for h in range(24):
        x = horas_dia.get(h) or ultimo or next(iter(horas_dia.values()))
        ultimo = x
        vel.append(x.get("viento"))
        dirs.append(x.get("dir"))
    if any(v is None for v in vel):
        return None, None
    return vel, dirs


def ahora():
    return datetime.now(TZ)


def manana(d: date):
    return d + timedelta(days=1)
