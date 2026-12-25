"""Cambia el nombre de un jugador en los archivos de torneos/, ligas/, resultados/ y sus versiones 9x9."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from . import egd
from .models import ErrorRanking
from .motor import normalizar
from .storage import escribir, leer_texto

COLUMNAS = {"blancas", "negras", "jugador", "otro"}


def _csv(texto: str, viejo: str, nuevo: str) -> tuple[str, int]:
    cabecera = texto.split("\n", 1)[0]
    separador = ";" if cabecera.count(";") > cabecera.count(",") else ","
    filas = list(csv.reader(io.StringIO(texto, newline=""), delimiter=separador))
    if not filas:
        return texto, 0
    indices = [i for i, n in enumerate(filas[0]) if normalizar(n) in COLUMNAS]
    cambios = 0
    for fila in filas[1:]:
        for i in indices:
            if i < len(fila) and normalizar(fila[i]) == viejo and fila[i] != nuevo:
                fila[i] = nuevo
                cambios += 1
    salida = io.StringIO(newline="")
    csv.writer(salida, delimiter=separador).writerows(filas)
    return salida.getvalue(), cambios


def _json(texto: str, viejo: str, nuevo: str) -> tuple[str, int]:
    datos, cambios = json.loads(texto), 0
    for torneo in datos if isinstance(datos, list) else [datos]:
        for partida in torneo.get("partidas", []):
            for lado in ("blancas", "negras"):
                valor = partida.get(lado)
                if isinstance(valor, str) and normalizar(valor) == viejo and valor != nuevo:
                    partida[lado] = nuevo
                    cambios += 1
    return json.dumps(datos, ensure_ascii=False, indent=2) + "\n", cambios


def preparar(carpeta: Path, viejo: str, nuevo: str) -> dict[Path, tuple[str, int]]:
    """Calcula los cambios sin escribir: {archivo: (texto nuevo, cantidad)}."""
    pendientes = {}
    for sub in (".", "torneos", "ligas", "resultados", "perfiles", "torneos_9x9", "resultados_9x9",
                "torneos_internacionales", "resultados_internacionales"):
        if not (carpeta / sub).is_dir():
            continue
        for ruta in sorted((carpeta / sub).iterdir()):
            cambiar = {".csv": _csv, ".json": _json}.get(ruta.suffix.lower())
            if ruta.suffix.lower() in egd.EXTENSIONES and sub in ("torneos", "ligas"):
                cambiar = egd.renombrar
            if not cambiar:
                continue
            try:
                texto, cambios = cambiar(leer_texto(ruta), normalizar(viejo), nuevo)
            except (ValueError, AttributeError, csv.Error) as e:
                raise ErrorRanking(f"{ruta.name}: no se pudo leer ({e}); no se cambió nada") from None
            if cambios:
                pendientes[ruta] = (texto, cambios)
    return pendientes


def foto(carpeta: Path, viejo: str, nuevo: str) -> tuple[Path, Path] | None:
    """Foto del jugador y su nombre nuevo; None si no tiene o si el destino ya existe."""
    fotos = carpeta / "perfiles" / "fotos"
    for ruta in sorted(fotos.iterdir()) if fotos.is_dir() else []:
        destino = ruta.with_name(nuevo + ruta.suffix)
        if normalizar(ruta.stem) == normalizar(viejo) and ruta.name != destino.name:
            repetida = any(normalizar(x.stem) == normalizar(nuevo) for x in fotos.iterdir() if x != ruta)
            return None if repetida else (ruta, destino)
    return None


def guardar(pendientes: dict[Path, tuple[str, int]]) -> None:
    for ruta, (texto, _) in pendientes.items():
        escribir(ruta, texto, bom=ruta.suffix.lower() == ".csv")
