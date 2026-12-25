"""Cálculo de rating de la EGF. Funciones puras: no leen ni escriben archivos.

Referencia: https://www.europeangodatabase.eu/EGD/EGF_rating_system.php

    r'      = r + con * (Sa - Se) + bonus          (por cada partida)
    Se      = 1 / (1 + exp(beta(r_rival) - beta(r)))
    beta(r) = -7 * ln(3300 - r)
    con     = ((3300 - r) / 200) ^ 1.6
    bonus   = ln(1 + exp((2300 - r) / 80)) / 5
"""
from __future__ import annotations

import math
import re

from . import config as c


def redondear(valor: float) -> int:
    """Redondeo habitual (0,5 hacia arriba), no el bancario de Python."""
    return math.floor(valor + 0.5)


# --- Rangos ---------------------------------------------------------------

_RANGO = re.compile(r"(\d{1,2})\s*(k|kyu|d|dan|p|pro)\.?", re.IGNORECASE)


def normalizar_rango(texto: str) -> str:
    """'5 Kyu' -> '5k'. Lanza ValueError si no es un rango válido."""
    m = _RANGO.fullmatch(texto.strip())
    if m:
        numero, tipo = int(m[1]), m[2][0].lower()
        if 1 <= numero <= (30 if tipo == "k" else 9):
            return f"{numero}{tipo}"
    raise ValueError(f"rango no válido: '{texto}' (ejemplos: 12k, 1d)")


def rango_a_rating(rango: str) -> float:
    """20k = 100, 1k = 2000, 1d = 2100, 1p = 2700, 2p = 2730..."""
    rango = normalizar_rango(rango)
    numero, tipo = int(rango[:-1]), rango[-1]
    if tipo == "k":
        return 2100.0 - c.PUNTOS_POR_RANGO * numero
    if tipo == "d":
        return 2000.0 + c.PUNTOS_POR_RANGO * numero
    return 2700.0 + 30.0 * (numero - 1)


def rating_a_rango(rating: float) -> str:
    """Rango más cercano: 1d va de 2050 a 2149."""
    n = redondear(redondear(rating) / c.PUNTOS_POR_RANGO)
    return f"{min(n - 20, 9)}d" if n > 20 else f"{min(21 - n, 30)}k"


# --- Fórmula --------------------------------------------------------------

def beta(r: float) -> float:
    return -c.BETA_FACTOR * math.log(max(c.BETA_TOPE - r, 1.0))


def con(r: float) -> float:
    return (max(c.BETA_TOPE - r, 1.0) / c.CON_DIVISOR) ** c.CON_EXPONENTE


def bonus(r: float) -> float:
    return math.log1p(math.exp((c.BONUS_CENTRO - r) / c.BONUS_ESCALA)) / c.BONUS_DIVISOR


def ventaja_handicap(handicap: int) -> float:
    """Puntos que el hándicap le suma a Negras. H=1 es jugar sin komi."""
    return c.PUNTOS_POR_RANGO * (handicap - 0.5) if handicap >= 1 else 0.0


def esperado_blancas(r_blancas: float, r_negras: float, handicap: int = 0) -> float:
    """Probabilidad de que gane Blancas."""
    negras = r_negras + ventaja_handicap(handicap)
    return 1.0 / (1.0 + math.exp(beta(negras) - beta(r_blancas)))


def variacion(rating: float, resultado: float, esperado: float) -> float:
    """Puntos que gana o pierde un jugador en una partida."""
    return con(rating) * (resultado - esperado) + bonus(rating)


def corresponde_reinicio(declarado: str, mejor_previo: float, actual: float) -> bool:
    """Regla EGF de ascenso: declara 2 rangos (o 1 profesional) más que nunca.

    Como resguardo propio, un reinicio nunca baja el rating.
    """
    if not c.REINICIOS_ACTIVOS:
        return False
    nuevo = rango_a_rating(declarado)
    salto = c.REINICIO_PROFESIONAL if declarado.endswith("p") else c.REINICIO_AMATEUR
    return nuevo - mejor_previo >= salto and nuevo > actual
