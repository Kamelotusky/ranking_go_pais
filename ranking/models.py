"""Estructuras de datos del sistema."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


class ErrorRanking(Exception):
    """Error de datos o de uso que se muestra al usuario sin traza."""


@dataclass
class Jugador:
    id: str
    nombre: str
    ciudad: str = ""
    pais: str = ""                  # código de dos letras; vacío: el país del ranking
    club: str = ""                  # columna antigua; se conserva si tiene datos
    rating: float | None = None     # None: aún sin rating inicial
    partidas: int = 0
    mujer: bool = False             # de jugadoras.csv; solo para mostrar el símbolo


@dataclass
class Inicial:
    """Punto de partida de un jugador; permite recalcular todo el historial."""
    rating: float | None
    partidas: int = 0
    # "tabla" (jugadores.csv), "torneo" (debutante) o "corregido" (fijado a mano:
    # el rango declarado en su debut ya no lo cambia)
    origen: str = "tabla"


@dataclass
class Ajuste:
    """Cambio de nivel decidido a mano. Rige desde `fecha`, antes de los torneos de ese día."""
    jugador: str
    fecha: date
    rango: str
    motivo: str = ""
    rating_antes: float | None = None   # se completa al aplicarlo
    sube: bool = False

    def aplicar(self, rating: float, nuevo: float) -> float:
        """Un ajuste de subida nunca baja el rating, y uno de bajada nunca lo sube."""
        return max(rating, nuevo) if self.sube else min(rating, nuevo)


@dataclass(frozen=True)
class Partida:
    blancas: str                    # ID de jugador
    negras: str
    handicap: int
    ganador: str                    # "B" = Blancas, "N" = Negras, "E" = empate


@dataclass
class Cambio:
    """Efecto de un torneo en el rating de un jugador."""
    jugador: str
    rating_antes: float
    rating_despues: float
    partidas: int
    victorias: int
    debut: bool = False
    reinicio: float | None = None   # rating asignado por la regla de ascenso


@dataclass
class Torneo:
    id: str
    nombre: str
    fecha: date
    partidas: list[Partida]
    declarados: dict[str, str] = field(default_factory=dict)  # ID -> rango
    cambios: list[Cambio] = field(default_factory=list)

    def contenido(self) -> tuple:
        """Lo que identifica a las partidas, sin importar su orden."""
        return (self.fecha, tuple(sorted(
            (p.blancas, p.negras, p.handicap, p.ganador) for p in self.partidas)))


@dataclass
class FilaPartida:
    """Partida leída del archivo, antes de asociar nombres con IDs."""
    ubicacion: str
    blancas: str
    negras: str
    handicap: int
    ganador: str
    rango_blancas: str = ""
    rango_negras: str = ""


@dataclass
class TorneoLeido:
    nombre: str
    fecha: date
    archivo: str
    filas: list[FilaPartida] = field(default_factory=list)
