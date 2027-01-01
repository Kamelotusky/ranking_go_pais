"""Datos descriptivos (carpeta perfiles/), que no afectan al rating. Todo es opcional.

perfiles/perfiles.csv           columnas: jugador;club;descripcion
perfiles/fotos/Nombre.jpg       el archivo se llama igual que el jugador
perfiles/fotos_torneos/AAAA-MM-DD_nombre/      carpeta con las fotos del torneo; empieza con su fecha
perfiles/torneos.csv            columnas: torneo;fecha;ciudad;rondas;tipo (Nacional o Internacional);tentativo (Sí si los
                                resultados están incompletos o reconstruidos);descripcion
"""
from __future__ import annotations

import hashlib
import os
import re
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path

from .models import ErrorRanking, Torneo
from .motor import Registro, id_torneo, normalizar
from .storage import a_csv, escribir, leer_csv, leer_fecha

COLUMNAS = ["jugador", "club", "descripcion"]
COLUMNAS_TORNEOS = ["torneo", "fecha", "ciudad", "rondas", "tipo", "tentativo", "descripcion"]
TIPOS = {"nacional": "Nacional", "internacional": "Internacional"}
SI, NO = {"si", "s", "x", "1"}, {"no", "n", "0"}
EXTENSIONES = {".jpg", ".jpeg", ".png"}
MAXIMO_FOTO = 5_000_000         # bytes; una foto más pesada no se usa
AVISO_FOTO = 1_000_000
MAXIMO_TEXTO = 400
NOMBRE_PUBLICO = re.compile(r"[0-9a-f]{16}\.(jpg|png)")


@dataclass
class Perfil:
    club: str = ""
    descripcion: str = ""
    foto: str = ""              # nombre público: no revela a quién pertenece
    datos: bytes = b""


# --- Fotos: se quitan los metadatos (ubicación GPS, fecha, teléfono) --------

def _orientacion(exif: bytes) -> int:
    """Orientación guardada en un bloque EXIF; 1 si no se puede leer."""
    try:
        tiff = exif[6:]
        orden = {b"II": "<", b"MM": ">"}[tiff[:2]]
        inicio = struct.unpack(orden + "I", tiff[4:8])[0]
        for i in range(struct.unpack(orden + "H", tiff[inicio:inicio + 2])[0]):
            campo = tiff[inicio + 2 + 12 * i:inicio + 14 + 12 * i]
            if struct.unpack(orden + "H", campo[:2])[0] == 0x0112:
                valor = struct.unpack(orden + "H", campo[8:10])[0]
                return valor if 1 <= valor <= 8 else 1
    except (KeyError, struct.error):
        pass
    return 1


def _limpiar_jpg(datos: bytes) -> bytes:
    """Conserva solo la imagen, su perfil de color y la orientación."""
    partes, orientacion, i = [], 1, 2
    while True:
        if i + 2 > len(datos) or datos[i] != 0xFF:
            raise ValueError("el JPG está dañado")
        marca = datos[i + 1]
        if marca == 0xFF:                               # relleno
            i += 1
            continue
        if marca == 0xD9:                               # fin: son los dos últimos bytes, sin largo
            break
        if i + 4 > len(datos):
            raise ValueError("el JPG está incompleto")
        fin = i + 2 + struct.unpack(">H", datos[i + 2:i + 4])[0]
        bloque, cuerpo = datos[i:fin], datos[i + 4:fin]
        if marca == 0xE1 and cuerpo.startswith(b"Exif\0\0"):
            orientacion = _orientacion(cuerpo)
        es_extra = 0xE0 <= marca <= 0xEF or marca == 0xFE
        util = marca in (0xE0, 0xEE) or (marca == 0xE2 and cuerpo.startswith(b"ICC_PROFILE"))
        if not es_extra or util:
            partes.append(bloque)
        i = fin
        if marca == 0xDA:                               # datos de imagen hasta la próxima marca
            j = i
            while True:
                j = datos.find(b"\xff", j)
                if j < 0 or j + 1 >= len(datos):
                    raise ValueError("el JPG está incompleto")
                if datos[j + 1] == 0 or 0xD0 <= datos[j + 1] <= 0xD7:
                    j += 2
                    continue
                break
            partes.append(datos[i:j])
            i = j
            if datos[i + 1] == 0xD9:
                break
    exif = b""
    if orientacion != 1:
        tiff = b"MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, orientacion, 0, 0)
        cuerpo = b"Exif\0\0" + tiff
        exif = b"\xff\xe1" + struct.pack(">H", len(cuerpo) + 2) + cuerpo
    return b"\xff\xd8" + exif + b"".join(partes) + b"\xff\xd9"


