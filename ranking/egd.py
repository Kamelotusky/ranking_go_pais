"""Formato de torneos de la European Go Database (EGD), el que exporta OpenGotha (.h9).

Una línea por jugador: lugar, apellido y nombre, rango, país, club, criterios de desempate y una
columna por ronda ("5+" = ganó al jugador N.º 5; "5+/w2" = además, con Blancas y 2 piedras de hándicap).
Los datos del torneo van en líneas que parten con punto y coma: "; EV[Nombre]".
"""
from __future__ import annotations

import random
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from . import config as c
from . import rating as rt
from .models import ErrorRanking, Torneo
from .motor import Registro, id_torneo, normalizar
from .pais_codigo import codigo
from .storage import leer_fecha

RECONSTRUIDAS = "rondas reconstruidas"      # comentario de los archivos que no traen las rondas verdaderas
EXTENSIONES = {f".h{n}" for n in range(10)}
COLUMNAS_POSICIONES = ["torneo", "fecha", "posicion", "jugador", "pais", "puntos", "mms", "sos", "sosos", "rondas"]
_DATO = re.compile(r"^\s*;\s*([A-Z]{2})\s*\[(.*?)\]\s*$")
_LINEA = re.compile(r"^\s*(?:(\d+)\s+)?([^\W\d].*?)\s+(\d{1,2}\s*[kdpKDP])(?:\s+(.*))?$")
_RONDA = re.compile(r"^(\d+)([+=?-])(!?)(?:/([bwBW])(\d?))?(!?)$")
_NUMERO = re.compile(r"^-?\d+(?:[.,]\d+)?½?$|^½$")
_CRITERIO = re.compile(r"SOSOS|SODOS|SOSM\d?|SOS|MMS|NBW|[A-Z]+")
_CABECERA = re.compile(r"\s*;\s*\S+\s+(?:Name|Nombre|Jugador)\b.*?\bClub\b\s*(.*)$", re.IGNORECASE)     # "; Pl Name Rk Co Club MMS SOS SOSOS"
_PARTICULAS = {"de", "del", "la", "las", "los", "san", "van", "von", "da", "dos", "di"}


@dataclass
class Ronda:
    rival: int | None               # fila del rival, desde 0; None: no hubo partida
    resultado: str                  # + = - ?
    ausente: bool = False           # victoria o derrota por no presentación
    color: str = ""                 # "b" o "w"; vacío si el archivo no lo dice
    handicap: int | None = None


@dataclass
class Fila:
    posicion: int
    nombre: str
    rango: str
    pais: str = ""
    criterios: dict[str, str] = field(default_factory=dict)
    rondas: list[Ronda] = field(default_factory=list)


@dataclass
class Archivo:
    nombre: str
    fecha: date
    ciudad: str
    pais: str                       # país donde se jugó, si el archivo lo dice
    filas: list[Fila]
    avisos: list[str]
    reconstruidas: bool = False     # las rondas no son las verdaderas: no se muestran
    archivo: str = ""

    @property
    def id(self) -> str:
        return id_torneo(self.nombre, self.fecha)


# --- Lectura --------------------------------------------------------------

def _palabras(nombre: str) -> tuple[str, ...]:
    return tuple(sorted(re.findall(r"[^\W_]+", normalizar(nombre))))


def _claves(nombres) -> dict[tuple[str, ...], str]:
    """Nombre del ranking según sus palabras, sin importar el orden. Omite los ambiguos."""
    salida: dict[tuple[str, ...], str] = {}
    for n in nombres:
        clave = _palabras(n)
        salida[clave] = n if salida.get(clave, n) == n else ""
    return {k: v for k, v in salida.items() if v}


def _nombre(texto: str, claves: dict[tuple[str, ...], str]) -> tuple[str, bool]:
    """'Rojas Ana' -> 'Ana Rojas', como está en el ranking. El segundo valor dice si hubo que adivinar."""
    partes = texto.split()
    if conocido := claves.get(_palabras(texto)):
        return conocido, False
    claro = len(partes) < 3 or "_" in partes[0]      # sin guion bajo no se sabe dónde termina el apellido
    corte = 1 if claro or len(partes) == 3 else 2
    return " ".join(partes[corte:] + partes[:corte]).replace("_", " "), not claro


