"""Achica las fotos grandes de perfiles/fotos y perfiles/fotos_torneos, en su misma carpeta.

El tamaño se limita por resolución (config.py). Antes de reemplazar una foto se copia el original
a perfiles/fotos_originales/. Usa Pillow; si no está instalado, no cambia nada y avisa.
"""
from __future__ import annotations

import io
import os
import shutil
from pathlib import Path

from . import config as c
from .motor import Registro
from .perfiles import AVISO_FOTO, EXTENSIONES

try:
    from PIL import Image, ImageCms, ImageOps
except ImportError:
    Image = None

MEJORA = 0.9                    # sin cambiar de resolución, solo se reemplaza si ahorra al menos 10 %


def _reducir(ruta: Path, lado: int) -> tuple[bytes, str] | None:
    """La foto achicada y su extensión, o None si no hace falta."""
    peso = ruta.stat().st_size
    with Image.open(ruta) as im:
        if im.format not in ("JPEG", "MPO", "PNG"):
            return None
        grande = max(im.size) > lado
        if not grande and peso <= AVISO_FOTO:
            return None
        perfil, png = im.info.get("icc_profile"), im.format == "PNG"
        transparente = png and "A" in im.convert("RGBA" if "transparency" in im.info else im.mode).getbands()
        im = ImageOps.exif_transpose(im).convert("RGBA" if transparente else "RGB")
        if perfil and not transparente:
            try:                # los celulares usan otro espacio de color: se pasa a sRGB
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(perfil)),
                                               ImageCms.createProfile("sRGB"))
            except (ImageCms.PyCMSError, OSError):
                pass
        im.thumbnail((lado, lado), Image.Resampling.LANCZOS)
        im.info.clear()         # sin ubicación GPS ni datos de la cámara
        salida = io.BytesIO()
        if transparente or (png and ruta.with_suffix(".jpg").exists()):
            im.save(salida, "PNG", optimize=True)
            extension = ruta.suffix
        else:
            im.save(salida, "JPEG", quality=c.CALIDAD_FOTO, optimize=True, progressive=True)
            extension = ".jpg" if png else ruta.suffix
    datos = salida.getvalue()
    return (datos, extension) if len(datos) < peso * (1 if grande else MEJORA) else None


def _respaldar(ruta: Path, destino: Path) -> None:
    """Copia el original sin pisar otro distinto que tenga el mismo nombre."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    libre, n, datos = destino, 1, ruta.read_bytes()
    while libre.exists():
        if libre.stat().st_size == len(datos) and libre.read_bytes() == datos:
            return
        n += 1
        libre = destino.with_name(f"{destino.stem} ({n}){destino.suffix}")
    shutil.copy2(ruta, libre)
    if libre.stat().st_size != len(datos):
        libre.unlink()
        raise OSError("no se pudo guardar la copia del original")


def fotos(carpeta: Path, reg: Registro) -> str:
    """Achica lo que haga falta. Devuelve un resumen para mostrar, o vacío si no hubo cambios."""
    base, hechas, antes, despues, sin_pillow = carpeta / "perfiles", 0, 0, 0, 0
    for nombre, lado in (("fotos", c.LADO_FOTO_JUGADOR), ("fotos_torneos", c.LADO_FOTO_TORNEO)):
        rutas = [x for x in sorted((base / nombre).rglob("*")) if x.is_file()
                 and x.suffix.lower() in EXTENSIONES and not x.name.startswith(".")]
        if Image is None:
            sin_pillow += sum(x.stat().st_size > AVISO_FOTO for x in rutas)
            continue
        for ruta in rutas:
            relativa = ruta.relative_to(base)
            temporal = ruta.with_name(f".{ruta.stem}.tmp")
            try:
                peso = ruta.stat().st_size
                if not (nueva := _reducir(ruta, lado)):
                    continue
                temporal.write_bytes(nueva[0])
                if c.GUARDAR_ORIGINALES:
                    _respaldar(ruta, base / "fotos_originales" / relativa)
                final = ruta.with_suffix(nueva[1])
                os.replace(temporal, final)
                if final != ruta:
                    ruta.unlink()
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
                temporal.unlink(missing_ok=True)
                reg.avisos.append(f"FOTOS: {relativa.as_posix()}: no se pudo achicar ({e})")
                continue
            hechas, antes, despues = hechas + 1, antes + peso, despues + len(nueva[0])
    if sin_pillow:
        reg.avisos.append(f"FOTOS: hay {sin_pillow} de más de 1 MB sin achicar. Instala Pillow una vez con: "
                          "python -m pip install pillow")
    if not hechas:
        return ""
    copia = " Originales en perfiles/fotos_originales/." if c.GUARDAR_ORIGINALES else ""
    return f"Fotos achicadas: {hechas} ({antes / 1e6:.1f} MB -> {despues / 1e6:.1f} MB).{copia}"
