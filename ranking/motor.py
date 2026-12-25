"""Estado del ranking y aplicación de torneos, en memoria."""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

from . import config as c
from . import rating as rt
from .models import (Ajuste, Cambio, ErrorRanking, Inicial, Jugador, Partida, Torneo,
                     TorneoLeido)


@lru_cache(maxsize=None)
def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples, para comparar nombres."""
    sin_tildes = "".join(ch for ch in unicodedata.normalize("NFD", texto)
                         if not unicodedata.combining(ch))
    return " ".join(sin_tildes.casefold().split())


def id_torneo(nombre: str, fecha: date) -> str:
    return f"{fecha}_{re.sub(r'[^a-z0-9]+', '-', normalizar(nombre)).strip('-')}"


@dataclass
class Registro:
    jugadores: dict[str, Jugador] = field(default_factory=dict)
    iniciales: dict[str, Inicial] = field(default_factory=dict)
    torneos: list[Torneo] = field(default_factory=list)
    ajustes: list[Ajuste] = field(default_factory=list)
    # (jugador, torneo) cuyos debuts y reinicios ya se avisaron antes de recalcular
    avisados: set[tuple[str, str]] = field(default_factory=set)
    avisos: list[str] = field(default_factory=list)
    distintos: set[frozenset[str]] = field(default_factory=set)     # pares ya revisados (distintos.csv)
    de_egd: dict[str, object] = field(default_factory=dict)         # torneos leídos de un .h9 (egd.Archivo)
    # Índices derivados de los torneos ya aplicados
    ultimo: dict[str, Torneo] = field(default_factory=dict)
    mejor_declarado: dict[str, float] = field(default_factory=dict)
    jugados: dict[str, int] = field(default_factory=dict)       # torneos por jugador
    # Posiciones oficiales: ID de torneo -> {ID de jugador: posición}
    posiciones: dict[str, dict[str, int]] = field(default_factory=dict)
    # Tabla oficial (opcional) de cada torneo: [(id del jugador, datos)] en el orden del archivo
    oficiales: dict[str, list[tuple[str, dict]]] = field(default_factory=dict)

    # --- Jugadores ---

    def buscar(self, referencia: str) -> Jugador | None:
        """Busca por ID exacto o por nombre."""
        ref = referencia.strip()
        if ref.upper() in self.jugadores:
            return self.jugadores[ref.upper()]
        if re.fullmatch(re.escape(c.PREFIJO_ID) + r"\d+", ref, re.IGNORECASE):
            raise ErrorRanking(f"el ID {ref} no existe")
        iguales = [j for j in self.jugadores.values()
                   if normalizar(j.nombre) == normalizar(ref)]
        if len(iguales) > 1:
            ids = ", ".join(j.id for j in iguales)
            raise ErrorRanking(f"hay varios jugadores llamados '{ref}' ({ids}): usa el ID")
        return iguales[0] if iguales else None

    def siguiente_id(self) -> str:
        numeros = [int(m[1]) for i in self.jugadores
                   if (m := re.fullmatch(re.escape(c.PREFIJO_ID) + r"(\d+)", i))]
        return f"{c.PREFIJO_ID}{max(numeros, default=0) + 1:04d}"

    @staticmethod
    def _parecidos(a: str, b: str) -> bool:
        s = difflib.SequenceMatcher(None, a, b)         # primero lo rápido: casi todos se descartan ahí
        return all(f() >= c.SIMILITUD_NOMBRES for f in (s.real_quick_ratio, s.quick_ratio, s.ratio))

    def crear(self, nombre: str) -> Jugador:
        nombre = " ".join(nombre.split())
        palabras = set(normalizar(nombre).split())
        for otro in self.jugadores.values():
            otras = set(normalizar(otro.nombre).split())
            if frozenset((normalizar(nombre), normalizar(otro.nombre))) in self.distintos:
                continue
            contenido = min(len(palabras), len(otras)) >= 2 and (
                palabras <= otras or otras <= palabras)
            if contenido or self._parecidos(normalizar(nombre), normalizar(otro.nombre)):
                self.avisos.append(f"POSIBLE DUPLICADO: '{nombre}' se parece a "
                                   f"'{otro.nombre}' ({otro.id})")
        jugador = Jugador(self.siguiente_id(), nombre)
        self.jugadores[jugador.id] = jugador
        self.iniciales[jugador.id] = Inicial(None, 0, "torneo")
        self.avisos.append(f"Jugador nuevo: {jugador.id} {nombre}")
        return jugador

    # --- Torneos ---

    def resolver(self, leido: TorneoLeido, crear: bool = True) -> Torneo | None:
        """Convierte nombres en IDs. Con crear=False devuelve None si falta alguien."""
        partidas, declarados = [], {}
        for fila in leido.filas:
            ids = []
            for nombre, rango in ((fila.blancas, fila.rango_blancas),
                                  (fila.negras, fila.rango_negras)):
                try:
                    jugador = self.buscar(nombre)
                except ErrorRanking as e:
                    raise ErrorRanking(f"{fila.ubicacion}: {e}") from None
                if jugador is None:
                    if not crear:
                        return None
                    jugador = self.crear(nombre)
                ids.append(jugador.id)
                if rango and declarados.setdefault(jugador.id, rango) != rango:
                    raise ErrorRanking(
                        f"{fila.ubicacion}: {jugador.nombre} aparece con dos rangos "
                        f"en el mismo torneo ({declarados[jugador.id]} y {rango})")
            if ids[0] == ids[1]:
                raise ErrorRanking(f"{fila.ubicacion}: Blancas y Negras son el mismo jugador")
            partidas.append(Partida(ids[0], ids[1], fila.handicap, fila.ganador))
        return Torneo(id_torneo(leido.nombre, leido.fecha), leido.nombre, leido.fecha,
                      partidas, declarados)

    def indexar(self, torneo: Torneo) -> None:
        """Actualiza los índices con un torneo que ya tiene sus cambios calculados."""
        for cambio in torneo.cambios:
            jid = cambio.jugador
            if jid not in self.mejor_declarado:
                self.mejor_declarado[jid] = rt.rango_a_rating(
                    rt.rating_a_rango(cambio.rating_antes))
            if jid in torneo.declarados:
                self.mejor_declarado[jid] = max(
                    self.mejor_declarado[jid], rt.rango_a_rating(torneo.declarados[jid]))
            self.ultimo[jid] = torneo
            self.jugados[jid] = self.jugados.get(jid, 0) + 1

    def ajuste_vigente(self, jid: str, hasta: date = date.max) -> Ajuste | None:
        """El ajuste más reciente posterior al último torneo del jugador, si lo hay."""
        desde = self.ultimo[jid].fecha if jid in self.ultimo else date.min
        posibles = [a for a in self.ajustes if a.jugador == jid and desde < a.fecha <= hasta]
        return max(posibles, key=lambda a: a.fecha, default=None)

    def _ajustar(self, jid: str, hasta: date = date.max) -> None:
        ajuste, jugador = self.ajuste_vigente(jid, hasta), self.jugadores[jid]
        if ajuste:
            ajuste.rating_antes = jugador.rating
            nuevo = rt.rango_a_rating(ajuste.rango)
            jugador.rating = ajuste.aplicar(jugador.rating, nuevo)
            if ajuste.sube:     # declarar después ese mismo rango no es otro ascenso
                self.mejor_declarado[jid] = max(self.mejor_declarado.get(jid, nuevo), nuevo)

    def _avisar(self, jid: str, torneo: Torneo, texto: str) -> None:
        if (jid, torneo.id) not in self.avisados:
            self.avisos.append(texto)

    def _preparar(self, jid: str, torneo: Torneo) -> Cambio:
        """Rating con que el jugador entra al torneo: debut y reinicio incluidos."""
        jugador, declarado = self.jugadores[jid], torneo.declarados.get(jid)
        debut = jid not in self.ultimo
        if debut:
            inicial = self.iniciales.setdefault(
                jid, Inicial(jugador.rating, jugador.partidas, "tabla"))
            if inicial.origen == "torneo" and declarado:
                inicial.rating = rt.rango_a_rating(declarado)
            elif inicial.rating is None:
                inicial.origen = "torneo"
                if declarado:
                    inicial.rating = rt.rango_a_rating(declarado)
                else:
                    inicial.rating = c.RATING_POR_DEFECTO
                    self._avisar(jid, torneo,
                        f"SIN RANGO: {jugador.nombre} ({jid}) debuta en '{torneo.nombre}' "
                        f"sin rango declarado; parte con {c.RATING_POR_DEFECTO:.0f}")
            jugador.rating = inicial.rating
        self._ajustar(jid, torneo.fecha)
        cambio = Cambio(jid, jugador.rating, jugador.rating, 0, 0, debut)
        mejor = self.mejor_declarado.get(
            jid, rt.rango_a_rating(rt.rating_a_rango(jugador.rating)))
        corregido = debut and self.iniciales[jid].origen == "corregido"
        if declarado and not corregido and rt.corresponde_reinicio(declarado, mejor, jugador.rating):
            cambio.reinicio = rt.rango_a_rating(declarado)
            self._avisar(jid, torneo,
                f"REINICIO: {jugador.nombre} ({jid}) sube a {declarado} en "
                f"'{torneo.nombre}' ({rt.redondear(jugador.rating)} -> {cambio.reinicio:.0f})")
        return cambio

    def aplicar(self, torneo: Torneo) -> None:
        """Calcula y aplica un torneo. Todas las partidas usan el rating de entrada."""
        cambios: dict[str, Cambio] = {}
        for p in torneo.partidas:
            for jid in (p.blancas, p.negras):
                if jid not in cambios:
                    cambios[jid] = self._preparar(jid, torneo)
        entrada = {jid: x.rating_antes if x.reinicio is None else x.reinicio
                   for jid, x in cambios.items()}
        total = dict.fromkeys(cambios, 0.0)
        for p in torneo.partidas:
            rb, rn = entrada[p.blancas], entrada[p.negras]
            esperado = rt.esperado_blancas(rb, rn, p.handicap)
            puntos_b = {"B": 1.0, "E": 0.5, "N": 0.0}[p.ganador]
            total[p.blancas] += rt.variacion(rb, puntos_b, esperado)
            total[p.negras] += rt.variacion(rn, 1.0 - puntos_b, 1.0 - esperado)
            cambios[p.blancas].partidas += 1
            cambios[p.negras].partidas += 1
            cambios[p.blancas].victorias += p.ganador == "B"
            cambios[p.negras].victorias += p.ganador == "N"
        for jid, cambio in cambios.items():
            cambio.rating_despues = round(max(entrada[jid] + total[jid], c.RATING_MINIMO), 3)
            self.jugadores[jid].rating = cambio.rating_despues
            self.jugadores[jid].partidas += cambio.partidas
        torneo.cambios = list(cambios.values())
        self.indexar(torneo)

    def recalcular(self) -> None:
        """Vuelve al punto de partida y aplica todos los torneos por fecha."""
        self.avisados = {(x.jugador, t.id) for t in self.torneos for x in t.cambios
                         if x.debut or x.reinicio is not None}
        for jid, inicial in self.iniciales.items():
            self.jugadores[jid].rating = inicial.rating
            self.jugadores[jid].partidas = inicial.partidas
        self.ultimo.clear()
        self.mejor_declarado.clear()
        self.jugados.clear()
        self.torneos.sort(key=lambda t: t.fecha)    # estable: respeta empates
        for torneo in self.torneos:
            self.aplicar(torneo)
        for jid in self.ultimo:
            self._ajustar(jid)

    def incorporar(self, leidos: list[TorneoLeido]) -> list[Torneo]:
        """Aplica los torneos en orden de fecha. Un torneo repetido en dos archivos cuenta una sola vez."""
        nuevos: list[Torneo] = []
        for leido in sorted(leidos, key=lambda t: t.fecha):
            tid = id_torneo(leido.nombre, leido.fecha)
            if previo := next((t for t in nuevos if t.id == tid), None):
                igual = self.resolver(leido, crear=False)
                if igual and (igual.contenido(), igual.declarados) == (previo.contenido(), previo.declarados):
                    self.avisos.append(f"TORNEO REPETIDO: {tid} está en más de un archivo; se cuenta una vez")
                else:
                    self.avisos.append(f"OMITIDO: {tid} está en más de un archivo con datos distintos; se ignora "
                                       f"el de {leido.archivo}. Deja uno solo")
                continue
            torneo = self.resolver(leido)
            if gemelo := next((t for t in nuevos if t.contenido() == torneo.contenido()), None):
                self.avisos.append(f"OMITIDO: {tid} tiene las mismas partidas que {gemelo.id}. "
                                   "Si es el mismo torneo, borra uno de los archivos")
                continue
            nuevos.append(torneo)
        self.torneos = nuevos
        for torneo in nuevos:
            self.aplicar(torneo)
        self._avisar_sobrerrating(nuevos)
        return nuevos

    def _avisar_sobrerrating(self, torneos: list[Torneo]) -> None:
        """Sugiere revisar a quien declara un rango muy inferior a su rating."""
        for jid, jugador in self.jugadores.items():
            torneo = self.ultimo.get(jid)
            declarado = torneo.declarados.get(jid) if torneo in torneos else None
            if declarado and (jugador.rating - rt.rango_a_rating(declarado)
                              >= c.AVISO_SOBRERRATING):
                self.avisos.append(
                    f"REVISAR NIVEL: {jugador.nombre} ({jid}) declaró {declarado} en "
                    f"'{torneo.nombre}', pero su rating es {rt.redondear(jugador.rating)} "
                    f"({rt.rating_a_rango(jugador.rating)}). Para bajarlo, "
                    "agrega una línea en ajustes.csv")
