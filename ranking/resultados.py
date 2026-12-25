"""Posiciones oficiales de cada torneo (carpeta resultados/).

Son solo informativas: no influyen en el rating. Por eso un error aquí genera
un aviso y nunca detiene el cálculo.
"""
from __future__ import annotations

import re
from pathlib import Path

from .models import ErrorRanking
from .motor import Registro, id_torneo, normalizar
from .pais_codigo import codigo
from .storage import leer_csv, leer_fecha

COLUMNAS = ["torneo", "fecha", "posicion", "jugador"]
# Columnas opcionales con la tabla oficial del torneo (por ejemplo, de OpenGotha)
OPCIONALES = ["puntos", "mms", "sos", "sosos", "rondas"]
_RONDA = re.compile(r"^(\d+|nn)([+=?-])(!?)$", re.IGNORECASE)


def oficial(f: dict) -> dict | None:
    """Puntos, MMS, SOS, SOSOS y rondas oficiales de una fila; None si no trae ninguno.

    En rondas, cada ronda es el N.º del rival (la fila del jugador en el archivo,
    contando desde 1) seguido de + (ganó), - (perdió), = (empató) o ? (sin resultado);
    0 significa que no hubo partida: 0+ es un bye y 0- una ronda que no jugó. NN es un
    rival sin registro (comodín). Un ! al final marca una victoria o derrota por no
    presentación. Se guarda [rival, puntos] o [rival, puntos, "!"]; rival -1 es NN y
    puntos None, sin resultado.
    """
    if not any((f.get(k) or "").strip() for k in OPCIONALES):
        return None
    datos: dict = {}
    for k in ("puntos", "mms", "sos", "sosos"):
        texto = (f.get(k) or "").strip().replace(",", ".").replace("½", ".5")
        if texto.startswith("."):
            texto = "0" + texto
        if texto:
            try:
                datos[k] = float(texto)
            except ValueError:
                raise ValueError(f"{k} no válido: '{f.get(k)}'") from None
            if datos[k].is_integer():
                datos[k] = int(datos[k])
    rondas = []
    for r in (f.get("rondas") or "").split():
        m = _RONDA.match(re.sub(r"/?[bw]\d+$", "", r))      # sin el color de OpenGotha (/b0, !w0)
        if not m:
            raise ValueError(f"ronda no válida: '{r}' (ejemplos: 12+, 3-, 0+ para un bye, NN+, 5+!)")
        rival = -1 if m.group(1).lower() == "nn" else int(m.group(1))
        ronda = [rival, {"+": 1, "=": 0.5, "-": 0, "?": None}[m.group(2)]]
        if m.group(3):
            ronda.append("!")
        rondas.append(ronda)
    datos["rondas"] = rondas
    return datos


def _clave(f: dict) -> tuple:
    try:
        return normalizar(f["torneo"]), leer_fecha(f["fecha"])
    except ValueError:
        return normalizar(f["torneo"]), f["fecha"]


def cargar(carpeta: Path, reg: Registro, extra: list[tuple[str, list[dict]]] = []) -> None:
    """Lee todos los CSV de la carpeta y los asocia con los torneos.

    `extra` son tablas de otros archivos (.h9): se usan si el torneo no tiene CSV propio.
    """
    reg.posiciones.clear()
    reg.oficiales.clear()
    procesados = {t.id for t in reg.torneos}
    pendientes: set[str] = set()
    tablas = []
    for archivo in sorted(x for x in carpeta.iterdir() if x.suffix.lower() == ".csv") if carpeta.is_dir() else []:
        try:
            tablas.append((archivo.name, leer_csv(archivo, COLUMNAS)[0]))
        except ErrorRanking as e:
            reg.avisos.append(f"RESULTADOS: {e}")
    con_csv = {_clave(f) for _, filas in tablas for _, f in filas}
    tablas += [(n, list(enumerate(filas, 1))) for n, filas in extra
               if _clave(filas[0]) not in con_csv]      # manda el CSV de resultados/
    for nombre, filas in tablas:
        for linea, f in filas:
            donde = f"RESULTADOS: {nombre}, línea {linea}"
            try:
                tid = id_torneo(f["torneo"], leer_fecha(f["fecha"]))
                if not f["posicion"].isdecimal() or int(f["posicion"]) < 1:
                    raise ValueError(f"posición no válida: '{f['posicion']}'")
                if tid not in procesados:
                    pendientes.add(f"{nombre}: '{f['torneo']}' ({f['fecha']})")
                    continue
                jugador = reg.buscar(f["jugador"])
                if jugador is None:
                    raise ValueError(f"'{f['jugador']}' no está registrado; "
                                     "revisa que el nombre sea igual al del torneo")
                datos = oficial(f)
            except (ValueError, ErrorRanking) as e:
                reg.avisos.append(f"{donde}: {e}")
                continue
            if not jugador.pais:        # columna opcional, útil para debutantes
                try:
                    jugador.pais = codigo(f.get("pais", ""))
                except ValueError as e:
                    reg.avisos.append(f"{donde}: {e}")
            if datos is not None:
                reg.oficiales.setdefault(tid, []).append((jugador.id, datos))
            tabla = reg.posiciones.setdefault(tid, {})
            posicion = int(f["posicion"])
            if tabla.setdefault(jugador.id, posicion) != posicion:
                reg.avisos.append(f"{donde}: {jugador.nombre} ya tenía la posición "
                                  f"{tabla[jugador.id]} en ese torneo")
    for texto in sorted(pendientes):
        reg.avisos.append(f"RESULTADOS: {texto} no corresponde a ningún torneo de torneos/ o ligas/; "
                          "el nombre y la fecha deben ser iguales")
