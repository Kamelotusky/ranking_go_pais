"""Qué tan confiable es cada rating: margen (±). No cambia ningún rating.

El margen parte amplio en el debut, se achica con cada partida (más si el rival era parejo y de nivel
conocido) y vuelve a crecer con el tiempo sin jugar. Es la idea de Glicko y de la AGA, aplicada solo
para informar: el rating sigue siendo el de la EGF.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import date

from . import config as c
from . import rating as rt
from .motor import Registro


def _peso(varianza: float) -> float:
    """Una partida contra alguien de nivel incierto informa menos."""
    return 1.0 / math.sqrt(1.0 + 3.0 * varianza / math.pi ** 2)


def _con_tiempo(varianza: float, desde: date, hasta: date) -> float:
    crecida = varianza + c.INCERTIDUMBRE_ANUAL ** 2 * max((hasta - desde).days, 0) / 365.0
    return min(crecida, c.INCERTIDUMBRE_DEBUT ** 2)


def _puntos(varianza: float, rating: float) -> int:
    """De la escala de la fórmula (beta) a puntos de rating, redondeado de 5 en 5."""
    puntos = c.CONFIANZA * math.sqrt(varianza) * max(c.BETA_TOPE - rating, 1.0) / c.BETA_FACTOR
    return max(5, 5 * rt.redondear(puntos / 5.0))


def margenes(reg: Registro) -> dict[str, int]:
    """ID de jugador -> margen en puntos, al día del último torneo del ranking."""
    return calcular(reg)[0]


def calcular(reg: Registro) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
    """Los márgenes de hoy, y el que tenía cada jugador al terminar cada torneo: (jugador, torneo) -> margen."""
    if not reg.torneos:
        return {}, {}
    pasos: dict[tuple[str, str], int] = {}
    var: dict[str, float] = {}
    visto: dict[str, date] = {}
    salida: dict[str, float] = {}
    for t in reg.torneos:
        entrada = {}
        for x in t.cambios:
            jid = x.jugador
            entrada[jid] = x.rating_antes if x.reinicio is None else x.reinicio
            ajustado = jid in salida and abs(x.rating_antes - salida[jid]) > 0.01      # cambio de nivel a mano
            if jid not in var or x.reinicio is not None or ajustado:
                var[jid] = c.INCERTIDUMBRE_DEBUT ** 2
            else:
                var[jid] = _con_tiempo(var[jid], visto[jid], t.fecha)
            visto[jid], salida[jid] = t.fecha, x.rating_despues
        informacion: Counter = Counter()
        for p in t.partidas:
            d = (rt.beta(entrada[p.blancas])
                 - rt.beta(entrada[p.negras] + rt.ventaja_handicap(p.handicap)))
            for uno, otro in ((p.blancas, p.negras), (p.negras, p.blancas)):
                g = _peso(var[otro])
                e = 1.0 / (1.0 + math.exp(-g * d))
                informacion[uno] += g * g * e * (1.0 - e)
        for x in t.cambios:
            var[x.jugador] = 1.0 / (1.0 / var[x.jugador] + informacion[x.jugador])
            pasos[x.jugador, t.id] = _puntos(var[x.jugador], x.rating_despues)
    fin = reg.torneos[-1].fecha
    resultado = {}
    for jid, v in var.items():
        r = reg.jugadores[jid].rating
        v = c.INCERTIDUMBRE_DEBUT ** 2 if abs(r - salida[jid]) > 0.01 else _con_tiempo(v, visto[jid], fin)
        resultado[jid] = _puntos(v, r)
    return resultado, pasos


def es_provisional(partidas: int) -> bool:
    """Solo para ranking.csv: tiene pocas partidas y su rating todavía puede cambiar mucho."""
    return partidas < c.PARTIDAS_PROVISIONAL