def _limpiar_png(datos: bytes) -> bytes:
    utiles = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP"}
    salida, i = [datos[:8]], 8
    while i + 12 <= len(datos):
        largo, tipo = struct.unpack(">I", datos[i:i + 4])[0], datos[i + 4:i + 8]
        if tipo in utiles:
            salida.append(datos[i:i + 12 + largo])
        i += 12 + largo
        if tipo == b"IEND":
            return b"".join(salida)
    raise ValueError("el PNG está dañado")


def _leer(ruta: Path) -> bytes:
    """Lee una foto. OneDrive a veces la bloquea unos segundos mientras la sincroniza: se reintenta."""
    for espera in (0.5, 1, 2, 4, None):
        try:
            return ruta.read_bytes()
        except OSError as e:
            if espera is None:
                raise ValueError(f"no se pudo leer ({e.strerror or e}). Si usas OneDrive, espera a que termine de "
                                 "sincronizar y vuelve a ejecutar el comando") from None
            time.sleep(espera)


def limpiar(datos: bytes) -> tuple[bytes, str]:
    """Devuelve la foto sin metadatos y su extensión real."""
    if datos.startswith(b"\xff\xd8"):
        return _limpiar_jpg(datos), "jpg"
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return _limpiar_png(datos), "png"
    raise ValueError("no es JPG ni PNG; ábrela y guárdala como JPG")


# --- Lectura ----------------------------------------------------------------

def cargar(carpeta: Path, reg: Registro) -> dict[str, Perfil]:
    """Perfiles por ID de jugador. Los problemas se avisan y nunca detienen el programa."""
    perfiles = {j.id: Perfil(club=j.club) for j in reg.jugadores.values() if j.club}
    base = carpeta / "perfiles"

    def buscar(nombre: str, donde: str):
        try:
            if jugador := reg.buscar(nombre):
                return jugador
            reg.avisos.append(f"PERFILES: {donde}: '{nombre}' no está registrado")
        except ErrorRanking as e:
            reg.avisos.append(f"PERFILES: {donde}: {e}")
        return None

    tabla = base / "perfiles.csv"
    if tabla.exists():
        try:
            filas = leer_csv(tabla, ["jugador"])[0]
        except ErrorRanking as e:
            reg.avisos.append(f"PERFILES: {e}")
            filas = []
        for linea, f in filas:
            club, texto = f.get("club", ""), " ".join(f.get("descripcion", "").split())
            if not (club or texto):
                continue
            jugador = buscar(f["jugador"], f"línea {linea}")
            if not jugador:
                continue
            if len(texto) > MAXIMO_TEXTO:
                reg.avisos.append(f"PERFILES: la descripción de {jugador.nombre} se cortó a "
                                  f"{MAXIMO_TEXTO} caracteres (tiene {len(texto)})")
                texto = texto[:MAXIMO_TEXTO].rstrip() + "…"
            perfil = perfiles.setdefault(jugador.id, Perfil())
            perfil.club, perfil.descripcion = club or perfil.club, texto
    fotos = base / "fotos"
    for ruta in sorted(fotos.iterdir()) if fotos.is_dir() else []:
        if ruta.name.startswith(".") or ruta.name.lower() in ("thumbs.db", "desktop.ini"):
            continue
        try:
            if ruta.suffix.lower() not in EXTENSIONES:
                raise ValueError("usa una foto .jpg o .png")
            tamano = ruta.stat().st_size
            if tamano > MAXIMO_FOTO:
                raise ValueError(f"pesa {tamano / 1e6:.1f} MB; el máximo es "
                                 f"{MAXIMO_FOTO / 1e6:.0f} MB")
            datos, extension = limpiar(_leer(ruta))
        except (ValueError, struct.error) as e:
            reg.avisos.append(f"PERFILES: fotos/{ruta.name}: {e}")
            continue
        if not (jugador := buscar(ruta.stem, f"fotos/{ruta.name}")):
            continue
        if tamano > AVISO_FOTO:
            reg.avisos.append(f"PERFILES: fotos/{ruta.name} pesa {tamano / 1e6:.1f} MB; "
                              "conviene achicarla para que cargue rápido")
        perfil = perfiles.setdefault(jugador.id, Perfil())
        if perfil.foto:
            reg.avisos.append(f"PERFILES: {jugador.nombre} tiene más de una foto; "
                              f"no se usa fotos/{ruta.name}")
            continue
        perfil.foto = f"{hashlib.sha256(datos).hexdigest()[:16]}.{extension}"
        perfil.datos = datos
    return perfiles


