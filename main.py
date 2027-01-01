"""Ranking nacional de Go: línea de comandos."""
from __future__ import annotations

import argparse
import json
import re
import sys
import webbrowser
from pathlib import Path

from ranking import config as c
from ranking import (achicar, ambito, construir, egd, internacionales, manuales, nueve, perfiles, progreso,
                     publicar, renombrar, reporte)
from ranking.models import ErrorRanking
from ranking.motor import Registro, normalizar
from ranking.storage import escribir, leer_fecha

INFORMATIVOS = ("Jugador nuevo", "REINICIO", "SIN RANGO")     # solo van a reportes/avisos.txt


def crear_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ranking nacional de Go (sistema EGF)")
    p.add_argument("--carpeta", type=Path, default=Path(__file__).resolve().parent,
                   help="carpeta con pais.json y los torneos (por defecto, la del programa)")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("iniciar", help="pregunta los datos del país y los guarda en pais.json")
    sub.add_parser("revisar", help="busca errores en los archivos, sin guardar nada")
    ac = sub.add_parser("actualizar", help="calcula el ranking y arma la página en publicar/")
    ac.add_argument("--abrir", action="store_true", help="abre la página al terminar")
    ra = sub.add_parser("ranking", help="muestra el ranking en la terminal")
    ra.add_argument("--meses", type=int, metavar="N", help="solo quienes jugaron en los N meses previos al último torneo")
    ra.add_argument("--nacionales", action="store_true", help="omite a los jugadores de otros países")
    ju = sub.add_parser("jugador", help="muestra el progreso de un jugador, torneo a torneo")
    ju.add_argument("nombre", nargs="+", help="nombre o parte del nombre")
    ex = sub.add_parser("exportar", help="guarda un torneo en el formato de la EGD (.h9)")
    ex.add_argument("torneo", help="nombre del torneo o parte de él, entre comillas")
    ex.add_argument("--fecha", metavar="AAAA-MM-DD", help="para elegir entre torneos con el mismo nombre")
    ex.add_argument("--colores", action="store_true", help="agrega el color de cada jugador, aunque no haya hándicap")
    ex.add_argument("--clase", choices=["A", "B", "C", "D"], type=str.upper, default="", help="clase del torneo según la EGF")
    ex.add_argument("--komi", default="", help="por ejemplo 7.5")
    ex.add_argument("--minutos", default="", help="tiempo básico por jugador")
    rn = sub.add_parser("renombrar", help="cambia el nombre de un jugador en todos los archivos")
    rn.add_argument("viejo", help="nombre actual completo, entre comillas")
    rn.add_argument("nuevo", help="nombre nuevo, entre comillas")
    rn.add_argument("--unir", action="store_true", help="permite usar el nombre de otro jugador, para juntar un duplicado")
    rn.add_argument("--simular", action="store_true", help="muestra los cambios sin guardar")
    return p


def iniciar(carpeta: Path) -> None:
    ruta = carpeta / "pais.json"
    c.cargar(carpeta)
    datos = json.loads(ruta.read_text(encoding="utf-8-sig")) if ruta.exists() else {}
    print("Responde y presiona Enter. Si lo dejas vacío, se mantiene lo que está entre corchetes.\n")
    for clave, pregunta in (("codigo", "Código del país, dos letras (PE, AR, ES...)"), ("pais", "Nombre del país"),
                            ("gentilicio_plural", "Gentilicio en plural y minúsculas (peruanos, argentinos...)"),
                            ("autor", "Quién mantiene el ranking (aparece al pie; puede quedar vacío)"),
                            ("autor_desde", "Desde qué año"), ("contacto", "Correo público para avisar errores (puede quedar vacío)")):
        while True:
            actual = datos.get(clave, "")
            valor = input(f"{pregunta} [{actual}]: ").strip() or actual
            if clave == "codigo" and not re.fullmatch(r"[A-Za-z]{2}", str(valor)):
                print("  Deben ser dos letras.")
                continue
            datos[clave] = valor.upper() if clave == "codigo" else valor
            break
    escribir(ruta, json.dumps(datos, ensure_ascii=False, indent=2) + "\n")
    c.cargar(carpeta)
    print(f"\nListo: {c.TITULO}. Se guardó en {ruta}\nAhora ejecuta: python main.py actualizar --abrir")


