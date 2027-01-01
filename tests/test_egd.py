"""Torneos en el formato de la European Go Database (.h9)."""
import contextlib
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

from main import main
from ranking import egd
from ranking.models import ErrorRanking, Torneo
from ranking.motor import Registro

CAB = "; EV[Copa Norte]\n; PC[CL, Santiago]\n; DT[2027-03-13,2027-03-14]\n"
TABLA = """; Pl Name                            Rk Co Club  NBW  SOSSOSOS
   1 Rojas Ana                       1D CL  TGN    2    1    5 0       4+       2+
   2 Soto Luis                       3K AR  TGN    1    3    5 0       3+       1-
     Perez_Lagos Eva Maria           5K CL  IND    1    1    3 0       2-       4+
   4 Mora Juan                      12K CL  IND    0    3    3 0       1-       3-
"""


class Egd(unittest.TestCase):
    def leer(self, texto, nombre="x.h9", **k):
        return egd.leer(texto, nombre, ["Ana Rojas", "Luís Soto"], **k)

    def falla(self, texto, parte, **k):
        with self.assertRaises(ErrorRanking) as e:
            self.leer(texto, **k)
        self.assertIn(parte, str(e.exception))

    def test_formato_de_opengotha(self):
        a = self.leer(CAB + TABLA)
        self.assertEqual((a.nombre, a.fecha, a.ciudad, a.pais), ("Copa Norte", date(2027, 3, 13), "Santiago", "CL"))
        self.assertEqual([f.nombre for f in a.filas], ["Ana Rojas", "Luís Soto", "Eva Maria Perez Lagos", "Juan Mora"])
        self.assertEqual([f.posicion for f in a.filas], [1, 2, 2, 4])
        self.assertEqual(egd.partidas(a)[0][2:], ["Ana Rojas", "Juan Mora", 0, "B", "1d", "12k"])
        self.assertEqual(len(egd.partidas(a)), 4)
        self.assertEqual(egd.posiciones(a)[1][4:], ["AR", "1", "", "3", "5", "3+ 1-"])
        self.assertEqual(a.avisos, [])
        a = self.leer(CAB + TABLA.replace("Perez_Lagos Eva Maria", "Perez Lagos Eva      "))
        self.assertIn("NOMBRE POR REVISAR", a.avisos[0])

    def test_titulos_de_las_columnas(self):
        igual = egd.posiciones(self.leer(CAB + TABLA))
        otro = self.leer(CAB + TABLA.replace("Pl Name  ", "Pl Nombre"))
        self.assertEqual((egd.posiciones(otro), otro.avisos), (igual, []))
        self.assertIn("DESEMPATES", self.leer(CAB + TABLA.split("\n", 1)[1]).avisos[0])

    def test_colores_handicap_byes_y_ausencias(self):
        a = self.leer(CAB + "1 Rojas Ana 1d CL TGN 2 2+/w4 0+ 3+!\n2 Soto Luis 4k CL TGN 1 1-/b4 3= 0-\n3 Mora Juan 3k CL TGN 0 0- 2= 1-!\n")
        self.assertEqual([x[2:6] for x in egd.partidas(a)], [["Ana Rojas", "Luís Soto", 4, "B"], ["Luís Soto", "Juan Mora", 0, "E"]])
        self.assertEqual(egd.posiciones(a)[0][-1], "2+ 0+ 3+!")

    def test_handicap_segun_la_extension(self):
        filas = "1 Rojas Ana 1d CL TGN 2+\n2 Soto Luis 4k CL TGN 1-\n"
        self.assertEqual(egd.partidas(self.leer(CAB + filas, "x.h2"))[0][4], 2)
        self.assertEqual(egd.partidas(self.leer(CAB + "; HA[h9]\n" + filas, "x.h2"))[0][4], 0)

    def test_errores(self):
        self.falla(CAB + TABLA.replace("3+       1-", "3+       1+"), "los resultados no calzan")
        self.falla(CAB + TABLA.replace("2-       4+", "4-       4+"), "solo aparece en la línea")
        self.falla(CAB + TABLA.replace("1-       3-", "1-       9-"), "no hay un jugador N.º 9")
        self.falla(CAB + TABLA.replace("1-       3-", "1-"), "tiene 1 rondas")
        self.falla(CAB + "hola\n" + TABLA, "línea 4")
        self.falla(TABLA, "falta el nombre")
        self.falla("; EV[Copa]\n" + TABLA, "falta la fecha")
        self.falla(CAB + "1 Rojas Ana 1d CL TGN 1+\n", "solo aparece")
        a = egd.leer(TABLA, "x.h9", nombre="Otra", fecha=date(2027, 1, 1))
        self.assertEqual((a.nombre, a.fecha), ("Otra", date(2027, 1, 1)))

    def test_rondas_reconstruidas(self):
        # Todos contra todos de 8: caben en 7 rondas, y un reparto apurado usa más
        pares = [(i, j) for i in range(8) for j in range(i + 1, 8)]
        for orden in (pares, pares[::-1], sorted(pares, key=lambda p: (p[1] * 5 % 7, p[0]))):
            filas = egd._repartir([(a, b, "+") for a, b in orden], 8)
            self.assertEqual({len(f) for f in filas}, {7})
            self.assertEqual(sorted((i, r.rival) for i, f in enumerate(filas) for r in f if r.resultado == "+"), pares)
        a = self.leer("; Rondas reconstruidas\n" + CAB + TABLA)
        self.assertEqual(egd.posiciones(a)[0][2:], [1, "Ana Rojas", "CL", "", "", "", "", ""])
        self.assertEqual(len(egd.partidas(a)), 4)

    def test_ida_y_vuelta(self):
        a = self.leer(CAB + "1 Rojas Ana 1d CL TGN 2 2+/w4 0+\n2 Soto Luis 4k AR TGN 1 1-/b4 3+/b0\n3 Mora Juan 3k CL TGN 0 0- 2-/w0\n")
        from ranking.models import FilaPartida, TorneoLeido
        reg = Registro()
        reg.incorporar([TorneoLeido(a.nombre, a.fecha, "x", [FilaPartida("", *x[2:]) for x in egd.partidas(a)])])
        torneo = reg.torneos[0]
        self.assertIsInstance(torneo, Torneo)
        texto, avisos = egd.escribir(reg, torneo, "Santiago")
        self.assertIn("RONDAS", avisos[0])
        b = egd.leer(texto, "y.h9", [j.nombre for j in reg.jugadores.values()])
        self.assertEqual(sorted(egd.partidas(b)), sorted(egd.partidas(a)))
        self.assertTrue(texto.isascii())


