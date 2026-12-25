"""Código de país de un jugador."""
from __future__ import annotations

from . import config as c
from .motor import normalizar

DESCONOCIDO = "XX"  # extranjero de país desconocido; sin país se asume el país del ranking


def codigo(texto: str) -> str:
    """Código de dos letras en mayúsculas. Vacío si no se indica."""
    t = normalizar(texto)
    equivalentes = {normalizar(c.NOMBRE_PAIS): c.PAIS, "en": "GB", "uk": "GB", "?": DESCONOCIDO, "desconocido": DESCONOCIDO}
    if t in equivalentes:
        return equivalentes[t]
    if t and not (len(t) == 2 and t.isascii() and t.isalpha()):
        raise ValueError(f"país no válido: '{texto}' (usa dos letras: AR, MX, DE...)")
    return t.upper()