def mostrar_avisos(reg: Registro) -> str:
    unicos = list(dict.fromkeys(reg.avisos))
    importantes = [a for a in unicos if not a.startswith(INFORMATIVOS)]
    for a in importantes:
        print(f"  * {a}")
    if resto := len(unicos) - len(importantes):
        print(f"  ({resto} avisos informativos: debuts y ascensos. Quedan en reportes/avisos.txt al actualizar)")
    return "\n".join(["POR REVISAR", *(importantes or ["Nada."]), "", "INFORMATIVOS",
                      *([a for a in unicos if a.startswith(INFORMATIVOS)] or ["Nada."])]) + "\n"


def cambiar_nombre(args: argparse.Namespace) -> None:
    viejo, nuevo = " ".join(args.viejo.split()), " ".join(args.nuevo.split())
    if not nuevo:
        raise ErrorRanking("falta el nombre nuevo")
    reg = construir.armar(args.carpeta)
    jugador, otro = reg.buscar(viejo), reg.buscar(nuevo)
    viejo = jugador.nombre if jugador else viejo
    if jugador and otro and otro is not jugador and not args.unir:
        raise ErrorRanking(f"ya existe {otro.nombre}. Si es la misma persona, repite el comando con --unir")
    pendientes = renombrar.preparar(args.carpeta, viejo, nuevo)
    if not pendientes:
        raise ErrorRanking(f"no se encontró a '{viejo}' en ningún archivo, o ya tiene ese nombre")
    print(f"{viejo} -> {nuevo}")
    for ruta, (_, cambios) in pendientes.items():
        print(f"  {ruta.relative_to(args.carpeta)}: {cambios}")
    if foto := renombrar.foto(args.carpeta, viejo, nuevo):
        print(f"  perfiles/fotos/{foto[1].name}")
    if args.simular:
        print("Simulación: no se guardó nada.")
        return
    renombrar.guardar(pendientes)
    if foto:
        foto[0].rename(foto[1])
    print("Listo. Ahora ejecuta: python main.py actualizar")


def exportar(args: argparse.Namespace, reg: Registro) -> None:
    buscado = normalizar(args.torneo)
    try:
        fecha = leer_fecha(args.fecha) if args.fecha else None
    except ValueError as e:
        raise ErrorRanking(str(e)) from None
    hay = [t for t in reg.torneos if buscado in normalizar(t.nombre) and fecha in (None, t.fecha)]
    if exactos := [t for t in hay if normalizar(t.nombre) == buscado]:
        hay = exactos
    if not hay:
        raise ErrorRanking(f"no hay ningún torneo '{args.torneo}'" + (f" con fecha {fecha}" if fecha else ""))
    if len(hay) > 1:
        raise ErrorRanking("\n  ".join(["hay varios torneos; agrega --fecha con la del que quieres:",
                                       *(f"{t.fecha}  {t.nombre}" for t in hay)]))
    torneo = hay[0]
    reg.avisos.clear()
    info = perfiles.cargar_torneos(args.carpeta, reg).get(torneo.id, perfiles.InfoTorneo())
    clubes = {jid: p.club for jid, p in perfiles.cargar(args.carpeta, reg).items()}
    texto, avisos = egd.escribir(reg, torneo, info.ciudad, clubes, args.colores, args.clase, args.komi, args.minutos,
                                 en_el_pais=info.tipo != "Internacional")
    ruta = args.carpeta / "reportes" / "egd" / f"{torneo.id}.h9"
    escribir(ruta, texto)
    for aviso in avisos:
        print(f"  * {aviso}")
    print(f"{torneo.nombre} ({torneo.fecha}), guardado en {ruta}")
    if not (args.clase or args.minutos):
        print("Para enviarlo a la EGD falta el tiempo de juego: agrega --minutos 60 --komi 7.5, o la clase con --clase A")


