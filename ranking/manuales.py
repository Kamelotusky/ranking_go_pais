"""PDF que se descargan desde la página Info. Se dejan en la carpeta manuales/ y se anotan en pais.json.

Solo se publican los anotados: cualquier otro archivo de la carpeta se ignora.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import config as c
from .motor import Registro, normalizar
from .perfiles import _leer


def _web(archivo: str) -> str:
    """Nombre en la web: sin espacios ni tildes."""
    return re.sub(r"[^a-z0-9]+", "-", normalizar(Path(archivo).stem)).strip("-") + ".pdf"


def cargar(carpeta: Path, reg: Registro) -> list[dict]:
    """Los manuales que existen, con su contenido. Un problema solo genera un aviso."""
    hay = []
    for m in c.MANUALES:
        archivo, web = Path(m["archivo"]).name, _web(m["archivo"])
        ruta = carpeta / "manuales" / archivo
        if not ruta.is_file():
            reg.avisos.append(f"MANUALES: no está {archivo} en la carpeta manuales/")
            continue
        try:
            datos = _leer(ruta)
            if not datos.startswith(b"%PDF"):
                raise ValueError("no es un PDF")
        except ValueError as e:
            reg.avisos.append(f"MANUALES: {archivo}: {e}")
            continue
        hay.append({"archivo": web, "titulo": m["titulo"], "para": m.get("para", ""), "datos": datos})
    return hay


def guardar(manuales: list[dict], destino: Path) -> None:
    """Copia los manuales a la página y borra los que ya no están."""
    vigentes = {m["archivo"]: m["datos"] for m in manuales}
    for x in destino.glob("*.pdf") if destino.is_dir() else []:
        if x.name not in vigentes:
            x.unlink()
    for nombre, datos in vigentes.items():
        ruta = destino / nombre
        if ruta.exists() and ruta.stat().st_size == len(datos) and ruta.read_bytes() == datos:
            continue
        destino.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(nombre + ".tmp")
        temporal.write_bytes(datos)
        os.replace(temporal, ruta)
    if destino.is_dir() and not any(destino.iterdir()):
        destino.rmdir()