def guardar_fotos(perfiles: dict[str, Perfil], destino: Path,
                  torneos: dict[str, "InfoTorneo"] | None = None) -> None:
    """Copia las fotos limpias (de jugadores y de torneos) y borra las que ya no se usan."""
    vigentes = {p.foto: p.datos for p in perfiles.values() if p.foto}
    for i in (torneos or {}).values():
        vigentes |= i.fotos
    if destino.is_dir():
        for ruta in destino.iterdir():
            if NOMBRE_PUBLICO.fullmatch(ruta.name) and ruta.name not in vigentes:
                ruta.unlink()
        if not vigentes and not any(destino.iterdir()):
            destino.rmdir()
    for nombre, datos in vigentes.items():
        ruta = destino / nombre
        if not ruta.exists():
            destino.mkdir(parents=True, exist_ok=True)
            temporal = ruta.with_name(nombre + ".tmp")
            temporal.write_bytes(datos)
            os.replace(temporal, ruta)


def plantilla(carpeta: Path, reg: Registro) -> int:
    """Crea perfiles.csv o le agrega los jugadores que falten. Devuelve cuántos agregó."""
    base = carpeta / "perfiles"
    (base / "fotos").mkdir(parents=True, exist_ok=True)
    (base / "fotos_torneos").mkdir(parents=True, exist_ok=True)
    tabla, filas, separador = base / "perfiles.csv", [], ";"
    if tabla.exists():
        leidas, separador = leer_csv(tabla, ["jugador"])
        filas = [[f.get(c, "") for c in COLUMNAS] for _, f in leidas]
    presentes = set()
    for fila in filas:
        try:
            jugador = reg.buscar(fila[0])
        except ErrorRanking:
            continue
        if jugador:
            presentes.add(jugador.id)
    nuevos = sorted((j for j in reg.jugadores.values() if j.id not in presentes),
                    key=lambda j: normalizar(j.nombre))
    if nuevos or not tabla.exists():
        filas += [[j.nombre, j.club, ""] for j in nuevos]
        escribir(tabla, a_csv(COLUMNAS, filas, separador), bom=True)
    return len(nuevos)


# --- Torneos: ciudad, rondas y tipo --------------------------------------------

@dataclass
class InfoTorneo:
    ciudad: str = ""
    rondas: int | None = None       # None: se calcula a partir de las partidas
    tipo: str = ""                  # "Nacional" o "Internacional"; vacío cuenta como Nacional
    tentativo: bool = False         # resultados incompletos o reconstruidos: no son oficiales
    descripcion: str = ""
    fotos: dict[str, bytes] = field(default_factory=dict)   # nombre público -> imagen; la primera es la portada


