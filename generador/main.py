"""Genera la pantalla con datos reales y la deja en la carpeta de salida.

Salida:
  pantalla.png   imagen de 800x480 en 4 grises (para verla)
  pantalla.bin   la misma imagen en 2 bits por píxel
  estado.json    versión, modo, hora de generación...
  horas/AAAA-MM-DD_HH.bin   la imagen de cada hora que queda de hoy (y de todo mañana, si ya hay precios)
  indice.txt     una línea por imagen: "clave versión"; la primera es "actual <versión>" (pantalla.bin)
  index.html     visor para el móvil o el PC

La pantalla elige la imagen de su hora en indice.txt. Así se ve bien aunque GitHub
tarde horas en lanzar la siguiente ejecución.

Uso:
  python generador/main.py --salida salida
  python generador/main.py --salida salida --esperar-manana   # por la tarde: espera a los precios de mañana
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta
from datetime import time as hora_reloj

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datos import (TZ, ahora, iconos_por_horas, por_horas, precios_pvpc, aplicar_aemet, esqueleto, tiempo, tramo_2_0td,  # noqa: E402
                   viento_por_horas)
from avisos import aviso_para, avisos_del_dia, avisos_provincias, avisos_zona  # noqa: E402
from render import PANEL_LOCAL, a_bin, dibujar  # noqa: E402
from mapa import datos_mapas, dibujar_mapa  # noqa: E402

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
ABR = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def titulo(f):
    return f"{DIAS[f.weekday()]} {f.day} {MESES[f.month - 1]}"


def esperar_precios_manana(hasta):
    """Consulta cada 2 minutos hasta que estén los precios de mañana o hasta la hora límite."""
    lim_h, lim_m = map(int, hasta.split(":"))
    while True:
        now = ahora()
        p, info = precios_pvpc(now.date() + timedelta(days=1))
        if p:
            print(f"{now:%H:%M} precios de mañana disponibles ({info})")
            return True
        if (now.hour, now.minute) >= (lim_h, lim_m):
            print(f"{now:%H:%M} sin precios de mañana a la hora límite: {info}")
            return False
        print(f"{now:%H:%M} aún no están los precios de mañana; reintento en 2 min")
        time.sleep(120)


URL_PUBLICADA = os.environ.get("URL_PUBLICADA", "https://antoniomiguelmart.github.io/pantalla-epaper")


def leer_publicado(nombre):
    """Lee un JSON de la versión publicada ahora mismo (para lo que se arrastra entre publicaciones)."""
    import urllib.request
    req = urllib.request.Request(f"{URL_PUBLICADA}/{nombre}", headers={"User-Agent": "pantalla-epaper/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default="salida")
    ap.add_argument("--esperar-manana", action="store_true")
    ap.add_argument("--desde", default="19:30", help="hora local a partir de la cual tiene sentido esperar")
    ap.add_argument("--hasta", default="21:45", help="hora local límite de la espera")
    args = ap.parse_args()

    if args.esperar_manana:
        now = ahora()
        dh, dm = map(int, args.desde.split(":"))
        hh, hm = map(int, args.hasta.split(":"))
        if not ((dh, dm) <= (now.hour, now.minute) <= (hh, hm)):
            print(f"{now:%H:%M} fuera de la ventana {args.desde}–{args.hasta}; no hago nada")
            return 0
        p, _ = precios_pvpc(now.date() + timedelta(days=1))
        if p:
            print("Los precios de mañana ya estaban publicados; lo cubre la actualización de cada hora")
            return 0
        if not esperar_precios_manana(args.hasta):
            return 0

    now = ahora()
    hoy_f = now.date()
    man_f = hoy_f + timedelta(days=1)

    p_hoy, f_hoy = precios_pvpc(hoy_f)
    if not p_hoy:
        print(f"ERROR: no hay precios de hoy: {f_hoy}")
        return 1
    p_man, f_man = precios_pvpc(man_f) if now.hour >= 19 else (None, "no toca")
    try:
        horas, dias = tiempo()
        solo_aemet = False
    except Exception as e:  # noqa: BLE001 — Open-Meteo es solo el respaldo: se sigue con AEMET
        print(f"Open-Meteo no disponible, todo de AEMET: {type(e).__name__}: {e}")
        horas, dias = esqueleto(now.date())
        solo_aemet = True
    memoria_aemet = None
    try:
        try:
            memoria_aemet = leer_publicado("aemet_horas.json")
        except Exception as e:  # noqa: BLE001 — la primera vez no existe; sin ella se interpola
            print(f"Sin memoria de AEMET publicada: {type(e).__name__}: {e}")
        linea, memoria_aemet = aplicar_aemet(horas, dias, ahora=now, memoria=memoria_aemet)
        print(linea)
        for f in sorted(horas)[:2]:
            print(f"Temperaturas {f} en pantalla: " +
                  " ".join(f"{h}h {horas[f][h]['temp']:.0f}" for h in sorted(horas[f])))
            print(f"Lluvia {f} en pantalla (%): " +
                  " ".join(f"{h}h {horas[f][h]['lluvia']:.0f}" for h in sorted(horas[f])))
    except Exception as e:  # noqa: BLE001 — sin AEMET se queda la previsión de Open-Meteo
        if solo_aemet:
            raise RuntimeError("Ni Open-Meteo ni AEMET: no hay tiempo que mostrar") from e
        print(f"Previsión de AEMET no disponible, uso Open-Meteo: {type(e).__name__}: {e}")
    dias = [d for d in dias if d.get("max") is not None and d.get("icono")]
    lista_avisos = avisos_zona()  # avisos de AEMET para la Vega del Segura ([] si no hay o falla)
    generado = f"{now:%H:%M}"

    def vista(fecha, hora, precios_dia, precios_sig):
        """Datos de la pantalla para la fecha y hora indicadas.

        A partir de las 19 h, si ya están los precios del día siguiente, se muestran esos.
        """
        sig = bool(precios_sig) and hora >= 19
        dia = fecha + timedelta(days=1) if sig else fecha
        temp, lluvia, iconos = por_horas(horas[dia])
        viento, viento_dir = viento_por_horas(horas[dia])
        info = next((x for x in dias if x["fecha"] == dia), None)  # máxima, mínima, amanecer y atardecer
        # Aviso que afecta a lo que queda del día mostrado (o a todo mañana)
        inicio = datetime.combine(dia, hora_reloj(hora if dia == fecha else 0), TZ)
        aviso = aviso_para(lista_avisos, inicio, datetime.combine(dia + timedelta(days=1), hora_reloj(0), TZ))
        semana = [(ABR[x["fecha"].weekday()], x["icono"], x["max"], x["min"], x["lluvia"])
                  for x in dias if x["fecha"] > dia][:5]
        return {
            "modo": "manana" if sig else "hoy", "hora": hora, "titulo_dia": titulo(dia),
            "precios": precios_sig if sig else precios_dia, "ahora_precio": precios_dia[hora],
            "temp": temp, "lluvia": lluvia, "iconos": iconos, "semana": semana, "panel_local": None,
            "viento": viento, "viento_dir": viento_dir, "iconos_hora": iconos_por_horas(horas[dia]),
            "max_min": (info["max"], info["min"]) if info else None, "aviso": aviso,
            # Viendo la luz de mañana, el precio de ahora no está en la gráfica: va en la cabecera
            # (tramo y precio de esta hora) en lugar de la localidad
            "lugar": None if sig else "Alquerías",
            "luz_ahora": {"hora": hora, "tramo": tramo_2_0td(fecha, hora), "precio": precios_dia[hora]} if sig else None,
            "sol": (info["amanece"], info["atardece"]) if info and info.get("amanece") and info.get("atardece") else None,
        }, dia

    def version(datos):
        # Sin la hora de generación: si los datos no cambian, la versión tampoco.
        return hashlib.sha1(json.dumps(datos, sort_keys=True, default=str).encode()).hexdigest()[:12]

    # Imagen de ahora mismo (visor web y SenseCraft)
    datos, dia = vista(hoy_f, now.hour, p_hoy, p_man)
    modo = datos["modo"]
    img = dibujar({**datos, "generado": generado})
    binario = a_bin(img)
    os.makedirs(os.path.join(args.salida, "horas"), exist_ok=True)
    img.save(os.path.join(args.salida, "pantalla.png"), optimize=True)
    with open(os.path.join(args.salida, "pantalla.bin"), "wb") as fh:
        fh.write(binario)
    indice = [f"actual {version(datos)}"]

    # Mapas del sureste de hoy y de mañana (botones de la izquierda de la pantalla), con los avisos
    # de AEMET de las cuatro provincias. «mapa» es el del día de la vista actual, para los programas
    # de la pantalla anteriores a los dos botones.
    try:
        avisos_mapa = avisos_provincias()
        mapas = datos_mapas([(hoy_f, titulo(hoy_f), "hoy"), (man_f, titulo(man_f), "manana")], generado)
        for (fecha, nombre), d_mapa in zip(((hoy_f, "mapa_hoy"), (man_f, "mapa_manana")), mapas):
            if not d_mapa["lugares"]:
                continue
            d_mapa["avisos"] = avisos_del_dia(avisos_mapa, fecha)
            img_mapa = dibujar_mapa(d_mapa)
            ver = version({k: v for k, v in d_mapa.items() if k != "generado"})
            nombres = [nombre] + (["mapa"] if fecha == dia else [])
            for n in nombres:
                img_mapa.save(os.path.join(args.salida, f"{n}.png"))
                with open(os.path.join(args.salida, f"{n}.bin"), "wb") as fh:
                    fh.write(a_bin(img_mapa))
                indice.append(f"{n} {ver}")
    except Exception as e:  # noqa: BLE001 — sin mapa, la pantalla sigue funcionando
        print(f"Mapa no disponible: {type(e).__name__}: {e}")

    # Imágenes por hora: lo que queda de hoy y, si ya hay precios de mañana, todo mañana
    pendientes = [(hoy_f, h, p_hoy, p_man) for h in range(now.hour, 24)]
    if p_man and man_f in horas:
        pendientes += [(man_f, h, p_man, None) for h in range(24)]
    for fecha, hora, pd, ps in pendientes:
        if fecha + timedelta(days=1) not in horas and hora >= 19 and ps:
            continue
        d_h, _ = vista(fecha, hora, pd, ps)
        clave = f"{fecha.isoformat()}_{hora:02d}"
        with open(os.path.join(args.salida, "horas", f"{clave}.bin"), "wb") as fh:
            fh.write(a_bin(dibujar({**d_h, "generado": generado})))
        indice.append(f"{clave} {version(d_h)}")
    with open(os.path.join(args.salida, "indice.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(indice) + "\n")

    estado = {
        "version": version(datos),
        "generado": now.isoformat(timespec="minutes"),
        "modo": modo,
        "dia": dia.isoformat(),
        "hay_precios_manana": bool(p_man),
        "fuente_precios": f_man if p_man else f_hoy,
        "imagenes_por_hora": len(indice) - 1,
        "panel_local": dict(zip(("x0", "y0", "x1", "y1"), PANEL_LOCAL)),
        "formato_bin": "800x480, 2 bits por píxel, 4 píxeles por byte (bits altos primero), "
                       "0=negro 1=gris oscuro 2=gris claro 3=blanco, 96000 bytes",
    }
    if memoria_aemet:
        with open(os.path.join(args.salida, "aemet_horas.json"), "w", encoding="utf-8") as fh:
            json.dump(memoria_aemet, fh, ensure_ascii=False)
    with open(os.path.join(args.salida, "estado.json"), "w", encoding="utf-8") as fh:
        json.dump(estado, fh, ensure_ascii=False, indent=2)
    for f in os.listdir(os.path.join(RAIZ, "web")):  # visor (index.html) e instalador (instalar.html)
        shutil.copy(os.path.join(RAIZ, "web", f), os.path.join(args.salida, f))
    print(json.dumps(estado, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
