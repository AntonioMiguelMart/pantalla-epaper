import io
import os
import sys
import unittest
from datetime import date, datetime
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "generador"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aemet  # noqa: E402
import datos  # noqa: E402
import mapa  # noqa: E402

TZ = datos.TZ


def xml_horaria(dias, nombre="Murcia"):
    """dias: {fecha: {hora: (temp, cielo, dirección, km/h)}} → bytes como los de AEMET (ISO-8859-15)."""
    cuerpo = ""
    for f, hs in dias.items():
        cuerpo += f'<dia fecha="{f}" orto="08:12" ocaso="17:45">'
        for h, (t, cielo, rumbo, vel) in hs.items():
            cuerpo += (f'<estado_cielo periodo="{h:02d}" descripcion="x">{cielo}</estado_cielo>'
                       f'<precipitacion periodo="{h:02d}">0</precipitacion>'
                       f'<temperatura periodo="{h:02d}">{t}</temperatura>'
                       f'<sens_termica periodo="{h:02d}">{t - 2}</sens_termica>'
                       f'<viento periodo="{h:02d}"><direccion>{rumbo}</direccion><velocidad>{vel}</velocidad></viento>'
                       f'<racha_max periodo="{h:02d}">{vel + 8}</racha_max>')
        for p, v in (("0107", 0), ("0713", 10), ("1319", 40), ("1901", 70)):
            cuerpo += f'<prob_precipitacion periodo="{p}">{v}</prob_precipitacion><prob_tormenta periodo="{p}">0</prob_tormenta>'
        cuerpo += "</dia>"
    return (f'<?xml version="1.0" encoding="ISO-8859-15"?><root id="30030"><nombre>{nombre}</nombre>'
            '<elaborado>2026-12-14T07:43:09</elaborado><prediccion>' + cuerpo + '</prediccion></root>').encode("iso-8859-15")


def xml_diaria(dias, nombre="Murcia"):
    """dias: {fecha: (máx, mín, cielo 00-24, lluvia 00-24, [(dirección, km/h) por periodo])}"""
    cuerpo = ""
    for f, (mx, mn, cielo, lluvia, vientos) in dias.items():
        cuerpo += (f'<dia fecha="{f}"><prob_precipitacion periodo="00-24">{lluvia}</prob_precipitacion>'
                   '<prob_precipitacion periodo="00-12"></prob_precipitacion><cota_nieve_prov periodo="00-24"/>'
                   f'<estado_cielo periodo="00-24" descripcion="x">{cielo}</estado_cielo>'
                   '<estado_cielo periodo="00-12" descripcion=""></estado_cielo>')
        for i, (rumbo, vel) in enumerate(vientos):
            cuerpo += f'<viento periodo="{["00-24", "12-18", "18-24"][i]}"><direccion>{rumbo}</direccion><velocidad>{vel}</velocidad></viento>'
        cuerpo += (f'<racha_max periodo="00-24"/><temperatura><maxima>{mx}</maxima><minima>{mn}</minima>'
                   f'<dato hora="6">{mn}</dato><dato hora="12">{mx - 3}</dato><dato hora="18">{mx - 4}</dato>'
                   f'<dato hora="24">{mn + 2}</dato></temperatura><sens_termica><maxima>{mx}</maxima>'
                   f'<minima>{mn - 2}</minima></sens_termica></dia>')
    return (f'<?xml version="1.0" encoding="ISO-8859-15"?><root><nombre>{nombre}</nombre><prediccion>'
            + cuerpo + '</prediccion></root>').encode("iso-8859-15")


class Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def base_open_meteo():
    horas = {date(2026, 12, 14): {h: {"temp": 4.0 + h / 3, "icono": "nubes", "viento": 30, "dir": 90, "lluvia": 0}
                                  for h in range(24)},
             date(2026, 12, 15): {h: {"temp": 3.0 + h / 3, "icono": "nubes", "viento": 30, "dir": 90, "lluvia": 0}
                                  for h in range(24)}}
    dias = [{"fecha": date(2026, 12, 14), "max": 15, "min": 3, "icono": "nubes", "lluvia": 0},
            {"fecha": date(2026, 12, 15), "max": 14, "min": 2, "icono": "nubes", "lluvia": 0},
            {"fecha": date(2026, 12, 16), "max": 16, "min": 4, "icono": "nubes", "lluvia": 0}]
    return horas, dias


class TestLectura(unittest.TestCase):
    def test_iconos(self):
        self.assertEqual(aemet.icono("11"), "sol")
        self.assertEqual(aemet.icono("11n"), "luna")
        self.assertEqual(aemet.icono("13n"), "luna_nubes")
        self.assertEqual(aemet.icono("16"), "nubes")
        self.assertEqual(aemet.icono("46"), "lluvia")
        self.assertIsNone(aemet.icono(""))

    def test_horaria(self):
        with mock.patch("urllib.request.urlopen", return_value=Respuesta(xml_horaria(
                {"2026-12-14": {14: (18, "11", "O", 7), 20: (12, "12n", "C", 0)},
                 "2026-12-15": {0: (9, "11n", "NE", 5)}}))):
            h = aemet.horaria(aemet.xml("https://x/municipios_h/localidad_h_30030.xml"))
        hoy, man = date(2026, 12, 14), date(2026, 12, 15)
        self.assertEqual(h[hoy][14], {"temp": 18.0, "icono": "sol", "viento": 7, "dir": 270, "lluvia": 40})
        self.assertEqual(h[hoy][20], {"temp": 12.0, "icono": "luna_nubes", "viento": 0, "lluvia": 70})  # calma: sin dirección
        self.assertEqual(h[hoy][3]["lluvia"], 0)
        self.assertEqual(h[man][0]["lluvia"], 70)  # el bloque 19-01 del día anterior
        self.assertEqual(h[man][0]["dir"], 45)

    def test_codificacion(self):
        texto = '<?xml version="1.0" encoding="ISO-8859-15"?><root><nombre>Águilas</nombre><d>Almería</d></root>'
        doble = texto.encode("utf-8").decode("latin-1").encode("utf-8")  # «Ãguilas», como llega a veces
        for crudo in (texto.encode("utf-8"), texto.encode("iso-8859-15"), doble):
            with mock.patch("urllib.request.urlopen", return_value=Respuesta(crudo)):
                r = aemet.xml("https://x")
            self.assertEqual((r.findtext("nombre"), r.findtext("d")), ("Águilas", "Almería"))
        mal = "Águilas".encode("utf-8").decode("latin-1")  # «Ã\x81guilas»
        self.assertEqual(aemet._reparar(mal + " €"), "Águilas €")  # mezcla: trozo a trozo

    def test_municipio_por_codigo(self):
        r = aemet.ET.fromstring('<root id="30003"><nombre>lo que sea</nombre></root>')
        self.assertTrue(aemet.es_municipio(r, "Águilas", "30003"))
        self.assertFalse(aemet.es_municipio(r, "Águilas", "30030"))

    def test_diaria(self):
        with mock.patch("urllib.request.urlopen", return_value=Respuesta(xml_diaria(
                {"2026-12-14": (19, 8, "11", 0, [("O", 10), ("NO", 25), ("C", 0)])}))):
            raiz = aemet.xml("https://x/municipios/localidad_30030.xml")
        d = aemet.diaria(raiz)[date(2026, 12, 14)]
        self.assertEqual(d, {"max": 19, "min": 8, "horas": {6: 8, 12: 16, 18: 15, 24: 10}, "icono": "sol",
                             "lluvia": 0, "viento": 25, "viento_dir": 315})
        self.assertTrue(aemet.es_municipio(raiz, "Murcia"))
        self.assertFalse(aemet.es_municipio(raiz, "Lorca"))
        for esperado, fichero in (("El Ejido", "Ejido, El"), ("Alicante", "Alicante/Alacant"),
                                  ("Caravaca", "Caravaca de la Cruz"), ("Águilas", "Aguilas")):
            r = aemet.ET.fromstring(f"<root><nombre>{fichero}</nombre></root>")
            self.assertTrue(aemet.es_municipio(r, esperado), fichero)


