import io
import os
import sys
import tarfile
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "generador"))
import avisos  # noqa: E402
from datos import TZ  # noqa: E402


def cap(ident, nivel, fen, param, onset, expires, zona="733003", refs=""):
    """Mensaje CAP con la estructura del Plan Meteoalerta de AEMET."""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
  <identifier>{ident}</identifier><sender>http://www.aemet.es</sender>
  <sent>2026-12-13T10:00:00+01:00</sent><status>Actual</status><msgType>{'Update' if refs else 'Alert'}</msgType>
  <scope>Public</scope>{f'<references>{refs}</references>' if refs else ''}
  <info>
    <language>es-ES</language><category>Met</category>
    <event>Aviso de {fen.lower()} de nivel {nivel}</event>
    <eventCode><valueName>AEMET-Meteoalerta fenomeno</valueName><value>VI;{fen}</value></eventCode>
    <onset>{onset}</onset><expires>{expires}</expires>
    <parameter><valueName>AEMET-Meteoalerta nivel</valueName><value>{nivel}</value></parameter>
    <parameter><valueName>AEMET-Meteoalerta parametro</valueName><value>{param}</value></parameter>
    <area><areaDesc>Vega del Segura</areaDesc>
      <geocode><valueName>AEMET-Meteoalerta zona</valueName><value>{zona}</value></geocode></area>
  </info>
  <info>
    <language>en-GB</language><category>Met</category><event>Moderate wind warning</event>
    <onset>{onset}</onset><expires>{expires}</expires>
    <parameter><valueName>AEMET-Meteoalerta nivel</valueName><value>{nivel}</value></parameter>
  </info>
</alert>""".encode()


def tar(*mensajes):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for k, m in enumerate(mensajes):
            info = tarfile.TarInfo(f"aviso{k}.xml")
            info.size = len(m)
            t.addfile(info, io.BytesIO(m))
    return buf.getvalue()


RSS = b"""<?xml version="1.0"?><rss><channel><title>AEMET</title>
<item><title>Estado completo de avisos para Vega del Segura</title>
<link>https://www.aemet.es/x/Z_CAP_C_LEMM_1_AFAZ733003.tar.gz</link></item></channel></rss>"""


class TestAvisos(unittest.TestCase):
    def descargar(self, *mensajes):
        def falso(url, timeout=30):
            return RSS if url.endswith(".xml") else tar(*mensajes)
        with mock.patch.object(avisos, "_get", side_effect=falso):
            return avisos.avisos_zona()

    def test_aviso_amarillo_viento(self):
        lista = self.descargar(cap("a1", "amarillo", "Vientos", "RM;Rachas máximas;70 km/h",
                                   "2026-12-13T12:00:00+01:00", "2026-12-13T20:00:00+01:00"))
        r = avisos.aviso_para(lista, datetime(2026, 12, 13, 10, tzinfo=TZ), datetime(2026, 12, 14, tzinfo=TZ))
        self.assertEqual(r, {"nivel": "amarillo", "texto": "Vientos · Rachas máximas 70 km/h · de 12:00 a 20:00"})

    def test_sin_aviso_fuera_de_hora_y_verde(self):
        lista = self.descargar(cap("a1", "amarillo", "Vientos", "RM;Rachas máximas;70 km/h",
                                   "2026-12-13T12:00:00+01:00", "2026-12-13T20:00:00+01:00"),
                               cap("a2", "verde", "Lluvias", "PR;Precipitación;0 mm",
                                   "2026-12-13T00:00:00+01:00", "2026-12-14T00:00:00+01:00"))
        r = avisos.aviso_para(lista, datetime(2026, 12, 13, 21, tzinfo=TZ), datetime(2026, 12, 14, tzinfo=TZ))
        self.assertIsNone(r)

    def test_actualizacion_y_varios(self):
        lista = self.descargar(
            cap("a1", "amarillo", "Tormentas", "TO;Tormentas;", "2026-12-14T06:00:00+01:00", "2026-12-14T12:00:00+01:00"),
            cap("a2", "naranja", "Tormentas", "TO;Tormentas;", "2026-12-14T06:00:00+01:00", "2026-12-14T15:00:00+01:00",
                refs="http://www.aemet.es,a1,2026-12-13T08:00:00+01:00"),
            cap("a3", "amarillo", "Lluvias", "PR;Precipitación acumulada en una hora;20 mm",
                "2026-12-14T10:00:00+01:00", "2026-12-15T02:00:00+01:00"))
        self.assertEqual({a["id"] for a in lista}, {"a2", "a3"})
        r = avisos.aviso_para(lista, datetime(2026, 12, 14, tzinfo=TZ), datetime(2026, 12, 15, tzinfo=TZ))
        self.assertEqual(r["nivel"], "naranja")
        self.assertEqual(r["texto"], "Tormentas y lluvias · del lun 06:00 al mar 02:00")

    def test_fallo_de_red(self):
        with mock.patch.object(avisos, "_get", side_effect=OSError("sin red")):
            self.assertEqual(avisos.avisos_zona(), [])

    def test_otra_zona(self):
        lista = self.descargar(cap("a1", "rojo", "Vientos", "RM;Rachas máximas;100 km/h",
                                   "2026-12-13T12:00:00+01:00", "2026-12-13T20:00:00+01:00", zona="733005"))
        self.assertEqual(lista, [])


