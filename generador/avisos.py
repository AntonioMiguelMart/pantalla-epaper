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
        zonas = {_valor(a, "geocode", "AEMET-Meteoalerta zona") for a in info.findall("cap:area", NS)}
        if zona and zonas and not any(z.startswith(zona) for z in zonas):
            continue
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
                       "detalle": detalle, "desde": desde, "hasta": hasta})
    return avisos, referenciados


def avisos_zona(zona=ZONA):
    """Todos los avisos vigentes o previstos de la zona (lista vacía si no hay o si algo falla)."""
    try:
        rss = ET.fromstring(_get(RSS.format(zona=zona)))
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
