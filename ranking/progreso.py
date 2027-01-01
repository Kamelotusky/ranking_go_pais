"""Evolución de cada jugador, torneo a torneo: consola y página HTML."""
from __future__ import annotations

import html
import json
from dataclasses import dataclass
from pathlib import Path

from . import config as c
from . import ambito, confianza, nueve, publicar
from .models import ErrorRanking, Jugador, Torneo
from .motor import Registro, normalizar
from .perfiles import InfoTorneo, Perfil
from .rating import rango_a_rating, rating_a_rango, redondear
from .reporte import meses_atras

PLANTILLA = Path(__file__).with_name("plantilla.html")


@dataclass
class Paso:
    """Resultado de un jugador en un torneo."""
    fecha: str
    torneo_id: str
    torneo: str
    antes: int
    despues: int
    rango: str
    victorias: int
    partidas: int
    nota: str
    posicion: int | None = None     # oficial; None si no hay resultados cargados
    participantes: int = 0
    ajuste: bool = False            # cambio de nivel manual, no un torneo

    @property
    def puesto(self) -> str:
        return f"{self.posicion}.º de {self.participantes}" if self.posicion else "-"


def historia(reg: Registro) -> dict[str, list[Paso]]:
    """ID de jugador -> sus torneos, del más antiguo al más reciente."""
    pasos: dict[str, list[Paso]] = {}
    for torneo in reg.torneos:
        tabla = reg.posiciones.get(torneo.id, {})
        # La última posición cuenta a quienes no se registraron (por ejemplo, "N N")
        total = max(len(tabla), *tabla.values(), 0)
        for x in torneo.cambios:
            notas = ["debut"] if x.debut else []
            if x.debut and reg.iniciales[x.jugador].origen == "corregido":
                notas.append("nivel inicial corregido")
            if x.reinicio is not None:
                notas.append(f"ascenso a {torneo.declarados.get(x.jugador, '')}".strip())
            pasos.setdefault(x.jugador, []).append(Paso(
                torneo.fecha.isoformat(), torneo.id, torneo.nombre, redondear(x.rating_antes),
                redondear(x.rating_despues), rating_a_rango(x.rating_despues),
                x.victorias, x.partidas, ", ".join(notas), tabla.get(x.jugador), total))
    for a in sorted(reg.ajustes, key=lambda a: a.fecha):
        nuevo, lista = rango_a_rating(a.rango), pasos.get(a.jugador, [])
        fecha = a.fecha.isoformat()
        lugar = next((n for n, p in enumerate(lista) if p.fecha >= fecha), len(lista))
        if lugar and a.rating_antes is not None and a.aplicar(a.rating_antes, nuevo) != a.rating_antes:
            lista.insert(lugar, Paso(fecha, "", "Ajuste de nivel", redondear(a.rating_antes),
                                     redondear(nuevo), rating_a_rango(nuevo), 0, 0,
                                     f"{'sube' if a.sube else 'baja'} a {a.rango}" + (f": {a.motivo}" if a.motivo else ""),
                                     ajuste=True))
    return pasos


def elegir(reg: Registro, texto: str) -> Jugador:
    """Encuentra a un jugador por ID, nombre completo o parte del nombre."""
    exacto = reg.buscar(texto)
    if exacto:
        return exacto
    palabras = normalizar(texto).split()
    posibles = [j for j in reg.jugadores.values()
                if palabras and all(p in normalizar(j.nombre) for p in palabras)]
    if not posibles:
        raise ErrorRanking(f"no hay ningún jugador que coincida con '{texto}'")
    if len(posibles) > 1:
        lista = "\n".join(f"  {j.id}  {j.nombre}" for j in posibles)
        raise ErrorRanking(f"'{texto}' coincide con varios jugadores; sé más específico:\n{lista}")
    return posibles[0]


