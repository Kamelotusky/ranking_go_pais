"""Los 'otros_torneos' de pais.json (KPMC, WAGC...): se muestran en la página, pero no cuentan para el ranking.

torneos_internacionales/        partidas, con el mismo formato que torneos/
resultados_internacionales/     posiciones, con el mismo formato que resultados/ y el país de cada uno;
                                acepta torneos sin partidas y una columna "rango"
internacionales.csv             opcional: torneo;fecha;ciudad;rondas;tentativo;jugadores;nota
                                jugadores: cuántos hubo, si la tabla está incompleta

Si algunas ediciones cuentan ("algunas_cuentan"), esas van en torneos/ y no aquí; la página reúne todas.

Se leen igual que los torneos 9x9: no pasan por el motor de rating ni se guardan en el historial.
"""
from __future__ import annotations

from pathlib import Path

from . import ambito, nueve
from .models import ErrorRanking
from .motor import Registro, id_torneo, normalizar
from .storage import leer_csv, leer_fecha

CARPETA = "torneos_internacionales"
RESULTADOS = "resultados_internacionales"
CLAVE = "internacional"

def cargar(carpeta: Path, reg: Registro) -> list[tuple[nueve.Torneo9x9, dict]]:
    """Cada torneo con sus datos (clase, ciudad, rondas, tentativo, inscritos, nota), del más reciente al más antiguo."""
    extra: dict[str, dict] = {}
    tabla = carpeta / "internacionales.csv"
    if tabla.exists():
        try:
            for linea, f in leer_csv(tabla, ["torneo", "fecha"])[0]:
                try:
                    tid = f"{CLAVE}_" + id_torneo(f["torneo"], leer_fecha(f["fecha"]))
                except ValueError as e:
                    reg.avisos.append(f"internacionales.csv, línea {linea}: {e}")
                    continue
                rondas, inscritos = f.get("rondas") or "", f.get("jugadores") or ""
                extra[tid] = {"ciudad": f.get("ciudad") or "", "rondas": int(rondas) if rondas.isdecimal() else 0,
                              "tentativo": normalizar(f.get("tentativo") or "") in ("si", "s", "x", "1"),
                              "inscritos": int(inscritos) if inscritos.isdecimal() else 0, "nota": f.get("nota") or ""}
        except ErrorRanking as e:
            reg.avisos.append(str(e))
    salida = []
    for t in nueve.cargar(carpeta, reg, CARPETA, RESULTADOS, CLAVE, solo_tabla=True):
        if serie := ambito.otro(t.nombre):
            salida.append((t, {"ciudad": "", "rondas": 0, "tentativo": False, "inscritos": 0, "nota": "", **extra.get(t.id, {}), "clase": serie["id"]}))
        else:
            reg.avisos.append(f"{CLAVE}: '{t.nombre}' no se muestra: su nombre no calza con ninguno de los 'otros_torneos' de pais.json")
    return salida