def _grado(rango: str) -> int:
    n = int(rango[:-1])
    return -n if rango[-1] == "k" else n - 1 if rango[-1] == "d" else 8


def leer(texto: str, archivo: str, conocidos=(), nombre: str = "", fecha: date | None = None) -> Archivo:
    """Lee un archivo de la EGD. Reúne todos los errores antes de fallar."""
    datos: dict[str, str] = {}
    reconstruidas = False
    criterios: list[str] = []
    errores: list[str] = []
    avisos: list[str] = []
    crudas: list[tuple[int, re.Match]] = []
    for n, linea in enumerate(texto.splitlines(), 1):
        if m := _DATO.match(linea):
            datos.setdefault(m[1], m[2].strip())
            continue
        if linea.lstrip().startswith(";"):
            reconstruidas = reconstruidas or RECONSTRUIDAS in normalizar(linea)
            if m := _CABECERA.match(linea):
                criterios = [x.lower() for x in _CRITERIO.findall(m[1].upper())]
            continue
        linea = linea.split(";")[0]
        if not linea.strip():
            continue
        if m := _LINEA.match(linea):
            crudas.append((n, m))
        else:
            errores.append(f"línea {n}: no se reconoce; se espera lugar, nombre, rango, país, club y rondas")
    nombre = " ".join((nombre or datos.get("EV", "")).split())
    if not nombre:
        errores.append('falta el nombre del torneo: agrega al inicio una línea como ; EV[Copa Apertura]')
    if fecha is None:
        try:
            fecha = leer_fecha(datos.get("DT", "").split(",")[0])
        except ValueError:
            errores.append("falta la fecha del torneo o no es válida: agrega al inicio una línea como ; DT[2027-03-13]")
    if fecha and (otros := set(re.findall(r"\b(?:19|20)\d\d\b", nombre))) and str(fecha.year) not in otros:
        avisos.append(f"REVISAR FECHA: '{nombre}' tiene fecha {fecha}. Si está mal, corrige la línea DT del archivo")
    pais, _, ciudad = datos.get("PC", "").partition(",")
    pais, ciudad = pais.strip(), ciudad.strip()
    if normalizar(ciudad) == "location name":            # texto que OpenGotha trae por defecto
        ciudad = ""
    try:
        pais = codigo(pais)
    except ValueError:
        pais, ciudad = "", ciudad or pais
    m = re.search(r"\d", datos.get("HA", "")) or re.search(r"\.h(\d)$", archivo.lower())
    reduccion = int(m[m.lastindex or 0]) if m else 9

    claves, filas, numeros, sueltas = _claves(conocidos), [], {}, []
    sin_titulo = False
    for n, m in crudas:
        ultimo = max(numeros, default=0)
        lugar = int(m[1]) if m[1] else 0
        numeros[lugar if lugar > ultimo else ultimo + 1] = len(filas)
        posicion = lugar or (filas[-1].posicion if filas else 1)
        limpio, dudoso = _nombre(m[2], claves)
        if dudoso:
            avisos.append(f"NOMBRE POR REVISAR: '{m[2]}' quedó como '{limpio}'")
        try:
            rango = rt.normalizar_rango(m[3].replace(" ", ""))
        except ValueError as e:
            errores.append(f"línea {n}: {e}")
            continue
        fila = Fila(posicion, limpio, rango)
        resto, rondas = (m[4] or "").split(), []
        while resto and _RONDA.match(resto[-1]):
            rondas.insert(0, resto.pop())
        if resto and re.fullmatch(r"[A-Za-z]{2}", resto[0]):
            fila.pais = codigo(resto.pop(0))
        valores = []
        while resto and _NUMERO.match(resto[-1]):
            valores.insert(0, resto.pop())
        fila.criterios = dict(zip(criterios, valores))
        sin_titulo = sin_titulo or bool(valores and not criterios)
        if any(x[:1].isdigit() and x[-1:] in "+-=" for x in resto):
            errores.append(f"línea {n}: hay una ronda que no se reconoce en '{' '.join(resto)}'")
        filas.append(fila)
        sueltas.append((n, rondas))
    if sin_titulo and not reconstruidas:
        avisos.append("DESEMPATES: el archivo no dice qué es cada columna (MMS, SOS, SOSOS) y no se muestran; "
                      "falta la línea ; Pl Name Rk Co Club MMS SOS SOSOS")
    if not filas and not errores:
        errores.append("no tiene jugadores")
    if len({len(r) for _, r in sueltas}) > 1:
        cuantas = max(len(r) for _, r in sueltas)
        errores += [f"línea {n}: tiene {len(r)} rondas y otros jugadores tienen {cuantas}" for n, r in sueltas if len(r) != cuantas]
    elif sueltas and not sueltas[0][1]:
        errores.append("no tiene los resultados de las rondas")
    vistos: dict[str, int] = {}
    for (n, rondas), fila in zip(sueltas, filas):
        if (clave := normalizar(fila.nombre)) in vistos:
            errores.append(f"línea {n}: {fila.nombre} ya está en la línea {vistos[clave]}")
        vistos.setdefault(clave, n)
        for i, r in enumerate(rondas, 1):
            m = _RONDA.match(r)
            numero = int(m[1])
            if numero and numero not in numeros:
                errores.append(f"línea {n}, ronda {i}: no hay un jugador N.º {numero}")
            fila.rondas.append(Ronda(numeros.get(numero) if numero else None, m[2], bool(m[3] or m[6]), (m[4] or "").lower(),
                                     int(m[5] or 0) if m[4] else None))
    if errores:
        raise ErrorRanking("\n  ".join([f"{archivo}: corrige lo siguiente:", *errores]))
    _comprobar(filas, archivo)
    sin_color = [r for f in filas for r in f.rondas if r.rival is not None and not r.color]
    if sin_color and reduccion < 9:
        for f in filas:
            for r in f.rondas:
                if r.rival is not None and not r.color:
                    dif = _grado(f.rango) - _grado(filas[r.rival].rango)
                    r.handicap = min(max(0, abs(dif) - reduccion), c.HANDICAP_MAXIMO)
                    r.color = ("w" if dif > 0 else "b") if r.handicap else ""
        if any(r.handicap for r in sin_color):
            avisos.append(f"HÁNDICAP: el archivo no lo trae partida por partida; se calculó como la diferencia de rango menos {reduccion}")
    return Archivo(nombre, fecha, ciudad, pais, filas, avisos, reconstruidas)


