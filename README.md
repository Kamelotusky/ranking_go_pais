# Ranking nacional de Go

Sistema para que un país calcule y publique su ranking de Go (Baduk, Weiqi). Subes los resultados de
cada torneo y GitHub hace el resto: calcula el rating con la fórmula de la Federación Europea de Go
(EGF, versión 2021) y publica la página. Sin servidor, sin base de datos y sin instalar nada.

La página, en español, incluye ranking, progreso de cada jugador, comparación, calculadora, torneos, ligas, 9x9, otros
campeonatos, fotos y descargas en PDF.

El repositorio viene **sin datos**. La carpeta `ejemplo/` tiene un país inventado para probar.

## Ponerlo en marcha en GitHub

1. **Crea tu copia.** En este repositorio, pulsa **Use this template** y luego **Create a new repository**.
   Elígelo **público**: en uno privado, GitHub Pages requiere un plan de pago.
2. **Activa la página.** En tu copia: **Settings → Pages → Source → GitHub Actions**.
3. **Pon los datos de tu país.** Abre `pais.json`, pulsa el lápiz, cambia `codigo`, `pais` y
   `gentilicio_plural`, y guarda con **Commit changes**.
4. **Espera un par de minutos.** En la pestaña **Actions** aparece «Calcular y publicar». Con el visto verde, la
   dirección de la página está en **Settings → Pages**.

> La primera ejecución puede aparecer en rojo, porque ocurre antes del paso 2. No pasa nada: la del paso 3 ya
> debería salir bien. También puedes repetirla en **Actions → Calcular y publicar → Run workflow**.

## Cargar un torneo

1. Descarga `plantillas/partidas.csv`, ábrelo en Excel y escribe una fila por partida:

   ```
   torneo;fecha;blancas;negras;handicap;ganador;rango_blancas;rango_negras
   Copa Apertura;2027-03-13;Ana Rojas;Luis Soto;0;B;1k;3k
   Copa Apertura;2027-03-13;Luis Soto;Eva Diaz;0;N;3k;2k
   ```

   `B` = ganó Blancas, `N` = ganó Negras, `E` = empate. **Ojo:** B es Blancas, no *Black*.
2. Guárdalo como «CSV UTF-8», con otro nombre, por ejemplo `2027-03-13_copa-apertura.csv`.
3. En GitHub, entra a la carpeta `torneos/`, pulsa **Add file → Upload files**, arrastra el archivo y guarda.
4. En un par de minutos la página está actualizada.

Si algo está mal, la ejecución queda en rojo, el error dice el archivo y la línea, y **la página sigue como estaba**.

Las posiciones finales, ligas, países, fotos y correcciones se explican en [docs/archivos.md](docs/archivos.md).

### ¿Usas OpenGotha?

Es más fácil: exporta el torneo en el formato de la EGD (`.h9`) y sube ese archivo a `torneos/`. Trae las partidas, las
posiciones y los rangos, así que no hay que llenar ninguna planilla. Los detalles están en
[docs/archivos.md](docs/archivos.md#torneos-en-formato-egd-h9).

## Usarlo en un computador

No es obligatorio, pero sirve para revisar antes de subir. Solo necesita Python 3.10 o superior; para achicar
fotos, además, `python -m pip install pillow`.

En Windows basta con abrir **`actualizar.bat`** con doble clic. En Mac o Linux, `./actualizar.sh`.

| Comando | Qué hace |
|---|---|
| `python main.py iniciar` | Pregunta los datos del país y los guarda en `pais.json` |
| `python main.py revisar` | Busca errores sin guardar nada |
| `python main.py actualizar --abrir` | Calcula todo, arma la página y la abre |
| `python main.py ranking --nacionales --meses 24` | Muestra el ranking en la terminal |
| `python main.py jugador "Ana Rojas"` | Muestra el progreso de un jugador |
| `python main.py exportar "Copa Apertura"` | Guarda un torneo en el formato de la EGD (`.h9`) |
| `python main.py renombrar "Ana Roja" "Ana Rojas"` | Cambia un nombre en todos los archivos |
| `python main.py --carpeta ejemplo actualizar --abrir` | Lo mismo, con el país de ejemplo |

## Antes de empezar

- **Todo lo que subes es público**, también los archivos CSV. No escribas documentos de identidad, teléfonos,
  correos ni direcciones de jugadores, y publica solo fotos de personas que lo autorizaron.
- El nivel inicial de cada jugador es el rango que declaró en su primer torneo cargado.
- Para otro alojamiento (Cloudflare Pages, Netlify), ejecuta `actualizar` y sube la carpeta `publicar/`.

## Documentación

- [docs/archivos.md](docs/archivos.md): cada archivo, sus columnas y ejemplos.
- [docs/funcionamiento.md](docs/funcionamiento.md): cómo se calcula, qué torneos cuentan, avisos y problemas frecuentes.

## Origen y licencia

Basado en el sistema del Ranking de Go de Chile, creado por Francisco González (Kamelotusky).
Licencia [MIT](LICENSE): se puede usar, copiar y modificar, conservando el aviso de autoría.
