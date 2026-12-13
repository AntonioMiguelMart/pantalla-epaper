import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "generador"))
import mapa  # noqa: E402


def dibujar(**cambios):
    datos = mapa.ejemplo_mapa()
    for info in datos["lugares"].values():
        info.update(cambios)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        img = mapa.dibujar_mapa(datos)
    return img, err.getvalue()


class TestMapa(unittest.TestCase):
    def test_estan_las_cuatro_provincias(self):
        self.assertEqual(set(mapa.PROVINCIAS), {"Murcia", "Almería", "Alicante", "Albacete"})
        for nombre, *_ in mapa.LUGARES:
            self.assertIn(nombre, mapa.ejemplo_mapa()["lugares"])

    def test_caben_todas_las_etiquetas(self):
        for caso in ({}, {"max": 38, "min": 25, "viento": 45}, {"max": 14, "min": -3, "viento": 55}):
            img, err = dibujar(**caso)
            self.assertEqual(img.size, (800, 480))
            self.assertNotIn("no cabe", err, caso)

    def test_si_no_caben_se_quitan_las_menos_importantes(self):
        img, err = dibujar(max=38, min=-10, viento=100)
        quitadas = [l.rsplit(" ", 1)[-1] for l in err.splitlines()]
        self.assertLessEqual(len(quitadas), 3)
        for imprescindible in ("Murcia", "Alicante", "Almería", "Albacete", "Cartagena", "Mazarrón"):
            self.assertNotIn(imprescindible, quitadas)

    def test_sin_direccion_del_viento(self):
        img, err = dibujar(viento_dir=None)
        self.assertEqual(err, "")

    def test_con_avisos_y_sin_ellos(self):
        tres = [{"nivel": n, "fenomeno": "Vientos", "zonas": ["Litoral sur de Alicante"], "horario": "todo el día"}
                for n in ("rojo", "naranja", "amarillo", "amarillo")]
        for lista in (None, [], tres):
            datos = mapa.ejemplo_mapa()
            datos["avisos"] = lista
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                mapa.dibujar_mapa(datos)
            self.assertNotIn("no cabe", err.getvalue())

    def test_etiquetas_sin_solapes(self):
        medidas = [(n, *mapa.xy(lat, lon), 110, 44, lado) for n, lat, lon, lado in mapa.LUGARES]
        cajas = mapa.colocar_etiquetas(medidas, [mapa.CAJA_TITULO])
        lista = list(cajas.values()) + [mapa.CAJA_TITULO]
        for i, a in enumerate(lista):
            for b in lista[i + 1:]:
                self.assertFalse(mapa._cruza(a, b, 0))


if __name__ == "__main__":
    unittest.main()
