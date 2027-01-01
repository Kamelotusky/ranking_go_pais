"""Prepara la carpeta publicar/, la única que se muestra en internet."""
from __future__ import annotations

import hashlib
import html as h
import re
import struct
from pathlib import Path

from . import config as c
from . import manuales as m
from .models import ErrorRanking
from .perfiles import Perfil, guardar_fotos
from .storage import escribir

IMAGEN = "compartir.png"        # la que aparece al compartir el enlace (WhatsApp, redes): 1200 x 630 píxeles
ICONO = "icono.png"             # el de la pestaña del navegador: cuadrado, de 192 píxeles o más
LOGO = "logo.png"               # el de la barra de arriba; si falta, se usa el ícono
IMAGENES = (IMAGEN, ICONO, LOGO)
PROPIOS = {*IMAGENES, "index.html", "ranking.csv", "fotos", "manuales", ".nojekyll"}


def leer_imagenes(carpeta: Path) -> dict[str, bytes]:
    """Las imágenes del sitio que existan. Son opcionales."""
    imagenes = {n: (carpeta / n).read_bytes() for n in IMAGENES if (carpeta / n).is_file()}
    for nombre, datos in imagenes.items():
        if not datos.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ErrorRanking(f"{nombre} no es una imagen PNG")
    return imagenes


def url(imagenes: dict[str, bytes], nombre: str) -> str:
    """Si cambia la imagen, cambia su dirección: así el navegador no muestra la anterior."""
    return f"{nombre}?v={hashlib.sha256(imagenes[nombre]).hexdigest()[:8]}"


def logo(imagenes: dict[str, bytes]) -> str:
    """La imagen a la izquierda del nombre, en la barra de arriba."""
    nombre = LOGO if LOGO in imagenes else ICONO
    return f'<img src="{url(imagenes, nombre)}" alt="" width="36" height="36">' if nombre in imagenes else ""


def etiquetas(imagenes: dict[str, bytes]) -> str:
    """Ícono de la pestaña y lo que leen WhatsApp y las redes, que necesitan la dirección completa del sitio."""
    texto = f"Jugadores, torneos y ligas de Go de {c.NOMBRE_PAIS}: rating, resultados y progreso."
    lineas = [f'<meta name="description" content="{h.escape(texto)}">']
    if ICONO in imagenes:
        lineas += [f'<link rel="icon" type="image/png" href="{url(imagenes, ICONO)}">', f'<link rel="apple-touch-icon" href="{url(imagenes, ICONO)}">']
    pares = [("og:type", "website"), ("og:locale", "es"), ("og:title", c.TITULO), ("og:description", texto)]
    if c.DIRECCION:
        pares.append(("og:url", c.DIRECCION))
        if IMAGEN in imagenes:
            ancho, alto = struct.unpack(">II", imagenes[IMAGEN][16:24])
            pares += [("og:image", c.DIRECCION + url(imagenes, IMAGEN)), ("og:image:type", "image/png"), ("og:image:width", str(ancho)),
                      ("og:image:height", str(alto)), ("og:image:alt", c.TITULO)]
            lineas.append('<meta name="twitter:card" content="summary_large_image">')
    return "\n".join(lineas + [f'<meta property="{k}" content="{h.escape(v)}">' for k, v in pares])


def revisar(html: str) -> None:
    """Impide publicar si aparece algo con la forma de 'patron_privado' (por ejemplo, un documento de identidad)."""
    if c.PATRON_PRIVADO and (n := sum(1 for _ in re.finditer(c.PATRON_PRIVADO, html))):
        raise ErrorRanking(f"no se publicó nada: la página contiene {n} texto(s) con la forma de 'patron_privado'. "
                           "Revisa nombres, descripciones y motivos de ajustes")


def preparar(carpeta: Path, html: str, ranking_csv: str, perfiles: dict[str, Perfil], torneos: dict,
             manuales: list[dict], imagenes: dict[str, bytes] | None = None) -> Path:
    destino = carpeta / "publicar"
    if destino.is_dir() and (ajenos := sorted(x.name for x in destino.iterdir() if x.name not in PROPIOS)):
        raise ErrorRanking("la carpeta publicar/ debe contener solo lo que crea este programa; saca de ahí: "
                           + ", ".join(ajenos))
    revisar(html)
    guardar_fotos(perfiles, destino / "fotos", torneos)
    m.guardar(manuales, destino / "manuales")
    escribir(destino / "ranking.csv", ranking_csv, bom=True)
    escribir(destino / ".nojekyll", "")
    for nombre in IMAGENES:
        if datos := (imagenes or {}).get(nombre):
            (destino / nombre).write_bytes(datos)
        else:
            (destino / nombre).unlink(missing_ok=True)
    escribir(destino / "index.html", html)
    return destino / "index.html"