class TestVistaNormal(unittest.TestCase):
    """AEMET publica a media mañana una horaria que ya no trae la madrugada (caso real del 14-dic)."""

    def setUp(self):
        self.horaria = xml_horaria({"2026-12-14": {h: (8 + max(0, h - 8), "11" if 8 <= h < 18 else "11n", "O", 6)
                                                   for h in range(7, 24)},
                                    "2026-12-15": {h: (7, "13", "SE", 12) for h in range(24)}})
        self.diaria = xml_diaria({"2026-12-14": (20, 7, "11", 0, [("O", 10)]),
                                  "2026-12-15": (19, 5, "13", 20, [("SE", 15)])})

    def abrir(self, req, timeout=30):
        return Respuesta(self.horaria if "municipios_h" in req.full_url else self.diaria)

    def aplicar(self, memoria=None):
        horas, dias = base_open_meteo()
        with mock.patch("urllib.request.urlopen", side_effect=self.abrir):
            linea, memo = datos.aplicar_aemet(horas, dias, ahora=datetime(2026, 12, 14, 11, 0, tzinfo=TZ),
                                              memoria=memoria)
        return horas, dias, linea, memo

    def test_aplica_todo_lo_de_aemet(self):
        horas, dias, linea, _ = self.aplicar()
        hoy = date(2026, 12, 14)
        # La lluvia sigue de Open-Meteo, hora a hora (en base_open_meteo, 0)
        self.assertEqual(horas[hoy][8], {"temp": 8, "icono": "sol", "viento": 6, "dir": 270, "lluvia": 0})
        self.assertEqual(horas[hoy][16]["temp"], 16)
        self.assertEqual(horas[hoy][15]["lluvia"], 0)
        self.assertEqual(horas[date(2026, 12, 15)][12]["dir"], 135)
        self.assertEqual([(d["max"], d["min"], d["icono"], d["lluvia"]) for d in dias],
                         [(20, 7, "sol", 0), (19, 5, "poco_nuboso", 20), (16, 4, "nubes", 0)])
        self.assertIn("AEMET 11.0°", linea)

    def test_madrugada_sin_memoria_sale_de_los_puntos_de_aemet(self):
        horas, _, _, _ = self.aplicar()
        hoy = date(2026, 12, 14)
        # Nada de Open-Meteo corregido (eso daba 10-12° de madrugada): punto de las 6 (7°) y,
        # entre las 6 y las 7, hacia el primer dato horario (8°)
        self.assertEqual([round(horas[hoy][h]["temp"]) for h in range(0, 8)], [7, 7, 7, 7, 7, 7, 7, 8])
        self.assertEqual(horas[hoy][3]["icono"], "nubes")  # sin dato de AEMET, el resto sigue de Open-Meteo

    def test_madrugada_con_memoria_conserva_lo_que_dijo_aemet(self):
        memoria = {"2026-12-13": {"23": {"temp": 11.0}},
                   "2026-12-14": {str(h): {"temp": t, "icono": "luna"} for h, t in
                                  ((2, 8.0), (3, 9.0), (4, 9.0), (5, 8.0), (6, 8.0), (7, 99.0))},
                   "2026-12-01": {"5": {"temp": 1.0}}}
        horas, _, linea, memo = self.aplicar(memoria)
        hoy = date(2026, 12, 14)
        self.assertEqual([horas[hoy][h]["temp"] for h in range(2, 8)], [8, 9, 9, 8, 8, 8])  # las 7: lo nuevo manda
        self.assertEqual(horas[hoy][5]["icono"], "luna")
        self.assertAlmostEqual(horas[hoy][0]["temp"], 11 + (8 - 11) * 1 / 3)  # entre las 23 de ayer y las 2
        self.assertIn("5 de hoy guardadas", linea)  # de 2 a 6
        self.assertNotIn("2026-12-01", memo)        # lo viejo se tira
        self.assertEqual(memo["2026-12-14"]["5"]["temp"], 8.0)
        self.assertEqual(memo["2026-12-14"]["7"]["temp"], 8)

    def test_sin_open_meteo_la_lluvia_sale_de_los_bloques_de_aemet(self):
        horas, dias = datos.esqueleto(date(2026, 12, 14))
        with mock.patch("urllib.request.urlopen", side_effect=self.abrir):
            datos.aplicar_aemet(horas, dias, ahora=datetime(2026, 12, 14, 11, 0, tzinfo=TZ))
        hoy = date(2026, 12, 14)
        self.assertEqual([horas[hoy][h]["lluvia"] for h in (3, 8, 15, 21)], [0, 10, 40, 70])
        self.assertEqual(horas[hoy][3]["icono"], "luna")  # sin Open-Meteo, del vecino más cercano de AEMET
        self.assertEqual(dias[0]["amanece"], "8:12")

    def test_sin_diaria_usa_la_horaria(self):
        horas, dias = base_open_meteo()

        def abrir(req, timeout=30):
            if "municipios_h" in req.full_url:
                return Respuesta(self.horaria)
            raise OSError("HTTP 500")
        with mock.patch("urllib.request.urlopen", side_effect=abrir):
            datos.aplicar_aemet(horas, dias, ahora=datetime(2026, 12, 14, 11, 0, tzinfo=TZ))
        self.assertEqual((dias[1]["max"], dias[1]["min"]), (7, 7))
        self.assertEqual((dias[0]["max"], dias[0]["min"]), (15, 3))  # hoy AEMET no da 20 horas: Open-Meteo

    def test_si_falla_no_toca_nada(self):
        horas, dias = base_open_meteo()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")):
            with self.assertRaises(OSError):
                datos.aplicar_aemet(horas, dias)
        self.assertEqual(base_open_meteo(), (horas, dias))


