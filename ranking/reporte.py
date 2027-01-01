"""Ranking ordenado, en consola y en CSV."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from . import config as c
from . import confianza
from .models import Torneo
from .motor import Registro
from .rating import rating_a_rango, redondear
from .storage import a_csv

COLUMNAS = ["posicion", "id", "nombre", "ciudad", "pais", "rango", "rating",
            "variacion", "nota", "torneos", "partidas", "ultimo_torneo",
            "incertidumbre", "provisional"]     # las dos últimas solo informan


@dataclass
class Linea:
    posicion: int
    id: str
    nombre: str
    ciudad: str
    pais: str
    rango: str
    rating: int
    variacion: str
    nota: str
    torneos: int
    partidas: int
    ultimo_torneo: str
    incertidumbre: int = 0
    provisional: str = ""


def meses_atras(dia: date, meses: int) -> date:
    total = dia.year * 12 + dia.month - 1 - meses
    return date(total // 12, total % 12 + 1, min(dia.day, 28))


def armar(reg: Registro, torneo: Torneo | None, meses: int | None = None,
          nacionales: bool = False) -> list[Linea]:
    """Ranking vigente tras `torneo`; la variación es la de ese torneo.

    Solo incluye a quienes ya jugaron. Con `meses`, omite a los inactivos;
    con `nacionales`, a los de otros países. Las posiciones se numeran sin los omitidos.
    """
    cambios = {x.jugador: x for x in torneo.cambios} if torneo else {}
    limite = meses_atras(torneo.fecha, meses) if torneo and meses else None
    activos = [j for j in reg.jugadores.values() if j.id in reg.ultimo
               and (limite is None or reg.ultimo[j.id].fecha >= limite)
               and (not nacionales or (j.pais or c.PAIS) == c.PAIS)]
    activos.sort(key=lambda j: (-j.rating, j.nombre))
    margen, lineas = confianza.margenes(reg), []
    for pos, j in enumerate(activos, 1):
        x = cambios.get(j.id)
        delta = redondear(x.rating_despues) - redondear(x.rating_antes) if x else 0
        nota = "nuevo" if x and x.debut else ""
        if x and x.reinicio is not None:
            nota = (nota + " reinicio").strip()
        if torneo is reg.torneos[-1] and (ajuste := reg.ajuste_vigente(j.id)):
            nota = f"{nota} ajustado a {ajuste.rango}".strip()
        lineas.append(Linea(pos, j.id, j.nombre, j.ciudad, j.pais or c.PAIS, rating_a_rango(j.rating),
                            redondear(j.rating), f"{delta:+d}" if delta else "0", nota,
                            reg.jugados[j.id], j.partidas, reg.ultimo[j.id].fecha.isoformat(),
                            margen.get(j.id, 0), "si" if confianza.es_provisional(j.partidas) else "no"))
    return lineas


def a_texto(lineas: list[Linea], torneo: Torneo | None) -> str:
    if not lineas:
        return "Todavía no hay torneos."
    ancho = max(6, *(len(x.nombre) for x in lineas))
    salida = [f"RANKING tras {torneo.nombre} ({torneo.fecha})",
              f"{'Pos':>4}  {'Nombre':<{ancho}}  Rango  Rating  Var.  Torneos  Partidas"]
    salida.append("-" * len(salida[1]))
    for x in lineas:
        salida.append(f"{x.posicion:>4}  {x.nombre:<{ancho}}  {x.rango:>5}  {x.rating:>6}  "
                      f"{x.variacion:>4}  {x.torneos:>7}  {x.partidas:>8}  {x.nota}".rstrip())
    return "\n".join(salida)


def a_texto_csv(lineas: list[Linea], separador: str) -> str:
    return a_csv(COLUMNAS, [[getattr(x, k) for k in COLUMNAS] for x in lineas], separador)