def _comprobar(filas: list[Fila], archivo: str) -> None:
    """Cada partida aparece en las líneas de los dos jugadores: deben decir lo mismo."""
    errores = []
    contrario = {"+": "-", "-": "+", "=": "=", "?": "?"}
    for i, f in enumerate(filas):
        for k, r in enumerate(f.rondas):
            if r.rival is None or (r.rival > i and filas[r.rival].rondas[k].rival == i):
                continue        # la revisa el rival, más abajo
            otro = filas[r.rival]
            o = otro.rondas[k]
            donde = f"ronda {k + 1}, {f.nombre} y {otro.nombre}"
            if r.rival == i or o.rival != i:
                errores.append(f"{donde}: solo aparece en la línea de {f.nombre}")
            elif o.resultado != contrario[r.resultado]:
                errores.append(f"{donde}: los resultados no calzan ({r.resultado} y {o.resultado})")
            elif r.color and o.color and (r.color == o.color or r.handicap != o.handicap):
                errores.append(f"{donde}: los colores o el hándicap no calzan")
    if errores:
        raise ErrorRanking("\n  ".join([f"{archivo}: corrige lo siguiente:", *errores]))


def partidas(a: Archivo) -> list[list]:
    """Filas para torneos/. No incluye byes, ausencias ni partidas sin resultado."""
    salida, dia = [], a.fecha.isoformat()
    for k in range(len(a.filas[0].rondas)):
        for i, f in enumerate(a.filas):
            r = f.rondas[k]
            if r.rival is None or r.rival < i or r.ausente or r.resultado == "?":
                continue
            otro, o = a.filas[r.rival], a.filas[r.rival].rondas[k]
            if o.ausente:
                continue
            handicap = r.handicap if r.handicap is not None else o.handicap or 0
            if handicap > c.HANDICAP_MAXIMO:
                raise ErrorRanking(f"ronda {k + 1}, {f.nombre}: hándicap mayor que {c.HANDICAP_MAXIMO}")
            color = r.color or {"b": "w", "w": "b", "": "w"}[o.color]      # sin dato: Blancas el mejor ubicado
            gano = {"+": 1, "=": 0, "-": -1}[r.resultado] * (1 if color == "w" else -1)
            blancas, negras = (f, otro) if color == "w" else (otro, f)
            salida.append([a.nombre, dia, blancas.nombre, negras.nombre, handicap, {1: "B", 0: "E", -1: "N"}[gano],
                           blancas.rango, negras.rango])
    return salida


