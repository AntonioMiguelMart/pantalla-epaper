"""Previsión municipal de AEMET: ficheros XML públicos, sin registro ni clave.

- Horaria (hoy y mañana): https://www.aemet.es/xml/municipios_h/localidad_h_<código INE>.xml
  Por hora: estado del cielo, temperatura, viento (dirección cardinal y km/h). La probabilidad de
  lluvia viene en bloques de 6 horas (periodo "0107", "0713", "1319", "1901").
- Diaria (7 días): https://www.aemet.es/xml/municipios/localidad_<código INE>.xml
  Por día: máxima y mínima, y estado del cielo, lluvia y viento por periodos ("00-24", "12-18"…).
"""
import re
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, timedelta

UA = "pantalla-epaper/1.0 (+https://github.com)"
HORARIA = "https://www.aemet.es/xml/municipios_h/localidad_h_{m}.xml"
DIARIA = "https://www.aemet.es/xml/municipios/localidad_{m}.xml"
RUMBOS = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SO": 225, "O": 270, "NO": 315}
# Periodos de la diaria, del más útil al menos para resumir el día (los ya pasados vienen vacíos)
PERIODOS_DIA = ("00-24", "12-24", "00-12", "12-18", "06-12", "18-24", "00-06")


def xml(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        crudo = r.read()
    # AEMET declara ISO-8859-15 pero algunos ficheros vienen en UTF-8 («Ãguilas»): se prueba primero
    # UTF-8, que con tildes en ISO-8859 casi nunca es válido, y si no, lo declarado
    try:
        texto = crudo.decode("utf-8")
    except UnicodeDecodeError:
        cabecera = crudo[:200].decode("ascii", "ignore").lower()
        texto = crudo.decode("iso-8859-15" if "8859-15" in cabecera else "iso-8859-1", "replace")
    texto = _reparar(texto)
    if texto.startswith("<?xml"):
        texto = texto[texto.index("?>") + 2:]
    return ET.fromstring(texto)


def _reparar(t):
    """Algunos ficheros de AEMET traen el texto codificado dos veces («AlmerÃ­a»): se deshace."""
    if not t or "Ã" not in t:
        return t
    try:
        return t.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        # mezcla de partes bien y mal: se arregla trozo a trozo lo que se pueda
        return re.sub(r"Ã[\x80-\xbf]", lambda m: _reparar_par(m.group()), t)


def _reparar_par(par):
    try:
        return par.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return par


def _sin_acentos(t):
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


def _palabras(t):
    return set(re.findall(r"[a-zñ]+", _sin_acentos(t)))


def es_municipio(raiz, nombre, codigo=None):
    """El fichero es del municipio esperado (por si un código está mal: mejor no usarlo).
    Si el fichero trae su código (id="30030") manda ese; si no, el nombre por palabras: «El Ejido»
    vale para «Ejido, El» y «Alicante» para «Alicante/Alacant»."""
    if codigo and raiz.get("id"):
        return raiz.get("id").strip() == codigo
    return _palabras(nombre) <= _palabras(_reparar(raiz.findtext("nombre")))


def icono(codigo, es_dia=True):
    """Código de estado del cielo de AEMET ("11", "12n", "46"…) → icono de la pantalla."""
    c = (codigo or "").strip()
    if not c:
        return None
    noche = c.endswith("n") or not es_dia
    c = c.rstrip("n")
    if not c.isdigit():
        return None
    n = int(c)
    if n == 11:
        return "luna" if noche else "sol"
    if n in (12, 13, 17):  # poco nuboso, intervalos nubosos, nubes altas
        return "luna_nubes" if noche else "poco_nuboso"
    if n in (14, 15, 16, 81, 82, 83):  # nuboso, muy nuboso, cubierto, niebla, bruma, calima
        return "nubes"
    return "lluvia"  # lluvia, lluvia escasa, chubascos, tormenta y nieve


def _entero(t):
    t = (t or "").strip()
    try:
        return int(float(t))
    except ValueError:
        return None


def _viento(v):
    """<viento><direccion>O</direccion><velocidad>7</velocidad></viento> → (km/h, grados o None)."""
    vel = _entero(v.findtext("velocidad"))
    return vel, RUMBOS.get((v.findtext("direccion") or "").strip().upper())


def horaria(raiz):
    """{fecha: {hora: {"temp", "icono", "viento", "dir", "lluvia"}}} con lo que venga en el fichero."""
    salida = defaultdict(lambda: defaultdict(dict))
    lluvia_noche = {}  # el bloque "1901" de un día cubre también la hora 0 del siguiente
    for dia in raiz.iter("dia"):
        fecha = date.fromisoformat(dia.get("fecha")[:10])
        horas = salida[fecha]
        for e in dia.findall("temperatura"):
            if e.get("periodo") and _entero(e.text) is not None:
                horas[int(e.get("periodo"))]["temp"] = float(e.text)
        for e in dia.findall("estado_cielo"):
            ic = icono(e.text)
            if e.get("periodo") and ic:
                horas[int(e.get("periodo"))]["icono"] = ic
        for e in dia.findall("viento"):
            if not e.get("periodo"):
                continue
            vel, grados = _viento(e)
            if vel is not None:
                horas[int(e.get("periodo"))]["viento"] = vel
                if grados is not None:
                    horas[int(e.get("periodo"))]["dir"] = grados
        for e in dia.findall("prob_precipitacion"):
            p, valor = e.get("periodo") or "", _entero(e.text)
            if len(p) != 4 or valor is None:
                continue
            ini, fin = int(p[:2]), int(p[2:])
            for h in range(24):
                if (ini <= h < fin) if ini < fin else (h >= ini):
                    horas[h]["lluvia"] = valor
            if fin < ini:
                lluvia_noche[fecha + timedelta(days=1)] = valor
    for fecha, valor in lluvia_noche.items():
        if fecha in salida and 0 in salida[fecha]:
            salida[fecha][0].setdefault("lluvia", valor)
    return {f: {h: dict(x) for h, x in hs.items() if x} for f, hs in salida.items()}


def sol(raiz):
    """{fecha: ("8:12", "17:45")}: salida y puesta del sol de la horaria (atributos orto y ocaso)."""
    salida = {}
    for dia in raiz.iter("dia"):
        orto, ocaso = dia.get("orto"), dia.get("ocaso")
        if orto and ocaso:
            salida[date.fromisoformat(dia.get("fecha")[:10])] = tuple(f"{int(t[:2])}:{t[3:5]}" for t in (orto, ocaso))
    return salida


def diaria(raiz):
    """{fecha: {"max", "min", "horas": {6: t, 12: t, 18: t, 24: t}, "icono", "lluvia", "viento",
    "viento_dir"}} con lo que venga."""
    salida = {}
    for dia in raiz.iter("dia"):
        fecha = date.fromisoformat(dia.get("fecha")[:10])
        d = {}
        t = dia.find("temperatura")
        if t is not None:
            mx, mn = _entero(t.findtext("maxima")), _entero(t.findtext("minima"))
            if mx is not None and mn is not None:
                d["max"], d["min"] = mx, mn
            puntos = {int(e.get("hora")): _entero(e.text) for e in t.findall("dato")
                      if (e.get("hora") or "").isdigit() and _entero(e.text) is not None}
            if puntos:
                d["horas"] = puntos  # temperatura a las 6, 12, 18 y 24 h
        cielo = {e.get("periodo") or "00-24": e.text for e in dia.findall("estado_cielo")}
        for p in PERIODOS_DIA:
            if icono(cielo.get(p)):
                d["icono"] = icono(cielo[p])
                break
        lluvia = {e.get("periodo") or "00-24": _entero(e.text) for e in dia.findall("prob_precipitacion")}
        if lluvia.get("00-24") is not None:
            d["lluvia"] = lluvia["00-24"]
        elif any(v is not None for v in lluvia.values()):
            d["lluvia"] = max(v for v in lluvia.values() if v is not None)
        vientos = [_viento(e) for e in dia.findall("viento")]
        vientos = [v for v in vientos if v[0] is not None]
        if vientos:
            vel, grados = max(vientos, key=lambda v: v[0])
            d["viento"], d["viento_dir"] = vel, grados
        if d:
            salida[fecha] = d
    return salida
