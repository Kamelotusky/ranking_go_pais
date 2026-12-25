"""Prepara la carpeta publicar/, la única que se muestra en internet."""
from __future__ import annotations

import re
from pathlib import Path

from . import config as c
from . import manuales as m
from .models import ErrorRanking
from .perfiles import Perfil, guardar_fotos
from .storage import escribir

PROPIOS = {"index.html", "ranking.csv", "fotos", "manuales", ".nojekyll"}


def revisar(html: str) -> None:
    """Impide publicar si aparece algo con la forma de 'patron_privado' (por ejemplo, un documento de identidad)."""
    if c.PATRON_PRIVADO and (n := sum(1 for _ in re.finditer(c.PATRON_PRIVADO, html))):
        raise ErrorRanking(f"no se publicó nada: la página contiene {n} texto(s) con la forma de 'patron_privado'. "
                           "Revisa nombres, descripciones y motivos de ajustes")


def preparar(carpeta: Path, html: str, ranking_csv: str, perfiles: dict[str, Perfil], torneos: dict,
             manuales: list[dict]) -> Path:
    destino = carpeta / "publicar"
    if destino.is_dir() and (ajenos := sorted(x.name for x in destino.iterdir() if x.name not in PROPIOS)):
        raise ErrorRanking("la carpeta publicar/ debe contener solo lo que crea este programa; saca de ahí: "
                           + ", ".join(ajenos))
    revisar(html)
    guardar_fotos(perfiles, destino / "fotos", torneos)
    m.guardar(manuales, destino / "manuales")
    escribir(destino / "ranking.csv", ranking_csv, bom=True)
    escribir(destino / ".nojekyll", "")
    escribir(destino / "index.html", html)
    return destino / "index.html"