class TestMapaAemet(unittest.TestCase):
    def test_aemet_y_respaldo(self):
        hoy, man = date(2026, 12, 14), date(2026, 12, 15)
        nombres = {v: k for k, v in mapa.MUNICIPIOS.items()}

        def abrir(req, timeout=30):
            codigo = req.full_url.split("localidad_")[1][:5]
            nombre = nombres[codigo]
            if nombre == "Lorca":
                raise OSError("HTTP 404")
            if nombre == "Yecla":
                nombre = "Jumilla"  # código equivocado: no se usa
            return Respuesta(xml_diaria({"2026-12-14": (20, 9, "12", 10, [("O", 22)]),
                                         "2026-12-15": (18, 7, "15", 60, [("NE", 35)])}, nombre))

        def open_meteo(url, headers=None, timeout=30):
            d = {"time": [hoy.isoformat(), man.isoformat()], "weather_code": [0, 0],
                 "temperature_2m_max": [15.0, 14.0], "temperature_2m_min": [3.0, 2.0],
                 "precipitation_probability_max": [0, 0], "wind_speed_10m_max": [10.0, 10.0],
                 "wind_direction_10m_dominant": [90, 90]}
            return [{"daily": d} for _ in mapa.LUGARES]

        with mock.patch("urllib.request.urlopen", side_effect=abrir), \
                mock.patch.object(datos, "_get_json", side_effect=open_meteo), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as salida:
            m_hoy, m_man = mapa.datos_mapas([(hoy, "Lunes 14 dic", "hoy"), (man, "Martes 15 dic", "manana")], "9:00")
        self.assertEqual(m_hoy["lugares"]["Murcia"], {"icono": "poco_nuboso", "max": 20, "min": 9, "lluvia": 10,
                                                      "viento": 22, "viento_dir": 270})
        self.assertEqual(m_man["lugares"]["Albacete"]["max"], 18)
        self.assertEqual(m_hoy["lugares"]["Lorca"]["max"], 15)  # AEMET falló: Open-Meteo
        self.assertEqual(m_hoy["lugares"]["Yecla"]["max"], 15)  # fichero de otro municipio: Open-Meteo
        self.assertIn("16/18 localidades con AEMET", salida.getvalue())
        self.assertIn("Yecla (el fichero es de Jumilla)", salida.getvalue())


