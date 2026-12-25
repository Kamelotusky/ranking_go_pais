"""Torneos 9x9 (carpeta torneos_9x9/): se muestran en la página, pero no cuentan para el ranking.

No pasan por el motor de rating ni se guardan en el historial: se leen de nuevo cada vez
que se arma la página. Un error aquí genera un aviso y nunca detiene el cálculo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config as c
from .models import ErrorRanking, FilaPartida, Jugador
from .motor import Registro, id_torneo, normalizar
from .resultados import oficial
from .storage import leer_csv, leer_fecha, leer_torneos

CARPETA = "torneos_9x9"
RESULTADOS = "resultados_9x9"


@dataclass
class Torneo9x9:
    id: str
    nombre: str
    fecha: str
    archivo: str
    partidas: list[FilaPartida]
    posiciones: dict[str, int] = field(default_factory=dict)    # nombre normalizado -> puesto
    oficiales: list[tuple[str, dict]] = field(default_factory=list)  # tabla oficial, en orden
    paises: dict[str, str] = field(default_factory=dict)        # nombre normalizado -> país
    inscritos: dict[str, tuple[str, str]] = field(default_factory=dict)  # sin partidas: normalizado -> (nombre, rango)


def cargar(carpeta: Path, reg: Registro, origen_: str = CARPETA, resultados: str = RESULTADOS,
           clave: str = "9x9", solo_tabla: bool = False) -> list[Torneo9x9]:
    """Lee torneos_9x9/ y resultados_9x9/ (u otro par de carpetas). Devuelve los torneos del más reciente al más antiguo.

    Con solo_tabla, también los torneos sin partidas, de los que solo se conserva la tabla o la lista de jugadores.
    """
    origen = carpeta / origen_
    torneos: dict[str, Torneo9x9] = {}
    for archivo in sorted(x for x in origen.iterdir() if x.suffix.lower() in (".csv", ".json")) if origen.is_dir() else []:
        try:
            leidos, avisos = leer_torneos(archivo)
        except ErrorRanking as e:
            reg.avisos.append(f"{clave}: {e}")
            continue
        reg.avisos += [f"{clave}: {a}" for a in avisos]
        for t in leidos:
            tid = f"{clave}_" + id_torneo(t.nombre, t.fecha)
            if tid in torneos:
                reg.avisos.append(f"{clave}: '{t.nombre}' ({t.fecha}) aparece en {torneos[tid].archivo} "
                                  f"y en {archivo.name}; se usa solo el primero")
                continue
            torneos[tid] = Torneo9x9(tid, t.nombre, t.fecha.isoformat(), archivo.name, t.filas)
    _posiciones(carpeta / resultados, torneos, reg, clave, solo_tabla)
    return sorted(torneos.values(), key=lambda t: (t.fecha, t.nombre), reverse=True)


def _posiciones(carpeta: Path, torneos: dict[str, Torneo9x9], reg: Registro, clave: str,
                solo_tabla: bool = False) -> None:
    if not carpeta.is_dir():
        return
    for archivo in sorted(x for x in carpeta.iterdir() if x.suffix.lower() == ".csv"):
        try:
            filas, _ = leer_csv(archivo, ["torneo", "fecha", "posicion", "jugador"])
        except ErrorRanking as e:
            reg.avisos.append(f"{clave}: {e}")
            continue
        for linea, f in filas:
            donde = f"{clave}: {archivo.name}, línea {linea}"
            try:
                tid = f"{clave}_" + id_torneo(f["torneo"], leer_fecha(f["fecha"]))
                torneo = torneos.get(tid)
                sin_partidas = solo_tabla and (torneo is None or not torneo.partidas)
                if not (sin_partidas and not f["posicion"]) and (not f["posicion"].isdecimal() or int(f["posicion"]) < 1):
                    raise ValueError(f"posición no válida: '{f['posicion']}'")
                datos = oficial(f)
            except ValueError as e:
                reg.avisos.append(f"{donde}: {e}")
                continue
            if sin_partidas:
                if torneo is None:
                    torneo = torneos[tid] = Torneo9x9(tid, f["torneo"], leer_fecha(f["fecha"]).isoformat(), archivo.name, [])
                torneo.inscritos[normalizar(f["jugador"])] = (f["jugador"], f.get("rango") or "")
            elif torneo is None:
                reg.avisos.append(f"{donde}: no hay un torneo {clave} '{f['torneo']}' del {f['fecha']}")
                continue
            nombres = torneo.inscritos or {normalizar(x) for p in torneo.partidas for x in (p.blancas, p.negras)}
            if normalizar(f["jugador"]) not in nombres:
                reg.avisos.append(f"{donde}: '{f['jugador']}' no jugó en ese torneo")
                continue
            if f["posicion"]:
                torneo.posiciones[normalizar(f["jugador"])] = int(f["posicion"])
            if re.fullmatch(r"[A-Za-z]{2}", f.get("pais") or ""):
                torneo.paises[normalizar(f["jugador"])] = f["pais"].upper()
            if datos is not None:
                torneo.oficiales.append((normalizar(f["jugador"]), datos))


def registrado(reg: Registro, nombre: str) -> Jugador | None:
    """El jugador del ranking con ese nombre (sin importar tildes ni mayúsculas), si existe."""
    try:
        return reg.buscar(nombre)
    except ErrorRanking:
        return None


def tabla(reg: Registro, t: Torneo9x9, sin_pais: str = "") -> list[dict]:
    """Filas del torneo en orden de posición; sin posiciones, por victorias."""
    nombres: dict[str, str] = {}            # normalizado -> nombre a mostrar
    for p in t.partidas:
        for x in (p.blancas, p.negras):
            j = registrado(reg, x)
            nombres.setdefault(normalizar(x), j.nombre if j else " ".join(x.split()))
    for n, (x, _) in t.inscritos.items():
        j = registrado(reg, x)
        nombres[n] = j.nombre if j else " ".join(x.split())
    ganadas = {n: 0.0 for n in nombres}
    for p in t.partidas:
        b, n = normalizar(p.blancas), normalizar(p.negras)
        ganadas[b] += {"B": 1, "E": 0.5, "N": 0}[p.ganador]
        ganadas[n] += {"B": 0, "E": 0.5, "N": 1}[p.ganador]
    fila = {n: i for i, n in enumerate(t.inscritos or t.posiciones)}
    orden = sorted(nombres, key=lambda n: (t.posiciones.get(n, float("inf")), fila.get(n, 0),
                                           -ganadas[n], nombres[n]))
    numero = {n: i for i, n in enumerate(orden, 1)}
    juegos: dict[str, list] = {n: [] for n in orden}
    for p in t.partidas:     # [número del rival, puntos (1, 0.5 o 0), hándicap]
        b, n = normalizar(p.blancas), normalizar(p.negras)
        puntos_b = {"B": 1, "E": 0.5, "N": 0}[p.ganador]
        juegos[b].append([numero[n], puntos_b, p.handicap])
        juegos[n].append([numero[b], 1 - puntos_b, p.handicap])
    declarados: dict[str, str] = {n: r for n, (_, r) in t.inscritos.items() if r}
    for p in t.partidas:
        for x, r in ((p.blancas, p.rango_blancas), (p.negras, p.rango_negras)):
            if r:
                declarados.setdefault(normalizar(x), r)
    salida = []
    for n in orden:
        j = registrado(reg, nombres[n])
        salida.append({"jugador": j.id if j else None, "clave": n, "nombre": nombres[n],
                       "pais": t.paises.get(n) or ((j.pais or c.PAIS) if j else sin_pais or c.PAIS), "pos": t.posiciones.get(n),
                       "rango": declarados.get(n, ""), "ganadas": ganadas[n], "juegos": juegos[n]})
    return salida

