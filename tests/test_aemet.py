import io
import os
import sys
import unittest
from datetime import date, datetime
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "generador"))
import datos  # noqa: E402

TZ = datos.TZ


def xml_horaria(dias):
    """dias: {fecha: {hora: temperatura}} → bytes como los de AEMET (ISO-8859-15)."""
    cuerpo = ""
    for f, hs in dias.items():
        cuerpo += f'<dia fecha="{f}" orto="08:08" ocaso="17:47">'
        for h, t in hs.items():
            cuerpo += (f'<estado_cielo periodo="{h:02d}" descripcion="Despejado">11</estado_cielo>'
                       f'<temperatura periodo="{h:02d}">{t}</temperatura>'
                       f'<sens_termica periodo="{h:02d}">{t - 2}</sens_termica>')
        cuerpo += "</dia>"
    return ('<?xml version="1.0" encoding="ISO-8859-15"?><root id="30030"><origen><productor>Agencia '
            'Estatal de Meteorología - AEMET. Gobierno de España</productor><elaborado>2026-12-14T07:43:09'
            f'</elaborado></origen><nombre>Murcia</nombre><prediccion>{cuerpo}</prediccion></root>').encode("iso-8859-15")


def xml_diaria(dias):
    cuerpo = "".join(
        f'<dia fecha="{f}"><prob_precipitacion periodo="00-24">0</prob_precipitacion>'
        f'<temperatura><maxima>{mx}</maxima><minima>{mn}</minima><dato hora="06">{mn}</dato></temperatura>'
        f'<sens_termica><maxima>{mx - 1}</maxima><minima>{mn - 3}</minima></sens_termica></dia>'
        for f, (mx, mn) in dias.items())
    return (f'<?xml version="1.0" encoding="ISO-8859-15"?><root><nombre>Murcia</nombre><prediccion>{cuerpo}'
            '</prediccion></root>').encode("iso-8859-15")


class Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def base_open_meteo():
    horas = {date(2026, 12, 14): {h: {"temp": 4.0 + h / 3} for h in range(24)},
             date(2026, 12, 15): {h: {"temp": 3.0 + h / 3} for h in range(24)}}
    dias = [{"fecha": date(2026, 12, 14), "max": 15, "min": 3},
            {"fecha": date(2026, 12, 15), "max": 14, "min": 2},
            {"fecha": date(2026, 12, 16), "max": 16, "min": 4}]
    return horas, dias


class TestAemet(unittest.TestCase):
    def setUp(self):
        self.horaria = xml_horaria({"2026-12-14": {h: 8 + max(0, h - 8) for h in range(2, 24)},
                                    "2026-12-15": {h: 7 for h in range(24)}})
        self.diaria = xml_diaria({"2026-12-14": (19, 8), "2026-12-15": (19, 5)})

    def abrir(self, req, timeout=30):
        return Respuesta(self.horaria if "municipios_h" in req.full_url else self.diaria)

    def test_sustituye_lo_que_da_aemet(self):
        horas, dias = base_open_meteo()
        with mock.patch("urllib.request.urlopen", side_effect=self.abrir):
            linea = datos.temperaturas_aemet(horas, dias, ahora=datetime(2026, 12, 14, 8, 50, tzinfo=TZ))
        hoy = date(2026, 12, 14)
        self.assertEqual(horas[hoy][8]["temp"], 8)          # AEMET
        self.assertEqual(horas[hoy][16]["temp"], 16)
        # AEMET no da las 0 y la 1: Open-Meteo corregido con la diferencia de las 2 (8 − 4,67)
        self.assertAlmostEqual(horas[hoy][0]["temp"], 4.0 + 8 - (4.0 + 2 / 3))
        self.assertAlmostEqual(horas[hoy][1]["temp"], 4.0 + 1 / 3 + 8 - (4.0 + 2 / 3))
        self.assertEqual((dias[0]["max"], dias[0]["min"]), (19, 8))
        self.assertEqual((dias[1]["max"], dias[1]["min"]), (19, 5))
        self.assertEqual((dias[2]["max"], dias[2]["min"]), (16, 4))  # sin AEMET: Open-Meteo
        self.assertIn("AEMET 8.0°", linea)
        self.assertIn("Open-Meteo 6.7°", linea)

    def test_sin_diaria_usa_la_horaria(self):
        horas, dias = base_open_meteo()

        def abrir(req, timeout=30):
            if "municipios_h" in req.full_url:
                return Respuesta(self.horaria)
            raise OSError("HTTP 500")
        with mock.patch("urllib.request.urlopen", side_effect=abrir):
            datos.temperaturas_aemet(horas, dias, ahora=datetime(2026, 12, 14, 8, 50, tzinfo=TZ))
        self.assertEqual((dias[0]["max"], dias[0]["min"]), (23, 8))   # 22 horas de AEMET
        self.assertEqual((dias[1]["max"], dias[1]["min"]), (7, 7))

    def test_si_falla_no_toca_nada(self):
        horas, dias = base_open_meteo()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")):
            with self.assertRaises(OSError):
                datos.temperaturas_aemet(horas, dias)
        self.assertEqual(base_open_meteo(), (horas, dias))


if __name__ == "__main__":
    unittest.main()