def cargar_torneos(carpeta: Path, reg: Registro) -> dict[str, InfoTorneo]:
    """Ciudad, rondas y tipo por ID de torneo. Los problemas se avisan y no detienen el programa."""
    tabla, info = carpeta / "perfiles" / "torneos.csv", {}
    if not tabla.exists():
        return info
    try:
        filas = leer_csv(tabla, ["torneo", "fecha"])[0]
    except ErrorRanking as e:
        reg.avisos.append(f"PERFILES: {e}")
        return info
    existentes = {t.id for t in reg.torneos}
    for linea, f in filas:
        ciudad, rondas = " ".join(f.get("ciudad", "").split()), f.get("rondas", "").strip()
        tipo = (f.get("tipo") or "").strip()
        tentativo = normalizar(f.get("tentativo") or "")
        texto = " ".join((f.get("descripcion") or "").split())
        if not (ciudad or rondas or tipo or tentativo or texto):
            continue
        donde = f"torneos.csv, línea {linea}"
        try:
            tid = id_torneo(f["torneo"], leer_fecha(f["fecha"]))
        except ValueError as e:
            reg.avisos.append(f"PERFILES: {donde}: {e}")
            continue
        if tid not in existentes:
            reg.avisos.append(f"PERFILES: {donde}: no hay ningún torneo '{f['torneo']}' "
                              f"con fecha {f['fecha']}")
            continue
        if tid in info:
            reg.avisos.append(f"PERFILES: {donde}: el torneo '{f['torneo']}' ya aparece antes; "
                              "se usa la primera línea")
            continue
        numero = None
        if rondas:
            if rondas.isdigit() and 0 < int(rondas) <= 30:
                numero = int(rondas)
            else:
                reg.avisos.append(f"PERFILES: {donde}: rondas no válidas: '{rondas}'")
        if tipo and normalizar(tipo) not in TIPOS:
            reg.avisos.append(f"PERFILES: {donde}: tipo no válido: '{tipo}' (usa Nacional o Internacional)")
        if tentativo and tentativo not in SI | NO:
            reg.avisos.append(f"PERFILES: {donde}: tentativo no válido: '{f.get('tentativo')}' (usa Sí o déjalo vacío)")
        if len(texto) > MAXIMO_TEXTO:
            reg.avisos.append(f"PERFILES: {donde}: la descripción de {f['torneo']} se cortó a "
                              f"{MAXIMO_TEXTO} caracteres (tiene {len(texto)})")
            texto = texto[:MAXIMO_TEXTO].rstrip() + "…"
        info[tid] = InfoTorneo(ciudad[:60], numero, TIPOS.get(normalizar(tipo), ""), tentativo in SI, texto)
    _fotos_torneos(carpeta, reg, info)
    return info


def _torneo_de(nombre: str, reg: Registro) -> Torneo:
    """El torneo al que se refiere un archivo o carpeta: empieza con su fecha (AAAA-MM-DD).
    Si ese día hubo más de uno, el resto del nombre debe parecerse al del torneo."""
    try:
        dia = leer_fecha(nombre[:10])
    except ValueError:
        raise ValueError("el nombre debe empezar con la fecha del torneo (AAAA-MM-DD)") from None
    del_dia = [t for t in reg.torneos if t.fecha == dia]
    if exacto := [t for t in del_dia if t.id == nombre]:
        return exacto[0]
    resto = set(re.sub(r"[^a-z0-9]+", " ", normalizar(nombre[10:])).split())
    if len(del_dia) > 1:
        puntaje = {t.id: len(resto & set(t.id[11:].split("-"))) for t in del_dia}
        mejor = max(puntaje.values())
        del_dia = [t for t in del_dia if puntaje[t.id] == mejor] if mejor else del_dia
    if len(del_dia) != 1:
        raise ValueError(f"no hay ningún torneo el {dia}" if not del_dia else
                         "ese día hubo varios torneos; agrega al nombre palabras del torneo")
    return del_dia[0]


def _visibles(carpeta: Path) -> list[Path]:
    return sorted((x for x in carpeta.iterdir() if not x.name.startswith(".")
                   and x.name.lower() not in ("thumbs.db", "desktop.ini")),
                  key=lambda x: normalizar(x.name))