class Flujo(unittest.TestCase):
    def correr(self, *args):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
            codigo = main(["--carpeta", str(self.dir), *map(str, args)])
        return codigo, salida.getvalue()

    def test_subir_y_exportar(self):
        with tempfile.TemporaryDirectory() as d:
            self.dir = Path(d)
            (self.dir / "torneos").mkdir()
            (self.dir / "pais.json").write_text('{"codigo": "CL", "pais": "Chile"}', encoding="utf-8")
            (self.dir / "torneos/a.csv").write_text("torneo;fecha;blancas;negras;handicap;ganador\n"
                                                    "Uno;2027-01-10;Ana Rójas;Juan Mora;0;B\n", encoding="utf-8")
            archivo = self.dir / "torneos/copa.h9"
            archivo.write_text(CAB + TABLA, encoding="utf-8")
            codigo, texto = self.correr("actualizar")
            self.assertEqual(codigo, 0, texto)
            pagina = (self.dir / "publicar/index.html").read_text(encoding="utf-8")
            self.assertIn("Ana Rójas", pagina)
            self.assertNotIn("Ana Rojas", pagina)
            self.assertIn('"sosos"', pagina)
            self.assertIn(";Santiago;2;", (self.dir / "perfiles/torneos.csv").read_text(encoding="utf-8-sig"))
            self.assertEqual(self.correr("exportar", "copa")[0], 0)
            texto = (self.dir / "reportes/egd/2027-03-13_copa-norte.h9").read_text(encoding="utf-8")
            self.assertRegex(texto, r"   1 Rojas Ana +1d CL xxx +2 +1 +5 +4\+ +2\+")
            self.assertRegex(texto, r"Soto Luis +3k AR")
            self.assertEqual(self.correr("renombrar", "Eva Maria Perez Lagos", "Eva Pérez Lagos")[0], 0)
            self.assertIn("Eva Pérez Lagos", self.correr("ranking")[1])
            (self.dir / "torneos/otra.h9").write_text(archivo.read_text(encoding="utf-8").replace("2027-03-13", "2027-04-13"), encoding="utf-8")
            codigo, texto = self.correr("revisar")
            self.assertEqual(codigo, 1)
            self.assertIn("mismas partidas", texto)
            (self.dir / "torneos/otra.h9").write_text(CAB + TABLA.replace("4+       2+", "4+       2-"), encoding="utf-8")
            codigo, texto = self.correr("revisar")
            self.assertEqual(codigo, 1)
            self.assertIn("otra.h9", texto)

    def test_jugado_en_otro_pais(self):
        with tempfile.TemporaryDirectory() as d:
            self.dir = Path(d)
            (self.dir / "torneos").mkdir()
            (self.dir / "pais.json").write_text('{"codigo": "PE", "pais": "Perú"}', encoding="utf-8")
            (self.dir / "torneos/copa.h9").write_text(CAB + TABLA, encoding="utf-8")
            self.assertIn("NO CUENTA", self.correr("actualizar")[1])
            (self.dir / "pais.json").write_text('{"codigo": "PE", "pais": "Perú", "internacionales_admitidos": ["copa norte"]}', encoding="utf-8")
            self.assertNotIn("NO CUENTA", self.correr("actualizar")[1])
            self.assertIn("Internacional", (self.dir / "perfiles/torneos.csv").read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