def a_texto(jugador: Jugador, pasos: list[Paso]) -> str:
    if not pasos:
        return f"{jugador.nombre} ({jugador.id}) todavía no tiene torneos."
    ancho = max(6, *(len(p.torneo) for p in pasos))
    primero, ultimo = pasos[0], pasos[-1]
    mejor = max(pasos, key=lambda p: p.despues)
    cabecera = (f"{'Fecha':<10}  {'Torneo':<{ancho}}  Posición    Ganadas  Antes  Después   Var.  Rango")
    salida = [f"PROGRESO de {jugador.nombre} ({jugador.id})", cabecera, "-" * len(cabecera)]
    for p in pasos:
        salida.append(f"{p.fecha}  {p.torneo:<{ancho}}  {p.puesto:<10}  {'-' if p.ajuste else f'{p.victorias} de {p.partidas}':>7}  "
                      f"{p.antes:>5}  {p.despues:>7}  {_signo(p.despues - p.antes):>5}  "
                      f"{p.rango:>5}  {p.nota}".rstrip())
    con_puesto = [p for p in pasos if p.posicion]
    salida += ["", f"Torneos jugados: {sum(not p.ajuste for p in pasos)}",
               f"Inicio: {primero.antes} ({rating_a_rango(primero.antes)})   "
                   f"Actual: {ultimo.despues} ({ultimo.rango})   "
                   f"Cambio total: {_signo(ultimo.despues - primero.antes)}",
               f"Mejor rating: {mejor.despues} ({mejor.rango}), {mejor.torneo}, {mejor.fecha}"]
    if con_puesto:
        top = min(con_puesto, key=lambda p: (p.posicion, -p.participantes))
        salida.append(f"Mejor posición: {top.puesto}, {top.torneo}, {top.fecha}")
    return "\n".join(salida)


def _signo(n: int) -> str:
    return f"{n:+d}" if n else "0"


def resultados_torneo(reg: Registro, torneo: Torneo) -> list[dict]:
    """Tabla de un torneo en orden de posición; sin posiciones, por victorias."""
    tabla = reg.posiciones.get(torneo.id, {})
    cambios = {x.jugador: x for x in torneo.cambios}
    fila = {jid: n for n, jid in enumerate(tabla)}      # empates: orden del archivo

    def orden(jid: str) -> tuple:
        x = cambios.get(jid)
        return (tabla.get(jid, float("inf")), fila.get(jid, 0), -x.victorias if x else 0,
                -x.rating_antes if x else 0, reg.jugadores[jid].nombre)

    ids = sorted(cambios.keys() | tabla.keys(), key=orden)
    numero = {jid: n for n, jid in enumerate(ids, 1)}
    partidas: dict[str, list] = {jid: [] for jid in ids}
    for p in torneo.partidas:       # [número del rival, puntos (1, 0.5 o 0), hándicap]
        puntos_b = {"B": 1, "E": 0.5, "N": 0}[p.ganador]
        partidas[p.blancas].append([numero[p.negras], puntos_b, p.handicap])
        partidas[p.negras].append([numero[p.blancas], 1 - puntos_b, p.handicap])
    filas = []
    for jid in ids:
        x = cambios.get(jid)
        entrada = None if x is None else x.rating_antes if x.reinicio is None else x.reinicio
        filas.append({
            "id": jid, "nombre": reg.jugadores[jid].nombre, "pos": tabla.get(jid),
            "rango": torneo.declarados.get(jid)
            or ("" if entrada is None else rating_a_rango(entrada)),
            "pais": reg.jugadores[jid].pais or c.PAIS,
            "ganadas": x.victorias if x else 0, "juegos": partidas[jid],
            "antes": redondear(x.rating_antes) if x else None,
            "entrada": None if entrada is None else redondear(entrada),     # tras un ascenso
            "despues": redondear(x.rating_despues) if x else None})
    return filas