if __name__ == "__main__":
    unittest.main()


class TestAvisosMapa(unittest.TestCase):
    def test_agrupa_por_nivel_y_fenomeno(self):
        dia = datetime(2026, 12, 14, tzinfo=TZ).date()
        lista = [
            {"nivel": "amarillo", "fenomeno": "Costeros", "zonas": ["Litoral sur de Alicante"],
             "desde": datetime(2026, 12, 13, 18, tzinfo=TZ), "hasta": datetime(2026, 12, 15, 0, tzinfo=TZ)},
            {"nivel": "amarillo", "fenomeno": "Costeros", "zonas": ["Campo de Cartagena y Mazarrón"],
             "desde": datetime(2026, 12, 14, 6, tzinfo=TZ), "hasta": datetime(2026, 12, 14, 18, tzinfo=TZ)},
            {"nivel": "naranja", "fenomeno": "Vientos", "zonas": ["Litoral sur de Alicante"],
             "desde": datetime(2026, 12, 14, 12, tzinfo=TZ), "hasta": datetime(2026, 12, 14, 21, tzinfo=TZ)},
            {"nivel": "amarillo", "fenomeno": "Lluvias", "zonas": ["Marina alta"],  # otro día: fuera
             "desde": datetime(2026, 12, 16, 0, tzinfo=TZ), "hasta": datetime(2026, 12, 16, 12, tzinfo=TZ)},
        ]
        r = avisos.avisos_del_dia(lista, dia)
        self.assertEqual([a["nivel"] for a in r], ["naranja", "amarillo"])
        self.assertEqual(r[0]["horario"], "de 12:00 a 21:00")
        self.assertEqual(r[1]["horario"], "todo el día")
        self.assertEqual(r[1]["zonas"], ["Litoral sur de Alicante", "Campo de Cartagena y Mazarrón"])
        self.assertIsNone(avisos.avisos_del_dia(None, dia))
        self.assertEqual(avisos.avisos_del_dia([], dia), [])

    def test_provincias_con_nombres_de_zona(self):
        def falso(url, timeout=30):
            return RSS if url.endswith(".xml") else tar(
                cap("x1", "amarillo", "Vientos", "VI;Rachas máximas;70 km/h",
                    "2026-12-14T10:00:00+01:00", "2026-12-14T20:00:00+01:00"))
        with mock.patch.object(avisos, "_get", side_effect=falso):
            r = avisos.avisos_provincias({"Murcia": "7330", "Albacete": "6802"})
        self.assertEqual(len(r), 1)  # el aviso es de una zona de Murcia: Albacete no lo coge
        self.assertEqual(r[0]["zonas"], ["Vega del Segura"])

    def test_provincias_sin_respuesta(self):
        with mock.patch.object(avisos, "_get", side_effect=OSError("sin red")):
            self.assertIsNone(avisos.avisos_provincias())
