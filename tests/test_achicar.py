"""Reducción de las fotos en su carpeta de origen."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ranking import achicar
from ranking.motor import Registro


class SinPillow(unittest.TestCase):
    def test_avisa_y_no_cambia_nada(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(achicar, "Image", None):
            foto = Path(d) / "perfiles" / "fotos" / "Ana.jpg"
            foto.parent.mkdir(parents=True)
            foto.write_bytes(b"x" * 1_100_000)
            reg = Registro()
            self.assertEqual(achicar.fotos(Path(d), reg), "")
            self.assertIn("pip install pillow", reg.avisos[0])
            self.assertEqual(foto.stat().st_size, 1_100_000)


@unittest.skipIf(achicar.Image is None, "requiere Pillow")
@mock.patch.multiple(achicar.c, LADO_FOTO_TORNEO=1600, LADO_FOTO_JUGADOR=800)       # los de config.py pueden cambiar
class Achicar(unittest.TestCase):
    def test_achica_respalda_y_no_repite(self):
        Image = achicar.Image
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "perfiles"
            torneo = base / "fotos_torneos" / "2026-01-01_copa"
            torneo.mkdir(parents=True)
            (base / "fotos").mkdir()
            ruido = Image.effect_noise((3000, 2000), 60).convert("RGB")
            exif = Image.Exif()
            exif[0x0112] = 6                                        # girada: al enderezarla queda vertical
            ruido.save(torneo / "DSC.JPG", quality=95, exif=exif)
            ruido.resize((1000, 700)).save(torneo / "chica.jpg", quality=80)
            ruido.save(torneo / "afiche.png")
            ruido.save(base / "fotos" / "Ana.jpg", quality=95)
            (torneo / "rota.jpg").write_bytes(b"no es una foto")
            original, chica = (torneo / "DSC.JPG").read_bytes(), (torneo / "chica.jpg").read_bytes()
            reg = Registro()
            self.assertIn("Fotos achicadas: 3", achicar.fotos(Path(d), reg))
            self.assertEqual(len(reg.avisos), 1)
            tamanos = {}
            for r in (torneo / "DSC.JPG", torneo / "afiche.jpg", base / "fotos" / "Ana.jpg"):
                with Image.open(r) as im:
                    tamanos[r.name] = im.size
                    self.assertFalse(im.getexif())
            self.assertEqual(tamanos, {"DSC.JPG": (1067, 1600), "afiche.jpg": (1600, 1067), "Ana.jpg": (800, 533)})
            self.assertFalse((torneo / "afiche.png").exists())
            self.assertEqual((torneo / "chica.jpg").read_bytes(), chica)
            respaldo = base / "fotos_originales" / "fotos_torneos" / "2026-01-01_copa"
            self.assertEqual((respaldo / "DSC.JPG").read_bytes(), original)
            self.assertEqual(achicar.fotos(Path(d), Registro()), "")        # la segunda vez no hace nada
            self.assertEqual(len(list(respaldo.iterdir())), 2)
            self.assertFalse(list(torneo.glob(".*")))


if __name__ == "__main__":
    unittest.main()
