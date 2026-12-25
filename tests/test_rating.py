import unittest

from ranking import rating as rt


class FormulaEGF(unittest.TestCase):
    def jugar(self, r1, r2, resultado):
        e = rt.esperado_blancas(r1, r2)
        return (rt.redondear(r1 + rt.variacion(r1, resultado, e)),
                rt.redondear(r2 + rt.variacion(r2, 1 - resultado, 1 - e)))

    def test_valores_de_implementacion_independiente(self):
        """Casos publicados en las pruebas de la biblioteca skillratings (Rust)."""
        self.assertEqual(self.jugar(1000, 1300, 1), (1039, 1274))
        self.assertEqual(self.jugar(0, 0, 0), (-39, 50))
        self.assertEqual(self.jugar(0, 0, 0.5), (6, 6))
        self.assertAlmostEqual(rt.esperado_blancas(1000, 1300), 0.2732, 4)
        self.assertAlmostEqual(rt.esperado_blancas(1000, 1300, 1), 0.2395, 4)

    def test_handicap(self):
        self.assertEqual([rt.ventaja_handicap(h) for h in (0, 1, 2, 9)], [0, 50, 150, 850])

    def test_extremos_no_fallan(self):
        self.assertLess(rt.esperado_blancas(2900, 2800, 9), 0.01)

    def test_rangos(self):
        for rango, r in {"30k": -900, "20k": 100, "10k": 1100, "1k": 2000,
                         "1d": 2100, "7d": 2700}.items():
            self.assertEqual(rt.rango_a_rating(rango), r)
            self.assertEqual(rt.rating_a_rango(r), rango)
        self.assertEqual(rt.rango_a_rating("2p"), 2730)
        self.assertEqual(rt.normalizar_rango(" 5 Kyu"), "5k")
        self.assertEqual((rt.rating_a_rango(2049), rt.rating_a_rango(2050)), ("1k", "1d"))
        for malo in ("", "0k", "31k", "10d", "abc"):
            with self.assertRaises(ValueError):
                rt.normalizar_rango(malo)

    def test_reinicio(self):
        self.assertTrue(rt.corresponde_reinicio("8k", 1100, 1150))
        self.assertFalse(rt.corresponde_reinicio("9k", 1100, 1150))
        self.assertFalse(rt.corresponde_reinicio("8k", 1100, 1350))   # nunca baja


if __name__ == "__main__":
    unittest.main()
