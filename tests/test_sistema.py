"""El sistema completo, desde los archivos hasta la página."""
import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from main import main

RAIZ = Path(__file__).resolve().parent.parent
CAB = "torneo;fecha;blancas;negras;handicap;ganador;rango_blancas;rango_negras\n"


class Sistema(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.escribir("pais.json", json.dumps({
            "codigo": "PE", "pais": "Perú", "gentilicio_plural": "peruanos",
            "liga_equipos": {"prefijo": "PGLATC", "nombre": "Liga Pandanet"},
            "otros_torneos": [{"id": "kpmc", "nombre": "KPMC", "contiene": ["kpmc"]}]}))

    def escribir(self, ruta, texto):
        (self.dir / ruta).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / ruta).write_text(texto, encoding="utf-8")

    def correr(self, *args, codigo=0):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
            obtenido = main(["--carpeta", str(self.dir), *args])
        self.assertEqual(obtenido, codigo, salida.getvalue())
        return salida.getvalue()

    def datos(self):
        html = (self.dir / "publicar/index.html").read_text(encoding="utf-8")
        return json.loads(re.search(r"^const D = (.*);$", html, re.M)[1])

    def ratings(self):
        return {j["nombre"]: j["pasos"][-1]["despues"] for j in self.datos()["jugadores"]}

    def test_sin_torneos(self):
        self.assertIn("Todavía no hay torneos", self.correr("actualizar"))
        self.assertIn("<title>Ranking de Go de Perú</title>",
                      (self.dir / "publicar/index.html").read_text(encoding="utf-8"))

    def test_el_orden_de_carga_no_importa(self):
        a = CAB + "Uno;2025-01-10;Ana Paz;Luis Rey;0;B;1k;3k\n"
        b = CAB + "Dos;2025-02-10;Ana Paz;Eva Sol;0;N;1k;2k\n"
        self.escribir("torneos/z.csv", a)
        self.correr("actualizar")
        solo_uno = self.ratings()
        self.escribir("torneos/a.csv", b)
        self.correr("actualizar")
        juntos = self.ratings()
        (self.dir / "torneos/a.csv").unlink()
        (self.dir / "torneos/z.csv").unlink()
        self.escribir("torneos/todo.csv", b + a.split("\n", 1)[1])
        self.correr("actualizar")
        self.assertEqual(self.ratings(), juntos)
        self.assertEqual(self.ratings()["Luis Rey"], solo_uno["Luis Rey"])

    def test_errores_detienen_y_dicen_la_linea(self):
        self.escribir("torneos/a.csv", CAB + "Uno;2025-13-10;Ana Paz;Luis Rey;0;B;;\nUno;2025-01-10;Ana Paz;Luis Rey;0;X;;\n")
        texto = self.correr("actualizar", codigo=1)
        self.assertIn("línea 2", texto)
        self.assertIn("línea 3", texto)
        self.assertFalse((self.dir / "publicar").exists())

    def test_ajustes_paises_y_distintos(self):
        self.escribir("torneos/a.csv", CAB + "Uno;2025-01-10;Ana Paz;Ana Pas;0;B;5k;5k\nDos;2025-03-10;Ana Paz;Ana Pas;0;B;5k;5k\n")
        self.assertIn("POSIBLE DUPLICADO", self.correr("revisar"))
        self.escribir("distintos.csv", "jugador;otro\nana pas;Ana Paz\n")
        self.assertNotIn("POSIBLE DUPLICADO", self.correr("revisar"))
        self.escribir("paises.csv", "jugador;pais\nAna Pas;CL\n")
        self.escribir("ajustes.csv", "jugador;rango;fecha;motivo\nAna Paz;1k;;\nAna Pas;1d;2025-02-01;Subió\n")
        self.correr("actualizar")
        d = {j["nombre"]: j for j in self.datos()["jugadores"]}
        self.assertEqual((d["Ana Pas"]["pais"], d["Ana Paz"]["pais"]), ("CL", "PE"))
        self.assertEqual(d["Ana Paz"]["pasos"][0]["antes"], 2000)
        self.assertEqual(next(p for p in d["Ana Pas"]["pasos"] if p["ajuste"])["despues"], 2100)
        self.escribir("ajustes.csv", "jugador;rango;fecha;motivo\nNadie;1k;;\n")
        self.assertIn("ajustes.csv, línea 2", self.correr("revisar", codigo=1))

    def test_que_cuenta(self):
        self.escribir("torneos/a.csv", CAB + "20th KPMC;2025-01-10;Ana Paz;Luis Rey;0;B;1k;1k\n"
                      "Clasificatorio KPMC;2025-02-10;Ana Paz;Luis Rey;0;B;1k;1k\n"
                      "Copa Vecina;2025-03-10;Ana Paz;Luis Rey;0;B;1k;1k\n"
                      "PGLATC 2025: Perú vs Chile;2025-04-10;Ana Paz;Juan Mar;0;B;1k;1k\n")
        self.escribir("perfiles/torneos.csv", "torneo;fecha;tipo\nCopa Vecina;2025-03-10;Internacional\n")
        self.escribir("resultados_internacionales/k.csv", "torneo;fecha;posicion;jugador;pais\n19th KPMC;2024-01-10;30;Ana Paz;PE\n")
        texto = self.correr("actualizar")
        self.assertEqual(texto.count("NO CUENTA"), 2)
        d = self.datos()
        self.assertEqual({t["nombre"] for t in d["torneos"]}, {"Clasificatorio KPMC", "PGLATC 2025: Perú vs Chile"})
        self.assertEqual(d["torneos"][0]["liga"], "PGLATC 2025")
        self.assertEqual([t["clase"] for t in d["internacionales"]], ["kpmc"])

    def test_renombrar(self):
        self.escribir("torneos/a.csv", CAB + "Uno;2025-01-10;Ana Paz;Luis Rey;0;B;1k;3k\n")
        self.escribir("paises.csv", "jugador;pais\nLuis Rey;CL\n")
        self.correr("renombrar", "luis rey", "Ana Paz", codigo=1)
        self.correr("renombrar", "luis rey", "Luis Reyes")
        self.assertIn("Luis Reyes", (self.dir / "paises.csv").read_text(encoding="utf-8-sig"))
        self.assertIn("Luis Reyes", self.correr("ranking"))
        self.assertIn("Luis Reyes", self.correr("jugador", "reyes"))

    def test_privacidad_y_archivos_ajenos(self):
        self.escribir("pais.json", json.dumps({"codigo": "PE", "pais": "Perú", "patron_privado": r"\b\d{8}\b"}))
        self.escribir("torneos/a.csv", CAB + "Uno;2025-01-10;Ana Paz 12345678;Luis Rey;0;B;1k;3k\n")
        self.assertIn("no se publicó nada", self.correr("actualizar", codigo=1))
        self.escribir("torneos/a.csv", CAB + "Uno;2025-01-10;</script>Ana;Luis Rey;0;B;1k;3k\n")
        self.correr("actualizar")
        self.assertNotIn("</script>Ana", (self.dir / "publicar/index.html").read_text(encoding="utf-8"))
        self.escribir("publicar/privado.txt", "x")
        self.assertIn("privado.txt", self.correr("actualizar", codigo=1))

    def test_margen(self):
        muchas = "".join(f"T{i};2025-{i:02d}-10;Ana Paz;Luis Rey;0;{'BN'[i % 2]};1k;1k\n" for i in range(1, 13))
        self.escribir("torneos/a.csv", CAB + muchas + "T13;2025-12-20;Ana Paz;Eva Sol;0;B;1k;1k\n")
        self.correr("actualizar")
        margen = lambda: {x["nombre"]: x["margen"] for x in self.datos()["jugadores"]}
        antes = margen()
        self.assertLess(antes["Ana Paz"], antes["Eva Sol"])
        self.escribir("torneos/b.csv", CAB + "T14;2027-12-20;Eva Sol;Luis Rey;0;B;1k;1k\n")
        self.correr("actualizar")
        self.assertGreater(margen()["Ana Paz"], antes["Ana Paz"])
        filas = [x.split(";") for x in (self.dir / "publicar/ranking.csv").read_text(encoding="utf-8-sig").splitlines()]
        self.assertEqual(filas[0][-2:], ["incertidumbre", "provisional"])
        self.assertEqual({x[2]: x[-1] for x in filas[1:]}, {"Ana Paz": "no", "Luis Rey": "no", "Eva Sol": "si"})

    def test_jugadoras(self):
        self.escribir("torneos/a.csv", CAB + "T;2025-01-10;Ana Paz;Luis Rey;0;B;1k;1k\n")
        self.escribir("jugadoras.csv", "jugador\nana paz\nNadie Aquí\n")
        self.assertIn("'Nadie Aquí' no está registrada", self.correr("actualizar"))
        self.assertEqual({j["nombre"]: j["mujer"] for j in self.datos()["jugadores"]}, {"Ana Paz": True, "Luis Rey": False})

    def test_compartir(self):
        pagina = lambda: (self.dir / "publicar/index.html").read_text(encoding="utf-8")
        self.correr("actualizar")
        self.assertNotIn("og:image", pagina())
        self.assertNotIn('rel="icon"', pagina())
        self.assertNotIn("{{", pagina().split("const D =")[0])
        datos = json.loads((self.dir / "pais.json").read_text(encoding="utf-8"))
        self.escribir("pais.json", json.dumps({**datos, "direccion": "https://x.github.io/r"}))
        for x in ("compartir.png", "icono.png", "logo.png"):
            (self.dir / x).write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (1200).to_bytes(4, "big") + (630).to_bytes(4, "big"))
        self.correr("actualizar")
        self.assertIn('property="og:image:width" content="1200"', pagina())
        self.assertIn('content="https://x.github.io/r/compartir.png?v=', pagina())
        self.assertIn('<strong><img src="logo.png?v=', pagina())
        self.assertIn('rel="icon" type="image/png" href="icono.png?v=', pagina())
        self.assertTrue((self.dir / "publicar/compartir.png").exists() and (self.dir / "publicar/icono.png").exists())

    def test_pais_json(self):
        for malo in ("{", '{"codigo": "PER"}', '{"codig": "PE"}', '{"meses_activo": "24"}', '{"otros_torneos": [{"id": "info", "nombre": "x", "contiene": ["x"]}]}'):
            self.escribir("pais.json", malo)
            self.assertIn("pais.json", self.correr("revisar", codigo=1))

    def test_iniciar(self):
        (self.dir / "pais.json").unlink()
        with mock.patch("builtins.input", side_effect=["per", "ec", "Ecuador", "ecuatorianos", "", "2027", ""]):
            self.correr("iniciar")
        d = json.loads((self.dir / "pais.json").read_text(encoding="utf-8"))
        self.assertEqual((d["codigo"], d["pais"], d["autor_desde"]), ("EC", "Ecuador", "2027"))

    def test_ejemplo(self):
        for x in ("torneos", "ligas", "resultados", "perfiles", "torneos_9x9", "resultados_9x9"):
            shutil.copytree(RAIZ / "ejemplo" / x, self.dir / x)
        for x in (RAIZ / "ejemplo").glob("*.*"):
            shutil.copy(x, self.dir)
        self.assertNotIn("  * ", self.correr("actualizar"))
        d = self.datos()
        self.assertEqual((len(d["torneos"]), len(d["torneos9x9"])), (9, 1))
        self.assertTrue(all(f.get("oficial") for t in d["torneos"] if not t["liga"] for f in t["filas"]))


if __name__ == "__main__":
    unittest.main()
