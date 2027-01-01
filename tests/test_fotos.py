"""Carpetas de fotos de cada torneo."""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from ranking import perfiles
from ranking.models import Torneo
from ranking.motor import Registro, id_torneo

FOTO = b"\xff\xd8\xff\xdb\x00\x03%c\xff\xda\x00\x02\x01\xff\xd9"       # JPG mínimo


class Fotos(unittest.TestCase):
    def test_carpetas(self):
        dia, reg = date(2026, 5, 1), Registro()
        reg.torneos = [Torneo(id_torneo(n, f), n, f, []) for n, f in
                       (("Copa A", dia), ("Copa B", dia), ("Otro", date(2026, 6, 1)))]
        a, b, otro = (t.id for t in reg.torneos)
        with tempfile.TemporaryDirectory() as d:
            raiz, base = Path(d), Path(d) / "perfiles" / "fotos_torneos"
            self.assertEqual(perfiles.carpetas_torneos(raiz, reg.torneos), 3)
            self.assertEqual(perfiles.carpetas_torneos(raiz, reg.torneos), 0)
            for ruta, k in ((f"{a}/1.jpg", 1), (f"{a}/Portada.JPG", 2), (f"{a}/copia.jpg", 1),
                            (f"{b}/x.jpg", 3), ("2026-06-01_suelta.jpg", 4), (f"{otro}/z.jpg", 5)):
                (base / ruta).write_bytes(FOTO.replace(b"%c", bytes([k])))
            (base / a / "nota.txt").write_text("x")
            info = {}
            perfiles._fotos_torneos(raiz, reg, info)
            self.assertEqual([len(info[t].fotos) for t in (a, b, otro)], [2, 1, 2])
            self.assertIn(b"\x00\x03\x02", next(iter(info[a].fotos.values())))      # la portada, primero
            self.assertEqual(len(reg.avisos), 1)
            perfiles.guardar_fotos({}, raiz / "fotos", info)
            self.assertEqual(len(list((raiz / "fotos").iterdir())), 5)

    def test_comentario_al_final(self):
        """Algunas fotos de WhatsApp traen un comentario vacío justo antes del final: no están dañadas."""
        foto = FOTO.replace(b"%c", b"1")
        self.assertEqual(perfiles.limpiar(foto[:-2] + b"\xff\xfe\x00\x03\x00\xff\xd9"), (foto, "jpg"))
        for cortada in (foto[:-2], foto[:-2] + b"\xff\xfe"):
            with self.assertRaises(ValueError):
                perfiles.limpiar(cortada)

    def test_foto_bloqueada(self):
        """OneDrive puede impedir la lectura un momento: se reintenta, y si no se puede, solo avisa."""
        reg = Registro()
        reg.torneos = [t] = [Torneo("2026-05-01_copa", "Copa", date(2026, 5, 1), [])]
        with tempfile.TemporaryDirectory() as d:
            foto = Path(d) / "perfiles" / "fotos_torneos" / t.id / "1.jpg"
            foto.parent.mkdir(parents=True)
            foto.write_bytes(FOTO.replace(b"%c", b"1"))
            error, datos = OSError(22, "Invalid argument"), foto.read_bytes()
            with mock.patch.object(perfiles.time, "sleep"):
                for efecto, fotos, avisos in (([error, error, datos], 1, 0), (error, 0, 1)):
                    info, reg.avisos = {}, []
                    with mock.patch.object(Path, "read_bytes", side_effect=efecto):
                        perfiles._fotos_torneos(Path(d), reg, info)
                    self.assertEqual((sum(len(x.fotos) for x in info.values()), len(reg.avisos)), (fotos, avisos))


if __name__ == "__main__":
    unittest.main()