def con_sos(filas: list[dict]) -> list[dict]:
    """Agrega puntos, SOS y SOSOS calculados con las partidas del archivo.

    Puntos: victorias (empate = 0,5). SOS: suma de los puntos de los rivales.
    SOSOS: suma de los SOS de los rivales. Los byes no cuentan, porque no están en el
    archivo; en torneos McMahon pueden diferir del programa de emparejamiento.
    """
    puntos = [sum(g for _, g, _ in f["juegos"]) for f in filas]
    sos = [sum(puntos[n - 1] for n, _, _ in f["juegos"]) for f in filas]
    for i, f in enumerate(filas):
        f["puntos"], f["sos"] = puntos[i], sos[i]
        f["sosos"] = sum(sos[n - 1] for n, _, _ in f["juegos"])
    return filas


def con_oficial(filas: list[dict], oficiales: list[tuple[str, dict]], clave: str) -> bool:
    """Agrega a cada fila la tabla oficial del torneo, si está en el archivo de posiciones.

    Los N.º de rival de la tabla oficial (fila en el archivo) se traducen al N.º de la
    tabla de la página. Devuelve True si el torneo tiene tabla oficial.
    """
    if not oficiales:
        return False
    numero = {f[clave]: n for n, f in enumerate(filas, 1)}
    rival = {k: numero.get(jid, 0) for k, (jid, _) in enumerate(oficiales, 1)}
    por_jugador = dict(oficiales)
    for f in filas:
        datos = por_jugador.get(f[clave])
        if datos is not None:
            f["oficial"] = {**datos, "rondas": [[rival.get(n, 0) if n > 0 else n, *resto] for n, *resto in datos["rondas"]]}
    return True


def _perfil(p: Perfil | None) -> dict[str, str]:
    return {"club": p.club if p else "", "descripcion": p.descripcion if p else "",
            "foto": f"fotos/{p.foto}" if p and p.foto else ""}


def _torneo(reg: Registro, t: Torneo, clave: dict[str, str], info: InfoTorneo, ligas: list[tuple]) -> dict:
    filas = resultados_torneo(reg, t)
    if not con_oficial(filas, reg.oficiales.get(t.id, []), "id") and c.MOSTRAR_SOS:
        con_sos(filas)
    # Sin rondas cargadas: las partidas de quien más jugó (no cuenta byes ni ausencias)
    rondas = info.rondas or max((len(f["juegos"]) for f in filas), default=0)
    return {"id": t.id, "nombre": t.nombre, "fecha": t.fecha.isoformat(), "ciudad": info.ciudad,
            "rondas": rondas, "fotos": [f"fotos/{x}" for x in info.fotos], "tipo": info.tipo or ("Internacional" if ambito.equipos(t.nombre) else "Nacional"),
            "serie": (ambito.otro(t.nombre) or {}).get("id", ""), "tentativo": info.tentativo, "descripcion": info.descripcion, **ambito.liga(t.nombre, t.fecha, ligas), "filas": [{**f, "id": clave[f["id"]]} for f in filas]}


def _torneo9x9(reg: Registro, t: nueve.Torneo9x9, clave: dict[str, str], sin_pais: str = "") -> dict:
    filas = nueve.tabla(reg, t, sin_pais)
    if not con_oficial(filas, t.oficiales, "clave") and c.MOSTRAR_SOS and t.partidas:
        con_sos(filas)
    for f in filas:
        f.pop("clave")     # enlace a la ficha solo si el jugador está en el ranking
        f["id"] = clave.get(f.pop("jugador") or "", "")
    return {"id": t.id, "nombre": t.nombre, "fecha": t.fecha,
            "rondas": max((len(f["juegos"]) for f in filas), default=0), "filas": filas}


