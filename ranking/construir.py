"""Arma el ranking completo desde los archivos. No guarda nada intermedio: siempre parte de cero.

Por eso basta con corregir un archivo y volver a ejecutar, y dos personas con los mismos
archivos obtienen siempre el mismo resultado.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from . import ambito, egd, resultados
from . import config as c
from . import rating as rt
from .models import Ajuste, ErrorRanking, FilaPartida, Inicial, TorneoLeido
from .motor import Registro, id_torneo, normalizar
from .pais_codigo import codigo
from .storage import leer_csv, leer_fecha, leer_texto, leer_torneos

CARPETAS = ("torneos", "ligas")


def _tabla(carpeta: Path, nombre: str, columnas: list[str], reg: Registro) -> list[tuple[int, dict]]:
    ruta = carpeta / nombre
    return leer_csv(ruta, columnas)[0] if ruta.exists() else []


def _de_egd(carpeta: Path, leidos: list[TorneoLeido], errores: list[str]) -> list[egd.Archivo]:
    """Torneos en el formato de la EGD (.h9). Necesita los nombres ya conocidos para ordenar apellido y nombre."""
    conocidos = [n for t in leidos for f in t.filas for n in (f.blancas, f.negras)]
    for tabla in ("perfiles/perfiles.csv", "paises.csv", "ajustes.csv"):
        conocidos += [f["jugador"] for _, f in _tabla(carpeta, tabla, ["jugador"], None)]
    # Un mismo nombre puede venir con y sin tildes: basta la primera forma
    nombres = {normalizar(n): n for n in reversed(conocidos)}
    salida = []
    for sub in CARPETAS:
        base = carpeta / sub
        for archivo in sorted(x for x in base.iterdir() if x.suffix.lower() in egd.EXTENSIONES) if base.is_dir() else []:
            try:
                a = egd.leer(leer_texto(archivo), archivo.name, nombres.values())
                juegos = egd.partidas(a)
                if not juegos:
                    raise ErrorRanking(f"{archivo.name}: no tiene ninguna partida jugada")
            except ErrorRanking as e:
                errores.append(f"en la carpeta {sub}/, {e}")
                continue
            for f in a.filas:
                nombres.setdefault(normalizar(f.nombre), f.nombre)
            leidos.append(TorneoLeido(a.nombre, a.fecha, archivo.name, [
                FilaPartida(f"{archivo.name}, partida {i}", *x[2:]) for i, x in enumerate(juegos, 1)]))
            a.archivo = archivo.name
            salida.append(a)
    return salida


def armar(carpeta: Path) -> Registro:
    reg = Registro()
    for _, f in _tabla(carpeta, "distintos.csv", ["jugador", "otro"], reg):
        reg.distintos.add(frozenset((normalizar(f["jugador"]), normalizar(f["otro"]))))
    leidos, errores = [], []
    for sub in CARPETAS:
        base = carpeta / sub
        for archivo in sorted(x for x in base.iterdir() if x.suffix.lower() in (".csv", ".json")) if base.is_dir() else []:
            try:
                torneos, avisos = leer_torneos(archivo)
                leidos += torneos
                reg.avisos += avisos
            except ErrorRanking as e:
                errores.append(f"en la carpeta {sub}/, {e}")
    de_egd = _de_egd(carpeta, leidos, errores)
    if errores:
        raise ErrorRanking("\n".join(errores))
    tipos, cuentan = ambito.tipos(carpeta), []
    for a in de_egd:
        reg.avisos += a.avisos
        if a.pais not in ("", c.PAIS):          # el archivo dice que se jugó en otro país
            tipos[a.id] = tipos.get(a.id) or "Internacional"
    for t in leidos:
        if motivo := ambito.motivo_exclusion(t.nombre, tipos.get(id_torneo(t.nombre, t.fecha), "")):
            reg.avisos.append(f"NO CUENTA: '{t.nombre}' ({t.fecha}): {motivo}")
        else:
            cuentan.append(t)
    reg.incorporar(cuentan)
    _ajustes(carpeta, reg)
    _paises(carpeta, reg)
    _jugadoras(carpeta, reg)
    for a in de_egd:
        if otro := egd.ya_cargado(a, reg):
            raise ErrorRanking(f"{a.archivo}: '{a.nombre}' ({a.fecha}) tiene las mismas partidas que '{otro.nombre}' ({otro.fecha}). "
                               "Deja uno solo de los dos, para no contarlo dos veces")
    reg.de_egd = {a.id: a for a in de_egd if a.id in {t.id for t in reg.torneos}}
    resultados.cargar(carpeta / "resultados", reg, [
        (a.archivo, [dict(zip(egd.COLUMNAS_POSICIONES, map(str, f))) for f in egd.posiciones(a)]) for a in reg.de_egd.values()])
    return reg


def _jugadoras(carpeta: Path, reg: Registro) -> None:
    for linea, f in _tabla(carpeta, "jugadoras.csv", ["jugador"], reg):
        try:
            jugador = reg.buscar(f["jugador"])
        except ErrorRanking as e:
            reg.avisos.append(f"JUGADORAS: jugadoras.csv, línea {linea}: {e}")
            continue
        if jugador:
            jugador.mujer = True
        else:
            reg.avisos.append(f"JUGADORAS: jugadoras.csv, línea {linea}: '{f['jugador']}' no está registrada")


def _paises(carpeta: Path, reg: Registro) -> None:
    for linea, f in _tabla(carpeta, "paises.csv", ["jugador", "pais"], reg):
        donde = f"PAISES: paises.csv, línea {linea}"
        try:
            jugador, pais = reg.buscar(f["jugador"]), codigo(f["pais"])
        except (ValueError, ErrorRanking) as e:
            reg.avisos.append(f"{donde}: {e}")
            continue
        if jugador is None:
            reg.avisos.append(f"{donde}: '{f['jugador']}' no ha jugado ningún torneo que cuente")
        elif pais:
            jugador.pais = pais


def _ajustes(carpeta: Path, reg: Registro) -> None:
    """ajustes.csv: niveles corregidos a mano. Sin fecha, corrige el nivel desde el debut."""
    pendientes = []
    for linea, f in _tabla(carpeta, "ajustes.csv", ["jugador", "rango", "fecha"], reg):
        donde = f"ajustes.csv, línea {linea}"
        try:
            jugador, rango = reg.buscar(f["jugador"]), rt.normalizar_rango(f["rango"])
            fecha = leer_fecha(f["fecha"]) if f["fecha"] else None
        except (ValueError, ErrorRanking) as e:
            raise ErrorRanking(f"{donde}: {e}") from None
        if jugador is None:
            raise ErrorRanking(f"{donde}: '{f['jugador']}' no ha jugado ningún torneo que cuente")
        pendientes.append((fecha or date.min, donde, jugador, rango, fecha, f.get("motivo", "")))
    for _, donde, jugador, rango, fecha, motivo in sorted(pendientes, key=lambda x: x[0]):
        nuevo = rt.rango_a_rating(rango)
        if fecha is None:
            reg.iniciales[jugador.id] = Inicial(nuevo, 0, "corregido")
        else:
            antes = [x.rating_despues for t in reg.torneos if t.fecha < fecha for x in t.cambios if x.jugador == jugador.id]
            if not antes:
                raise ErrorRanking(f"{donde}: {jugador.nombre} no había jugado antes de esa fecha; deja la fecha "
                                   "vacía para corregir su nivel desde el debut")
            reg.ajustes.append(Ajuste(jugador.id, fecha, rango, motivo, sube=nuevo > antes[-1]))
        reg.recalcular()