def posiciones(a: Archivo) -> list[list]:
    """Filas para resultados/."""
    salida = []
    for f in a.filas:
        if a.reconstruidas:
            salida.append([a.nombre, a.fecha.isoformat(), f.posicion, f.nombre, f.pais, "", "", "", "", ""])
            continue
        puntos = sum({"+": 1, "=": .5}.get(r.resultado, 0) for r in f.rondas)
        rondas = " ".join(f"{0 if r.rival is None else r.rival + 1}{r.resultado}{'!' if r.ausente and r.rival is not None else ''}"
                          for r in f.rondas)
        x = f.criterios
        salida.append([a.nombre, a.fecha.isoformat(), f.posicion, f.nombre, f.pais, x.get("nbw") or f"{puntos:g}",
                       x.get("mms", ""), x.get("sos", ""), x.get("sosos", ""), rondas])
    return salida


def ya_cargado(a: Archivo, reg: Registro) -> Torneo | None:
    """Un torneo con otro nombre o fecha, pero con los mismos cruces y resultados."""
    def cruces(juegos) -> list:
        return sorted((*sorted((b, n)), "" if g == "E" else b if g == "B" else n) for b, n, g in juegos)
    propio = cruces((normalizar(x[2]), normalizar(x[3]), x[5]) for x in partidas(a))
    if len(propio) < 4:             # con pocas partidas puede ser casualidad
        return None
    nombre = {i: normalizar(j.nombre) for i, j in reg.jugadores.items()}
    return next((t for t in reg.torneos if t.id != a.id and len(t.partidas) == len(propio)
                 and cruces((nombre[p.blancas], nombre[p.negras], p.ganador) for p in t.partidas) == propio), None)


def renombrar(texto: str, viejo: str, nuevo: str) -> tuple[str, int]:
    """Cambia el nombre de un jugador en el archivo. El guion bajo deja claro dónde termina el apellido."""
    lineas, cambios, buscado = texto.splitlines(), 0, _palabras(viejo)
    pila, *apellido = nuevo.split()
    escrito = f"{'_'.join(apellido)} {pila}" if apellido else pila
    for i, linea in enumerate(lineas):
        m = None if linea.lstrip().startswith(";") else _LINEA.match(linea)
        if m and _palabras(m[2]) == buscado and m[2] != escrito:
            ancho = m.start(3) - m.start(2) - 1
            lineas[i] = f"{linea[:m.start(2)]}{escrito:<{ancho}} {linea[m.start(3):]}"
            cambios += 1
    return "\n".join(lineas) + "\n", cambios


# --- Escritura ------------------------------------------------------------

