"""Avisos meteorológicos de AEMET (Meteoalerta) para una zona, sin registro.

AEMET publica por zona un canal RSS cuyo primer elemento es un .tar.gz con todos los avisos
activos en formato CAP 1.2 (uno por fichero XML). Zona de Alquerías: Vega del Segura (733003).
Cualquier fallo se trata como "sin aviso": la pantalla nunca debe romperse por esto.
"""
import io
import tarfile
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

from datos import TZ, UA

ZONA = "733003"  # Vega del Segura
RSS = "https://www.aemet.es/documentos_d/eltiempo/prediccion/avisos/rss/CAP_AFAZ{zona}_RSS.xml"
# Canales por provincia (código = comunidad + provincia), para el mapa
RSS_PROVINCIA = "https://www.aemet.es/documentos_d/eltiempo/prediccion/avisos/rss/CAP_AFAP{codigo}_RSS.xml"
PROVINCIAS = {"Murcia": "7330", "Alicante": "7703", "Almería": "6104", "Albacete": "6802"}
NS = {"cap": "urn:oasis:names:tc:emergency:cap:1.2"}
NIVELES = {"amarillo": 1, "naranja": 2, "rojo": 3}
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={**UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _texto(el, ruta):
    x = el.find(ruta, NS)
    return (x.text or "").strip() if x is not None else ""


def _valor(info, etiqueta, nombre):
    for p in info.findall(f"cap:{etiqueta}", NS):
        if _texto(p, "cap:valueName") == nombre:
            return _texto(p, "cap:value")
    return ""


def leer_cap(xml_bytes, zona=ZONA):
    """Avisos (amarillo, naranja o rojo) de un mensaje CAP de AEMET para la zona dada."""
    raiz = ET.fromstring(xml_bytes)
    ident = _texto(raiz, "cap:identifier")
    refs = _texto(raiz, "cap:references")
    referenciados = {r.split(",")[1] for r in refs.split() if r.count(",") >= 2}
    avisos = []
    for info in raiz.findall("cap:info", NS):
        if not _texto(info, "cap:language").lower().startswith("es"):
            continue
        nivel = _valor(info, "parameter", "AEMET-Meteoalerta nivel").lower()
        if nivel not in NIVELES:
            continue
        areas = [(_valor(a, "geocode", "AEMET-Meteoalerta zona"), _texto(a, "cap:areaDesc"))
                 for a in info.findall("cap:area", NS)]
        if zona and areas and not any(z.startswith(zona) for z, _ in areas):
            continue
        nombres = [n for z, n in areas if n and (not zona or z.startswith(zona))]
        fen = _valor(info, "eventCode", "AEMET-Meteoalerta fenomeno")
        fen = fen.split(";", 1)[1] if ";" in fen else (fen or _texto(info, "cap:event"))
        par = _valor(info, "parameter", "AEMET-Meteoalerta parametro").split(";")
        detalle = f"{par[1]} {par[2]}".strip() if len(par) >= 3 and par[2].strip() else ""
        try:
            desde = datetime.fromisoformat(_texto(info, "cap:onset")).astimezone(TZ)
            hasta = datetime.fromisoformat(_texto(info, "cap:expires")).astimezone(TZ)
        except ValueError:
            continue
        avisos.append({"id": ident, "nivel": nivel, "fenomeno": fen.strip().capitalize(),
                       "detalle": detalle, "desde": desde, "hasta": hasta, "zonas": nombres})
    return avisos, referenciados


def _avisos_canal(url, zona):
    rss = ET.fromstring(_get(url))
    enlace = next((i.findtext("link") for i in rss.iter("item") if (i.findtext("link") or "").endswith(".tar.gz")), None)
    if not enlace:
        return []
    avisos, referenciados = [], set()
    with tarfile.open(fileobj=io.BytesIO(_get(enlace)), mode="r:gz") as tar:
        for m in tar.getmembers():
            if m.isfile() and m.name.lower().endswith(".xml"):
                a, r = leer_cap(tar.extractfile(m).read(), zona)
                avisos += a
                referenciados |= r
    # Un mensaje que otro actualiza ya no vale
    return [a for a in avisos if a["id"] not in referenciados]


def avisos_provincias(provincias=PROVINCIAS):
    """Avisos de las provincias del mapa. None si no se pudo leer ninguna (para no decir «sin avisos»)."""
    todos, leidas = [], 0
    for nombre, codigo in provincias.items():
        try:
            todos += _avisos_canal(RSS_PROVINCIA.format(codigo=codigo), codigo)
            leidas += 1
        except Exception as e:  # noqa: BLE001
            print(f"Avisos AEMET de {nombre} no disponibles: {type(e).__name__}: {e}")
    return todos if leidas else None


def avisos_del_dia(avisos, dia):
    """Avisos que tocan el día `dia`, agrupados por nivel y fenómeno, para el mapa.

    Devuelve [{"nivel", "fenomeno", "zonas": [...], "horario": "de 12:00 a 20:00"}], del más alto
    al más bajo, o None si `avisos` es None (no se pudieron leer)."""
    if avisos is None:
        return None
    inicio = datetime.combine(dia, datetime.min.time(), TZ)
    fin = inicio + timedelta(days=1)
    grupos = {}
    for a in avisos:
        if not (a["desde"] < fin and a["hasta"] > inicio):
            continue
        g = grupos.setdefault((a["nivel"], a["fenomeno"]), {"desde": a["desde"], "hasta": a["hasta"], "zonas": []})
        g["desde"], g["hasta"] = min(g["desde"], a["desde"]), max(g["hasta"], a["hasta"])
        g["zonas"] += [z for z in a.get("zonas", []) if z not in g["zonas"]]

    def hora(t):
        return f"{t.hour:02d}:{t.minute:02d}"

    salida = []
    for (nivel, fen), g in sorted(grupos.items(), key=lambda x: (-NIVELES[x[0][0]], x[1]["desde"])):
        antes, despues = g["desde"] <= inicio, g["hasta"] >= fin
        horario = ("todo el día" if antes and despues else f"hasta las {hora(g['hasta'])}" if antes
                   else f"desde las {hora(g['desde'])}" if despues else f"de {hora(g['desde'])} a {hora(g['hasta'])}")
        salida.append({"nivel": nivel, "fenomeno": fen, "zonas": g["zonas"], "horario": horario})
    return salida


def avisos_zona(zona=ZONA):
    """Todos los avisos vigentes o previstos de la zona (lista vacía si no hay o si algo falla)."""
    try:
        return _avisos_canal(RSS.format(zona=zona), zona)
    except Exception as e:  # noqa: BLE001
        print(f"Avisos AEMET no disponibles: {type(e).__name__}: {e}")
        return []


def aviso_para(avisos, inicio, fin):
    """Resumen del aviso más alto que coincide con [inicio, fin), o None.

    Devuelve {"nivel": "amarillo", "texto": "Vientos · Rachas máximas 70 km/h · de 12:00 a 20:00"}.
    """
    activos = [a for a in avisos if a["desde"] < fin and a["hasta"] > inicio]
    if not activos:
        return None
    activos.sort(key=lambda a: (-NIVELES[a["nivel"]], a["desde"]))
    nivel = activos[0]["nivel"]
    fenomenos = list(dict.fromkeys(a["fenomeno"] for a in activos))
    desde, hasta = min(a["desde"] for a in activos), max(a["hasta"] for a in activos)

    def hora(t):
        return f"{t.hour:02d}:{t.minute:02d}"

    if desde.date() == hasta.date() or (hasta - desde <= timedelta(hours=24) and hasta.time() == datetime.min.time()):
        rango = f"de {hora(desde)} a {hora(hasta) if hasta.date() == desde.date() else '24:00'}"
    else:
        rango = f"del {DIAS[desde.weekday()]} {hora(desde)} al {DIAS[hasta.weekday()]} {hora(hasta)}"
    if len(fenomenos) == 1:
        partes = [fenomenos[0]] + ([activos[0]["detalle"]] if activos[0]["detalle"] else []) + [rango]
    else:
        partes = [", ".join(fenomenos[:-1]) + " y " + fenomenos[-1].lower(), rango]
    return {"nivel": nivel, "texto": " · ".join(partes)}
