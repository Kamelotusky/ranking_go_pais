"""Lectura, validación y escritura de archivos CSV y JSON."""
from __future__ import annotations

import csv
import io
import json
import os
from datetime import date, datetime
from pathlib import Path

from . import config as c
from . import rating as rt
from .models import ErrorRanking, FilaPartida, TorneoLeido
from .motor import normalizar

COLUMNAS_TORNEO = ["torneo", "fecha", "blancas", "negras", "handicap", "ganador"]


# --- Utilidades -----------------------------------------------------------

def leer_texto(ruta: Path) -> str:
    try:
        datos = ruta.read_bytes()
    except OSError as e:
        raise ErrorRanking(f"no se pudo leer {ruta}: {e.strerror}") from None
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        return datos.decode("cp1252", errors="replace")     # CSV guardado por Excel


def leer_csv(ruta: Path, obligatorias: list[str]) -> tuple[list[tuple[int, dict]], str]:
    """Devuelve [(número de línea, fila)] y el separador detectado."""
    texto = leer_texto(ruta)
    cabecera = texto.split("\n", 1)[0]
    separador = ";" if cabecera.count(";") > cabecera.count(",") else ","
    lector = csv.DictReader(io.StringIO(texto, newline=""), delimiter=separador)
    lector.fieldnames = [normalizar(n or "") for n in lector.fieldnames or []]
    faltan = [n for n in obligatorias if n not in lector.fieldnames]
    if faltan:
        raise ErrorRanking(f"{ruta.name}: faltan las columnas {', '.join(faltan)}")
    filas = []
    for fila in lector:
        limpia = {k: (v or "").strip() for k, v in fila.items() if isinstance(k, str) and k}
        if any(limpia.values()):
            filas.append((lector.line_num, limpia))
    return filas, separador


def escribir(ruta: Path, texto: str, bom: bool = False) -> None:
    """Escritura atómica: un corte a mitad de camino no daña el archivo anterior."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_text(texto, encoding="utf-8-sig" if bom else "utf-8", newline="")
    os.replace(temporal, ruta)


def a_csv(columnas: list[str], filas: list[list], separador: str) -> str:
    salida = io.StringIO(newline="")
    escritor = csv.writer(salida, delimiter=separador)
    escritor.writerow(columnas)
    escritor.writerows(filas)
    return salida.getvalue()


def leer_fecha(texto: str) -> date:
    for formato in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto.strip(), formato).date()
        except ValueError:
            pass
    raise ValueError(f"fecha no válida: '{texto}' (usa AAAA-MM-DD)")


# --- Torneos de entrada ---------------------------------------------------

def _validar_fila(ubicacion: str, f: dict) -> FilaPartida:
    texto = {k: "" if v is None else str(v).strip() for k, v in f.items()}
    for lado in ("blancas", "negras"):
        if not texto.get(lado):
            raise ValueError(f"falta el jugador con {lado}")
    ganador = texto.get("ganador", "").upper()
    if ganador not in ("B", "N", "E"):
        raise ValueError(f"ganador no válido: '{ganador}' (B = Blancas, N = Negras, E = empate)")
    crudo = texto.get("handicap") or "0"
    if not crudo.isdecimal() or int(crudo) > c.HANDICAP_MAXIMO:
        raise ValueError(f"hándicap no válido: '{crudo}' (0 a {c.HANDICAP_MAXIMO})")
    rangos = [rt.normalizar_rango(r) if (r := texto.get(k, "")) else ""
              for k in ("rango_blancas", "rango_negras")]
    return FilaPartida(ubicacion, texto["blancas"], texto["negras"],
                       int(crudo), ganador, *rangos)


def leer_torneos(ruta: Path, omitir_invalidas: bool = False
                 ) -> tuple[list[TorneoLeido], list[str]]:
    """Lee un CSV o JSON con uno o más torneos. Devuelve también los avisos.

    Reúne todos los errores del archivo antes de fallar, para corregirlos juntos.
    """
    crudas: list[tuple[str, object, object, dict]] = []
    if ruta.suffix.lower() == ".csv":
        for linea, f in leer_csv(ruta, COLUMNAS_TORNEO)[0]:
            crudas.append((f"{ruta.name}, línea {linea}", f["torneo"], f["fecha"], f))
    elif ruta.suffix.lower() == ".json":
        try:
            datos = json.loads(leer_texto(ruta))
            for t in datos if isinstance(datos, list) else [datos]:
                for i, p in enumerate(t["partidas"], 1):
                    crudas.append((f"{ruta.name}, {t['torneo']}, partida {i}",
                                   t["torneo"], t["fecha"], dict(p)))
        except json.JSONDecodeError as e:
            raise ErrorRanking(f"{ruta.name}: JSON mal formado ({e})") from None
        except (KeyError, TypeError, ValueError) as e:
            raise ErrorRanking(f"{ruta.name}: estructura incorrecta; se espera torneo, "
                               f"fecha y partidas ({e})") from None
    else:
        raise ErrorRanking(f"{ruta.name}: formato no admitido (usa .csv o .json)")
    if not crudas:
        raise ErrorRanking(f"{ruta.name}: no contiene partidas")

    torneos: dict[tuple, TorneoLeido] = {}
    graves, invalidas, avisos = [], [], []
    for ubicacion, nombre, fecha, f in crudas:
        nombre = " ".join(str(nombre or "").split())
        try:
            if not nombre:
                raise ValueError("falta el nombre del torneo")
            dia = leer_fecha(str(fecha or ""))
        except ValueError as e:
            graves.append(f"{ubicacion}: {e}")
            continue
        torneo = torneos.setdefault((normalizar(nombre), dia),
                                    TorneoLeido(nombre, dia, ruta.name))
        try:
            fila = _validar_fila(ubicacion, f)
        except ValueError as e:
            invalidas.append(f"{ubicacion}: {e}")
            continue
        clave = (normalizar(fila.blancas), normalizar(fila.negras), fila.handicap, fila.ganador)
        if any(clave == (normalizar(x.blancas), normalizar(x.negras), x.handicap, x.ganador)
               for x in torneo.filas):
            avisos.append(f"PARTIDA REPETIDA: {ubicacion}; se cuenta igual, "
                          "revisa que no sea un error de copia")
        torneo.filas.append(fila)
    if graves or (invalidas and not omitir_invalidas):
        raise ErrorRanking("\n  ".join(["corrige estas líneas:",
                                        *graves, *invalidas]))
    avisos += [f"PARTIDA OMITIDA: {x}" for x in invalidas]
    return [t for t in torneos.values() if t.filas], avisos
