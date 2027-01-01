"""Parámetros del sistema. Lo propio de cada país está en pais.json; aquí, lo común a todos."""
from __future__ import annotations

import json
import re
from pathlib import Path

# --- Fórmula EGF (versión vigente desde abril de 2021) ---
BETA_FACTOR = 7.0
BETA_TOPE = 3300.0
CON_DIVISOR = 200.0
CON_EXPONENTE = 1.6
BONUS_CENTRO = 2300.0
BONUS_ESCALA = 80.0
BONUS_DIVISOR = 5.0
RATING_MINIMO = -900.0          # 30 kyu
PUNTOS_POR_RANGO = 100.0

# --- Reinicio de rating por ascenso (regla EGF) ---
REINICIOS_ACTIVOS = True
REINICIO_AMATEUR = 200.0        # 2 rangos sobre el mejor rango declarado antes
REINICIO_PROFESIONAL = 30.0     # 1 grado profesional

# --- Decisiones propias, no definidas por la EGF ---
AVISO_SOBRERRATING = 300.0      # avisa si el rating supera así al rango declarado
RATING_POR_DEFECTO = 1100.0     # 10k: debutante sin rango declarado
HANDICAP_MAXIMO = 9
SIMILITUD_NOMBRES = 0.85        # umbral para avisar de posibles duplicados
MOSTRAR_SOS = True              # SOS y SOSOS calculados en torneos sin tabla oficial; False los quita

# --- Incertidumbre (±): solo informa, no cambia ningún rating (ver ranking/confianza.py) ---
PARTIDAS_PROVISIONAL = 12       # con menos partidas, ranking.csv anota el rating como provisional
INCERTIDUMBRE_DEBUT = 1.1       # elegida porque mejor predice las 5.917 partidas del ranking de Chile, 2009-2026
INCERTIDUMBRE_ANUAL = 0.3       # cuánto crece por año; entre 0,1 y 0,5 predicen casi igual, así que es aproximado
CONFIANZA = 1.0                 # una desviación, como la AGA: 2 de cada 3 casos (1.96 sería 95 %)

# --- Tamaño de las fotos (ver ranking/achicar.py) ---
LADO_FOTO_TORNEO = 1600         # píxeles del lado más largo; una foto más grande se achica
LADO_FOTO_JUGADOR = 800
CALIDAD_FOTO = 82               # calidad JPG al achicar, de 1 a 95
GUARDAR_ORIGINALES = True       # copia el original en perfiles/fotos_originales/ antes de achicarlo

# --- Lo que se lee de pais.json. Estos son los valores si falta un dato ---
POR_DEFECTO = {
    "codigo": "ZZ", "pais": "Mi país", "gentilicio_plural": "nacionales", "titulo": "",
    "autor": "", "autor_desde": "", "contacto": "", "meses_activo": 24,
    "liga_equipos": {"prefijo": "", "nombre": "", "descripcion": ""},
    "internacionales_admitidos": [], "por_que_internacionales": "",
    "otros_torneos": [], "manuales": [], "patron_privado": "", "direccion": "",
}
RESERVADAS = {"comparar", "galeria", "jugadores", "jugador", "torneos", "torneo", "ligas", "liga",
              "9x9", "otros", "info", "calculadora"}


def cargar(carpeta: Path) -> None:
    """Lee pais.json de la carpeta de trabajo y deja sus valores en este módulo."""
    from .models import ErrorRanking
    ruta, datos = Path(carpeta) / "pais.json", {}
    if ruta.exists():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
            if not isinstance(datos, dict):
                raise ValueError("debe empezar con { y terminar con }")
        except (OSError, ValueError) as e:
            raise ErrorRanking(f"pais.json no se puede leer: {e}. Revisa comillas y comas") from None
    if sobran := [k for k in datos if k not in POR_DEFECTO and not k.startswith("_")]:
        raise ErrorRanking(f"pais.json tiene datos que no se reconocen: {', '.join(sobran)}")
    for clave, base in POR_DEFECTO.items():
        valor = datos.get(clave, base)
        if isinstance(base, (list, dict)) and not isinstance(valor, type(base)):
            raise ErrorRanking(f"pais.json: '{clave}' no tiene la forma esperada; compáralo con ejemplo/pais.json")
        datos[clave] = valor.strip() if isinstance(valor, str) else valor
    codigo = str(datos["codigo"]).upper()
    if not re.fullmatch(r"[A-Z]{2}", codigo) or codigo == "XX":
        raise ErrorRanking("pais.json: 'codigo' debe tener dos letras, como PE, AR o ES")
    meses = datos["meses_activo"]
    if not isinstance(meses, int) or isinstance(meses, bool) or meses < 1:
        raise ErrorRanking("pais.json: 'meses_activo' debe ser un número entero, como 24")
    try:
        re.compile(datos["patron_privado"])
    except re.error as e:
        raise ErrorRanking(f"pais.json: 'patron_privado' no es una expresión válida ({e})") from None
    direccion = str(datos["direccion"])
    if direccion and not re.fullmatch(r"https://[^\s\"'<>?#]+", direccion):
        raise ErrorRanking("pais.json: 'direccion' debe ser la dirección de la página, como https://usuario.github.io/ranking/")
    for x in datos["otros_torneos"]:
        if not isinstance(x, dict) or not x.get("nombre") or not isinstance(x.get("contiene"), list) or not x["contiene"] \
                or not re.fullmatch(r"[a-z0-9-]+", str(x.get("id", ""))) or x["id"] in RESERVADAS:
            raise ErrorRanking("pais.json: cada elemento de 'otros_torneos' necesita 'id' (letras minúsculas, sin "
                               "espacios), 'nombre' y 'contiene' (una lista)")
    for x in datos["manuales"]:
        if not isinstance(x, dict) or not x.get("archivo") or not x.get("titulo"):
            raise ErrorRanking("pais.json: cada elemento de 'manuales' necesita 'archivo' y 'titulo'")
    globals().update(
        PAIS=codigo, NOMBRE_PAIS=str(datos["pais"]), GENTILICIO=str(datos["gentilicio_plural"]),
        TITULO=datos["titulo"] or f"Ranking de Go de {datos['pais']}", PREFIJO_ID=codigo + "-",
        AUTOR=datos["autor"], AUTOR_DESDE=datos["autor_desde"], CONTACTO=datos["contacto"],
        MESES_ACTIVO=meses, LIGA_EQUIPOS={**POR_DEFECTO["liga_equipos"], **datos["liga_equipos"]},
        INTERNACIONALES_ADMITIDOS=datos["internacionales_admitidos"],
        POR_QUE_INTERNACIONALES=datos["por_que_internacionales"],
        OTROS_TORNEOS=datos["otros_torneos"], MANUALES=datos["manuales"], PATRON_PRIVADO=datos["patron_privado"],
        DIRECCION=direccion.rstrip("/") + "/" if direccion else "")


cargar(Path("/no-existe"))      # valores por defecto hasta que main.py indique la carpeta