def a_html(reg: Registro, perfiles: dict[str, Perfil] | None = None,
           info: dict[str, InfoTorneo] | None = None,
           torneos_9x9: list[nueve.Torneo9x9] | None = None, ligas: list[tuple] | None = None,
           otros: list[tuple[nueve.Torneo9x9, dict]] | None = None,
           manuales: list[dict] | None = None, imagenes: dict[str, bytes] | None = None) -> str:
    """Página autónoma: no necesita internet; solo las fotos (fotos/) y los manuales (manuales/) van aparte."""
    perfiles, info = perfiles or {}, info or {}
    pasos = historia(reg)
    margen, margen_paso = confianza.calcular(reg)
    clave = {jid: f"j{n}" for n, jid in enumerate(reg.jugadores, 1)}
    orden = sorted(pasos, key=lambda i: (-reg.jugadores[i].rating, reg.jugadores[i].nombre))
    activos_desde = meses_atras(reg.torneos[-1].fecha, c.MESES_ACTIVO) if reg.torneos else ""
    datos = {
        "activosDesde": str(activos_desde),
        "mesesActivo": c.MESES_ACTIVO,
        "formula": {"beta": c.BETA_FACTOR, "tope": c.BETA_TOPE, "conDivisor": c.CON_DIVISOR, "conExponente": c.CON_EXPONENTE,
                    "bonusCentro": c.BONUS_CENTRO, "bonusEscala": c.BONUS_ESCALA, "bonusDivisor": c.BONUS_DIVISOR,
                    "minimo": c.RATING_MINIMO, "porRango": c.PUNTOS_POR_RANGO, "handicapMaximo": c.HANDICAP_MAXIMO},
        "actualizado": reg.torneos[-1].nombre if reg.torneos else "",
        "fecha": reg.torneos[-1].fecha.isoformat() if reg.torneos else "",
        "jugadores": [{"id": clave[i], "pos": n, "nombre": reg.jugadores[i].nombre,
                       "pais": reg.jugadores[i].pais or c.PAIS, "margen": margen.get(i, 0), "mujer": reg.jugadores[i].mujer,
                       **_perfil(perfiles.get(i)), "rangoInicial":
                       rating_a_rango(pasos[i][0].antes), "pasos": [{**vars(p), "margen": margen_paso.get((i, p.torneo_id))} for p in pasos[i]]}
                      for n, i in enumerate(orden, 1)],
        "torneos": [_torneo(reg, t, clave, info.get(t.id, InfoTorneo()), ligas or []) for t in reversed(reg.torneos)],
        "sitio": {"pais": c.PAIS, "nombre": c.NOMBRE_PAIS, "gentilicio": c.GENTILICIO, "titulo": c.TITULO,
                  "equipos": c.LIGA_EQUIPOS, "porQueInternacionales": c.POR_QUE_INTERNACIONALES},
        "clases": [{"id": x["id"], "nombre": x["nombre"], "texto": x.get("texto", ""), "porQue": x.get("por_que", ""),
                    "algunas": bool(x.get("algunas_cuentan"))} for x in c.OTROS_TORNEOS],
        "autor": {"nombre": c.AUTOR, "desde": c.AUTOR_DESDE, "correo": c.CONTACTO},
        "manuales": [{"url": f"manuales/{m['archivo']}", "titulo": m["titulo"], "para": m["para"],
                      "bytes": len(m["datos"])} for m in manuales or []],
        "torneos9x9": [_torneo9x9(reg, t, {i: clave[i] for i in pasos}) for t in torneos_9x9 or []],
        "internacionales": [{**(x := _torneo9x9(reg, t, {i: clave[i] for i in pasos}, "XX")), **d, "rondas": d["rondas"] or x["rondas"]}
                            for t, d in otros or []],
    }
    # "<" escapado: un nombre nunca puede cerrar la etiqueta <script>
    texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    pagina = PLANTILLA.read_text(encoding="utf-8").replace("{{TITULO}}", html.escape(c.TITULO))
    pagina = pagina.replace("{{COMPARTIR}}", publicar.etiquetas(imagenes or {}), 1)
    pagina = pagina.replace("{{ICONO}}", publicar.logo(imagenes or {}), 1)
    return pagina.replace("/*DATOS*/null", texto, 1)
