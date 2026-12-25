"""Qué torneos entran a este ranking y cuáles son de una liga.

Entran los torneos nacionales, los internacionales admitidos y las ligas. Las reglas están en
pais.json; las ligas, en ligas.csv.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import config as c
from .models import ErrorRanking
from .motor import id_torneo, normalizar
from .storage import leer_csv, leer_fecha


def tipos(carpeta: Path) -> dict[str, str]:
    """ID de torneo -> tipo anotado en perfiles/torneos.csv (sin validar: solo para filtrar)."""
    tabla, salida = carpeta / "perfiles" / "torneos.csv", {}
    if tabla.exists():
        for _, f in leer_csv(tabla, ["torneo", "fecha"])[0]:
            try:
                salida[id_torneo(f["torneo"], leer_fecha(f["fecha"]))] = normalizar(f.get("tipo", ""))
            except ValueError:
                pass
    return salida


def otro(nombre: str) -> dict | None:
    """A cuál de los 'otros_torneos' de pais.json pertenece. Un clasificatorio nacional no es parte de la serie."""
    n = normalizar(nombre)
    if "clasific" in n:
        return None
    return next((x for x in c.OTROS_TORNEOS
                 if any(re.search(rf"\b{re.escape(normalizar(p))}\b", n) for p in x["contiene"])), None)


def equipos(nombre: str) -> str:
    """Temporada de la liga de países por equipos: "PGLATC 2027: Perú vs Chile" -> "PGLATC 2027"."""
    prefijo = c.LIGA_EQUIPOS["prefijo"]
    m = re.match(rf"({re.escape(prefijo)} [^:]+):", nombre, re.IGNORECASE) if prefijo else None
    return m[1] if m else ""


def motivo_exclusion(nombre: str, tipo: str = "") -> str:
    """Por qué el torneo no cuenta en este ranking; vacío si cuenta."""
    n = normalizar(nombre)
    if equipos(nombre) or normalizar(tipo) == "nacional":       # lo anotado en perfiles/torneos.csv manda
        return ""
    serie = otro(nombre)
    if serie and not serie.get("algunas_cuentan"):
        return (f"es una edición de {serie['nombre']}, que en pais.json figura entre los que no cuentan. Si es un "
                "torneo nacional, anótalo como Nacional en perfiles/torneos.csv")
    if normalizar(tipo) == "internacional" and not serie and not any(
            normalizar(x) in n for x in c.INTERNACIONALES_ADMITIDOS):
        return "es Internacional y no está en 'internacionales_admitidos' de pais.json"
    return ""


def leer_ligas(carpeta: Path) -> list[tuple]:
    """ligas.csv: qué torneos forman cada liga, según una parte de su nombre y sus fechas."""
    ruta, reglas = carpeta / "ligas.csv", []
    if not ruta.exists():
        return reglas
    for linea, f in leer_csv(ruta, ["contiene", "desde", "hasta", "liga"])[0]:
        try:
            if not f["contiene"] or not f["liga"]:
                raise ValueError("faltan datos")
            reglas.append((normalizar(f["contiene"]), leer_fecha(f["desde"]), leer_fecha(f["hasta"]),
                           f["liga"], f.get("unidad") or "fechas"))
        except ValueError as e:
            raise ErrorRanking(f"ligas.csv, línea {linea}: {e}") from None
    return reglas


def liga(nombre: str, fecha, reglas: list[tuple]) -> dict[str, str]:
    """A qué liga pertenece el torneo. Todo vacío si es un torneo."""
    if temporada := equipos(nombre):
        return {"liga": temporada, "unidad": "encuentros", "claseLiga": "equipos"}
    n = normalizar(nombre)
    for contiene, desde, hasta, nombre_liga, unidad in reglas:
        if contiene in n and desde <= fecha <= hasta:
            return {"liga": nombre_liga, "unidad": unidad, "claseLiga": "nacional"}
    if re.search(r"\bliga\b", n):           # una liga nueva que aún no está en ligas.csv
        return {"liga": nombre, "unidad": "fechas", "claseLiga": "nacional"}
    return {"liga": "", "unidad": "", "claseLiga": ""}