def ejecutar(args: argparse.Namespace) -> None:
    carpeta = args.carpeta = args.carpeta.resolve()
    if not carpeta.is_dir():
        raise ErrorRanking(f"no existe la carpeta {carpeta}")
    if args.comando == "iniciar":
        iniciar(carpeta)
        return
    c.cargar(carpeta)
    if args.comando == "renombrar":
        cambiar_nombre(args)
        return
    reg = construir.armar(carpeta)
    ultimo = reg.torneos[-1] if reg.torneos else None
    if args.comando == "jugador":
        jugador = progreso.elegir(reg, " ".join(args.nombre))
        print(progreso.a_texto(jugador, progreso.historia(reg).get(jugador.id, [])))
        return
    if args.comando == "exportar":
        exportar(args, reg)
        return
    if args.comando == "ranking":
        if args.meses is not None and args.meses < 1:
            raise ErrorRanking("--meses debe ser 1 o más")
        print(reporte.a_texto(reporte.armar(reg, ultimo, args.meses, args.nacionales), ultimo))
        return

    guardar = args.comando == "actualizar"
    if guardar:
        perfiles.plantilla(carpeta, reg)            # agrega a las tablas los jugadores y torneos nuevos
        perfiles.plantilla_torneos(carpeta, reg)
        for tid, a in reg.de_egd.items():
            tipo = "" if a.pais in ("", c.PAIS) else "Internacional"
            perfiles.anotar_torneo(carpeta, tid, a.ciudad, len(a.filas[0].rondas), tipo)
        ligas_ = ambito.leer_ligas(carpeta)
        perfiles.carpetas_torneos(carpeta, [t for t in reg.torneos if not ambito.liga(t.nombre, t.fecha, ligas_)["liga"]])
        if resumen := achicar.fotos(carpeta, reg):
            print(resumen)
    datos, info = perfiles.cargar(carpeta, reg), perfiles.cargar_torneos(carpeta, reg)
    nueves, otros = nueve.cargar(carpeta, reg), internacionales.cargar(carpeta, reg)
    ligas, guias = ambito.leer_ligas(carpeta), manuales.cargar(carpeta, reg)
    html = progreso.a_html(reg, datos, info, nueves, ligas, otros, guias, imagenes := publicar.leer_imagenes(carpeta))
    publicar.revisar(html)
    texto = mostrar_avisos(reg)
    resumen = (f"{c.TITULO}: {len(reg.ultimo)} jugadores y {len(reg.torneos)} {'torneo' if len(reg.torneos) == 1 else 'torneos'}"
               + (f", hasta el {ultimo.fecha}." if ultimo else ". Todavía no hay torneos: deja el primero en torneos/."))
    if guardar:
        tabla = reporte.a_texto_csv(reporte.armar(reg, ultimo), ";")
        ruta = publicar.preparar(carpeta, html, tabla, datos, info, guias, imagenes)
        escribir(carpeta / "reportes" / "avisos.txt", texto, bom=True)
        print(f"{resumen}\nPágina lista: {ruta}")
        if args.abrir:
            webbrowser.open(ruta.as_uri())
    else:
        print(f"{resumen}\nSin errores. No se guardó nada.")


def main(argumentos: list[str] | None = None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    args = crear_parser().parse_args(argumentos)
    try:
        ejecutar(args)
    except ErrorRanking as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    except PermissionError as e:
        print(f"ERROR: no se pudo escribir {e.filename}; ciérralo si está abierto en Excel", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