def _fotos_torneos(carpeta: Path, reg: Registro, info: dict[str, InfoTorneo]) -> None:
    """perfiles/fotos_torneos/: una carpeta por torneo, con todas sus fotos, o fotos sueltas.
    La portada es la que se llame "portada"; si no hay, la primera por nombre."""
    base = carpeta / "perfiles" / "fotos_torneos"
    grupos: dict[str, list[Path]] = {}
    for ruta in _visibles(base) if base.is_dir() else []:
        try:
            torneo = _torneo_de(ruta.name if ruta.is_dir() else ruta.stem, reg)
        except ValueError as e:
            if not ruta.is_dir() or _visibles(ruta):        # una carpeta vacía no molesta
                reg.avisos.append(f"PERFILES: fotos_torneos/{ruta.name}: {e}")
            continue
        grupos.setdefault(torneo.id, []).extend(_visibles(ruta) if ruta.is_dir() else [ruta])
    for tid, rutas in grupos.items():
        for ruta in sorted(rutas, key=lambda x: normalizar(x.stem) != "portada"):
            donde = f"fotos_torneos/{ruta.relative_to(base).as_posix()}"
            try:
                if ruta.suffix.lower() not in EXTENSIONES:
                    raise ValueError("usa una foto .jpg o .png")
                tamano = ruta.stat().st_size
                if tamano > MAXIMO_FOTO:
                    raise ValueError(f"pesa {tamano / 1e6:.1f} MB; el máximo es "
                                     f"{MAXIMO_FOTO / 1e6:.0f} MB")
                datos, extension = limpiar(_leer(ruta))
            except (ValueError, struct.error) as e:
                reg.avisos.append(f"PERFILES: {donde}: {e}")
                continue
            if tamano > AVISO_FOTO:
                reg.avisos.append(f"PERFILES: {donde} pesa {tamano / 1e6:.1f} MB; "
                                  "conviene achicarla para que cargue rápido")
            # Una foto repetida en la carpeta se muestra una sola vez
            info.setdefault(tid, InfoTorneo()).fotos.setdefault(
                f"{hashlib.sha256(datos).hexdigest()[:16]}.{extension}", datos)


def carpetas_torneos(carpeta: Path, torneos: list[Torneo]) -> int:
    """Crea la carpeta de fotos de cada torneo que no la tenga. Devuelve cuántas creó."""
    base, creadas = carpeta / "perfiles" / "fotos_torneos", 0
    for t in torneos:
        if not (base / t.id).is_dir():
            (base / t.id).mkdir(parents=True)
            creadas += 1
    return creadas


def anotar_torneo(carpeta: Path, tid: str, ciudad: str, rondas: int, tipo: str = "") -> None:
    """Escribe en torneos.csv la ciudad, las rondas y el tipo de un torneo, sin tocar lo que ya esté."""
    tabla = carpeta / "perfiles" / "torneos.csv"
    leidas, separador = leer_csv(tabla, ["torneo", "fecha"])
    filas, cambio = [], False
    for _, f in leidas:
        try:
            propio = id_torneo(f["torneo"], leer_fecha(f["fecha"])) == tid
        except ValueError:
            propio = False
        if propio:
            for clave, valor in (("ciudad", ciudad), ("rondas", str(rondas or "")), ("tipo", tipo)):
                if valor and not f.get(clave):
                    f[clave], cambio = valor, True
        filas.append([f.get(c, "") for c in COLUMNAS_TORNEOS])
    if cambio:
        escribir(tabla, a_csv(COLUMNAS_TORNEOS, filas, separador), bom=True)


def plantilla_torneos(carpeta: Path, reg: Registro) -> int:
    """Crea torneos.csv o le agrega los torneos que falten. Devuelve cuántos agregó."""
    tabla, filas, separador = carpeta / "perfiles" / "torneos.csv", [], ";"
    tabla.parent.mkdir(parents=True, exist_ok=True)
    presentes = set()
    if tabla.exists():
        leidas, separador = leer_csv(tabla, ["torneo", "fecha"])
        filas = [[f.get(c, "") for c in COLUMNAS_TORNEOS] for _, f in leidas]
        for fila in filas:
            try:
                presentes.add(id_torneo(fila[0], leer_fecha(fila[1])))
            except ValueError:
                pass
    nuevos = [t for t in reg.torneos if t.id not in presentes]
    if nuevos or not tabla.exists():
        filas += [[t.nombre, t.fecha.isoformat(), "", "", "", "", ""] for t in nuevos]
        escribir(tabla, a_csv(COLUMNAS_TORNEOS, filas, separador), bom=True)
    return len(nuevos)