def _sin_tildes(texto: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", texto) if not unicodedata.combining(ch))


def _ascii(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9 .'-]", "", _sin_tildes(texto))


def _apellido_nombre(nombre: str, pilas: set[str]) -> str:
    """'Juan Carlos Rojas' -> 'Rojas Juan_Carlos'. El guion bajo une las palabras de cada parte."""
    p = _ascii(nombre).split() or ["X"]
    corte = 1
    while corte < len(p) - 1 and p[corte].lower() in pilas and p[corte].lower() not in _PARTICULAS:
        corte += 1
    return f"{'_'.join(p[corte:]) or 'X'} {'_'.join(p[:corte])}"


def _club(club: str) -> str:
    """Sigla de hasta 4 letras: 'Club de Go Norte' -> 'CGN'. Sin club, 'xxx'."""
    palabras = [x for x in _ascii(club).split() if x.lower() not in _PARTICULAS]
    if len(palabras) == 1:
        return re.sub(r"[^A-Za-z]", "", palabras[0])[:4] or "xxx"
    return "".join(x[0] for x in palabras if x[0].isalpha())[:4].upper() or "xxx"


def _en_orden(pares: list[tuple[int, int]], total: int) -> list[int] | None:
    """Ronda de cada partida, suponiendo que las de un mismo jugador están anotadas en orden. None si no resulta."""
    ocupadas: dict[int, set[int]] = {}
    ronda, intentos = [0] * len(pares), 0
    seguidas = [bool(i and set(p) & set(pares[i - 1])) for i, p in enumerate(pares)]
    i, desde = 0, 0
    while i < len(pares):
        a, b = pares[i]
        minimo = max(desde, ronda[i - 1] + 1 if seguidas[i] else 0)
        libre = next((k for k in range(minimo, total) if k not in ocupadas.setdefault(a, set())
                      and k not in ocupadas.setdefault(b, set())), None)
        intentos += 1
        if intentos > 20000:
            return None
        if libre is None:                               # vuelve a la partida anterior y prueba otra ronda
            i -= 1
            if i < 0:
                return None
            a, b = pares[i]
            ocupadas[a].discard(ronda[i])
            ocupadas[b].discard(ronda[i])
            desde = ronda[i] + 1
            continue
        ronda[i], desde = libre, 0
        ocupadas[a].add(libre)
        ocupadas[b].add(libre)
        i += 1
    return ronda


def _a_presion(pares: list[tuple[int, int]], total: int) -> list[int] | None:
    """Ronda de cada partida, moviendo de ronda las que estorban hasta que todas quepan."""
    azar = random.Random(1)                             # fijo: el mismo torneo da siempre el mismo archivo
    ronda, juega = [-1] * len(pares), {j: [-1] * total for p in pares for j in p}

    def mover(i: int, k: int) -> None:
        for j in pares[i]:
            if ronda[i] >= 0 and juega[j][ronda[i]] == i:
                juega[j][ronda[i]] = -1
            if k >= 0:
                juega[j][k] = i
        ronda[i] = k

    pendientes = list(range(len(pares)))
    for _ in range(1500 * len(pares)):
        if not pendientes:
            return ronda
        i = pendientes.pop(azar.randrange(len(pendientes)))
        a, b = pares[i]
        libres = [[k for k in range(total) if juega[j][k] < 0] for j in (a, b)]
        if comunes := set(libres[0]) & set(libres[1]):
            mover(i, min(comunes))
            continue
        if azar.random() < .1:                          # a veces, un cambio al azar para no quedar dando vueltas
            k = azar.randrange(total)
            for x in {juega[a][k], juega[b][k]} - {-1}:
                mover(x, -1)
                pendientes.append(x)
            mover(i, k)
            continue
        ka, kb = azar.choice(libres[0]), azar.choice(libres[1])
        # Partidas encadenadas desde b en las rondas ka y kb: al intercambiarlas, b queda libre en ka
        cadena, j, k = [], b, ka
        while (x := juega[j][k]) >= 0:
            cadena.append(x)
            j, k = sum(pares[x]) - j, ka + kb - k
        if j != a:
            nuevas = [(x, ka + kb - ronda[x]) for x in cadena]
            for x in cadena:
                mover(x, -1)
            for x, k in nuevas:
                mover(x, k)
        else:
            mover(cadena[0], -1)
            pendientes.append(cadena[0])
        mover(i, ka)
    return None


def _repartir(juegos: list[tuple[int, int, str]], n: int) -> list[list[Ronda]]:
    """Ordena en rondas partidas de las que no se sabe la ronda: nadie juega dos veces en la misma.

    Usa la menor cantidad posible, que casi siempre es la de partidas de quien más jugó.
    """
    pares = [(a, b) for a, b, _ in juegos]
    veces = Counter(j for p in pares for j in p)
    total = max(*veces.values(), -(-len(pares) // (len(veces) // 2)))      # con jugadores impares, alguien descansa
    while (ronda := _en_orden(pares, total) or _a_presion(pares, total)) is None:
        total += 1
    filas = [[Ronda(None, "-") for _ in range(total)] for _ in range(n)]
    for k, (a, b, resultado) in zip(ronda, juegos):
        filas[a][k] = Ronda(b, resultado)
        filas[b][k] = Ronda(a, {"+": "-", "-": "+", "=": "="}[resultado])
    return filas


def _n(x: float) -> str:
    return f"{x:g}"


def escribir(reg: Registro, t: Torneo, ciudad: str = "", clubes: dict[str, str] | None = None, colores: bool = False,
             clase: str = "", komi: str = "", minutos: str = "", en_el_pais: bool = True) -> tuple[str, list[str]]:
    """Texto del torneo en el formato de la EGD, y avisos de lo que no se pudo representar."""
    avisos, clubes, pais = [], clubes or {}, c.PREFIJO_ID[:2]
    lugar, tabla = reg.posiciones.get(t.id, {}), reg.oficiales.get(t.id, [])
    ids = list(dict.fromkeys(j for p in t.partidas for j in (p.blancas, p.negras)))
    juegos: dict[frozenset, list] = {}
    for p in t.partidas:
        juegos.setdefault(frozenset((p.blancas, p.negras)), []).append(p)
    con_rondas = bool(tabla) and all(d["rondas"] for _, d in tabla) and len({len(d["rondas"]) for _, d in tabla}) == 1 \
        and set(ids) <= {j for j, _ in tabla}
    filas: dict[str, list[Ronda]] = {}
    if con_rondas:
        orden = [j for j, _ in tabla]
        for i, (j, d) in enumerate(tabla):
            filas[j] = []
            for rival, puntos, *resto in d["rondas"]:
                signo = {1: "+", .5: "=", 0: "-", None: "-"}[puntos]
                if puntos is None:
                    avisos.append(f"{reg.jugadores[j].nombre}: una partida sin resultado quedó como ronda no jugada")
                if rival > 0 and rival <= len(orden) and not resto and puntos is not None:
                    filas[j].append(Ronda(rival - 1, signo))
                else:
                    if rival < 0 or resto:
                        avisos.append(f"{reg.jugadores[j].nombre}: una ronda sin rival o ganada por ausencia quedó como 0{signo}")
                    filas[j].append(Ronda(None, signo))
        ok = all(r.rival is None or (filas[orden[r.rival]][k].rival == i and frozenset((j, orden[r.rival])) in juegos)
                 for i, j in enumerate(orden) for k, r in enumerate(filas[j]))
        if not ok or sum(r.rival is not None for f in filas.values() for r in f) != 2 * len(t.partidas):
            avisos.append("RONDAS: la tabla de posiciones no calza con las partidas cargadas; se usaron las partidas")
            con_rondas, filas = False, {}
            avisos = avisos[-1:]
    puntos = {j: 0.0 for j in ids}
    for p in t.partidas:
        v = {"B": 1, "E": .5, "N": 0}[p.ganador]
        puntos[p.blancas] += v
        puntos[p.negras] += 1 - v
    if not con_rondas:
        orden = sorted(ids, key=lambda j: (lugar.get(j, 10**6), -puntos[j], -(reg.jugadores[j].rating or 0)))
        n = {j: i for i, j in enumerate(orden)}
        for j, r in zip(orden, _repartir([(n[p.blancas], n[p.negras], {"B": "+", "E": "=", "N": "-"}[p.ganador])
                                          for p in t.partidas], len(orden))):
            filas[j] = r
        if not avisos:
            avisos.append("RONDAS: no se sabe en qué ronda fue cada partida; se repartieron para que nadie juegue dos veces en la misma")
    # Color y hándicap, desde las partidas
    for k in range(len(filas[orden[0]])):
        for i, j in enumerate(orden):
            r = filas[j][k]
            if r.rival is None or r.rival < i:
                continue
            clave = frozenset((j, orden[r.rival]))
            opciones = juegos[clave]
            gana_j = {"+": 1, "=": 0, "-": -1}[r.resultado]      # si jugaron más de una vez, la de este resultado
            p = next((x for x in opciones if {"B": 1, "E": 0, "N": -1}[x.ganador] * (1 if x.blancas == j else -1) == gana_j), opciones[0])
            if len(opciones) > 1:
                opciones.remove(p)
            o = filas[orden[r.rival]][k]
            r.handicap = o.handicap = p.handicap
            r.color, o.color = ("w", "b") if p.blancas == j else ("b", "w")
    oficiales = dict(tabla) if con_rondas else {}
    total = {j: sum({"+": 1, "=": .5}.get(r.resultado, 0) for r in filas[j]) for j in orden}
    sos = {j: sum(total[orden[r.rival]] for r in filas[j] if r.rival is not None) for j in orden}
    sosos = {j: sum(sos[orden[r.rival]] for r in filas[j] if r.rival is not None) for j in orden}
    calculado = {"mms": {}, "puntos": total, "sos": sos, "sosos": sosos}
    claves = [k for k in ("mms", "puntos", "sos", "sosos") if k != "mms" or (oficiales and all("mms" in d for d in oficiales.values()))]
    # Un desempate a medias no sirve: se usa el oficial solo si lo tienen todos
    valor = {k: ({j: oficiales[j][k] for j in orden} if oficiales and all(k in oficiales[j] for j in orden) else calculado[k]) for k in claves}
    pilas = {normalizar(j.nombre).split()[0] for j in reg.jugadores.values() if j.nombre.split()}
    hay_handicap = any(p.handicap for p in t.partidas)
    texto = [f"; CL[{clase.upper()}]"] if clase else []
    dia = t.fecha.isoformat()
    limpio = lambda x: unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().replace("[", "(").replace("]", ")")
    texto += [f"; EV[{limpio(t.nombre)}]", f"; PC[{pais if en_el_pais else ''},{' ' + limpio(ciudad) if ciudad else ''}]", f"; DT[{dia},{dia}]"]
    if not hay_handicap:
        texto.append("; HA[h9]")
    texto += [f"; KM[{komi}]"] if komi else []
    texto += [f"; TM[{minutos}]"] if minutos else []
    nombres = {j: _apellido_nombre(reg.jugadores[j].nombre, pilas) for j in orden}
    ancho = max(30, *(len(x) for x in nombres.values()))
    if not con_rondas:
        texto.append(f"; {RECONSTRUIDAS}")
    cab = {"mms": "MMS", "puntos": "NBW", "sos": "SOS", "sosos": "SOSOS"}
    texto += [";", f"; Pl {'Name':<{ancho}} Rk  Co Club " + " ".join(f"{cab[k]:>5}" for k in claves)]
    previa = None
    for i, j in enumerate(orden, 1):
        jugador = reg.jugadores[j]
        rango = t.declarados.get(j) or rt.rating_a_rango(next(x.rating_antes for x in t.cambios if x.jugador == j)
                                                         if any(x.jugador == j for x in t.cambios) else jugador.rating or c.RATING_POR_DEFECTO)
        puesto = lugar.get(j, i)
        numero = "" if puesto == previa else str(i)
        previa = puesto
        rondas = [f"{0 if r.rival is None else r.rival + 1}{r.resultado}"
                  + (f"/{r.color}{r.handicap}" if r.rival is not None and (colores or hay_handicap) else "") for r in filas[j]]
        texto.append(f"{numero:>4} {nombres[j]:<{ancho}} {rango:>3} {jugador.pais or pais:<2} {_club(clubes.get(j, '')):<4} "
                     + " ".join(f"{_n(valor[k][j]):>5}" for k in claves) + " " + " ".join(f"{x:>8}" for x in rondas))
    return "\n".join(texto) + "\n", list(dict.fromkeys(avisos))