class TestSinOpenMeteo(unittest.TestCase):
    """14-dic-2026: Open-Meteo no respondió y la publicación entera falló. Ahora sigue con AEMET."""

    def test_publica_solo_con_aemet(self):
        import json
        import tempfile
        import main
        import test_generador as tg
        momento = datetime(2026, 12, 14, 12, 5, tzinfo=TZ)
        horaria = xml_horaria({"2026-12-14": {h: (8 + max(0, h - 8), "11", "O", 6) for h in range(7, 24)},
                               "2026-12-15": {h: (7, "13", "SE", 12) for h in range(24)}})
        nombres = {v: k for k, v in mapa.MUNICIPIOS.items()}

        def abrir(req, timeout=30):
            if "municipios_h" in req.full_url:
                return Respuesta(horaria)
            nombre = nombres[req.full_url.split("localidad_")[1][:5]]
            return Respuesta(xml_diaria({f"2026-12-{d}": (19, 7, "12", 10, [("O", 10)]) for d in range(14, 21)}, nombre))

        def red(url, headers=None, timeout=30):
            if "open-meteo" in url:
                raise TimeoutError("The handshake operation timed out")
            return tg.redata_respuesta(date.fromisoformat(url.split("start_date=")[1][:10]), base=100.0)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(datos, "_get_json", side_effect=red), \
                mock.patch("urllib.request.urlopen", side_effect=abrir), \
                mock.patch.object(main, "ahora", return_value=momento), \
                mock.patch.object(main, "leer_publicado", side_effect=OSError("404")), \
                mock.patch.object(main, "avisos_zona", return_value=[]), \
                mock.patch.object(main, "avisos_provincias", return_value=[]), \
                mock.patch.object(sys, "argv", ["main.py", "--salida", tmp]), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as salida:
            self.assertEqual(main.main(), 0)
            self.assertTrue(os.path.exists(os.path.join(tmp, "pantalla.bin")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "mapa_hoy.bin")))
            memoria = json.load(open(os.path.join(tmp, "aemet_horas.json"), encoding="utf-8"))
        self.assertIn("todo de AEMET", salida.getvalue())
        self.assertIn("18/18 localidades con AEMET", salida.getvalue())
        self.assertEqual(memoria["2026-12-14"]["12"]["temp"], 12.0)


if __name__ == "__main__":
    unittest.main()


class TestTramos(unittest.TestCase):
    def test_tramos_2_0td(self):
        lunes, sabado, festivo = date(2026, 12, 14), date(2026, 12, 19), date(2026, 12, 8)
        self.assertEqual([datos.tramo_2_0td(lunes, h) for h in (0, 7, 8, 9, 10, 13, 14, 17, 18, 21, 22, 23)],
                         ["valle", "valle", "llano", "llano", "punta", "punta", "llano", "llano",
                          "punta", "punta", "llano", "llano"])
        self.assertEqual({datos.tramo_2_0td(sabado, h) for h in range(24)}, {"valle"})
        self.assertEqual({datos.tramo_2_0td(festivo, h) for h in range(24)}, {"valle"})

    def test_cabecera_con_la_luz_de_ahora(self):
        import render
        for tramo in ("punta", "llano", "valle"):
            d = render.ejemplo("manana", 21)
            d["luz_ahora"] = {"hora": 21, "tramo": tramo, "precio": d["ahora_precio"]}
            self.assertEqual(render.dibujar(d).size, (800, 480))
