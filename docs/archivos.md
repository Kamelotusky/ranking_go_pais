# Archivos

Los CSV van separados por punto y coma y en UTF-8. Las fechas pueden ser `2027-03-13` o `13-03-2027`. Los nombres
se comparan sin distinguir tildes ni mayúsculas, pero deben estar completos y siempre iguales.

| Archivo o carpeta | Qué contiene | ¿Obligatorio? |
|---|---|---|
| `pais.json` | Datos del país y qué torneos cuentan | Sí |
| `torneos/` | Partidas de cada torneo | Sí |
| `resultados/` | Posiciones finales | No |
| `ligas/` y `ligas.csv` | Partidas de ligas, y cómo se agrupan | No |
| `paises.csv` | Jugadores extranjeros | No |
| `jugadoras.csv` | Jugadoras, para mostrar el símbolo ♀ | No |
| `ajustes.csv` | Niveles corregidos a mano | No |
| `distintos.csv` | Nombres parecidos de personas distintas | No |
| `perfiles/` | Clubes, descripciones, ciudades y fotos | No |
| `torneos_9x9/`, `resultados_9x9/` | Torneos 9x9: se muestran, no cuentan | No |
| `torneos_internacionales/`, `resultados_internacionales/`, `internacionales.csv` | KPMC, WAGC y otros que no cuentan | No |
| `manuales/` | PDF para descargar desde la página Info | No |
| `compartir.png`, `icono.png`, `logo.png` | Imagen al compartir, ícono y logo | No |
| `publicar/`, `reportes/` | Se crean solos. No se editan ni se suben | |

## `pais.json`

| Dato | Qué es |
|---|---|
| `codigo` | Dos letras: PE, AR, ES… Viene con ZZ, que no es ningún país |
| `pais`, `gentilicio_plural` | Por ejemplo `Perú` y `peruanos` |
| `titulo` | Vacío: «Ranking de Go de» y el país. Escríbelo si suena mal, como «Ranking de Go del Uruguay» |
| `autor`, `autor_desde`, `contacto` | Pie de la página. Vacío: no aparece |
| `meses_activo` | Meses sin jugar tras los que alguien deja de estar activo |
| `liga_equipos` | Liga de países por equipos. Con prefijo `PGLATC`, los torneos llamados `PGLATC 2027: Perú vs Chile` se agrupan por temporada |
| `internacionales_admitidos` | Partes del nombre de los torneos internacionales que sí cuentan: `["iberoamericano"]` |
| `por_que_internacionales` | Texto opcional para la página Info |
| `otros_torneos` | Campeonatos con página propia que no cuentan. Vienen KPMC y WAGC. Con `"algunas_cuentan": true`, cuentan las ediciones que estén en `torneos/` |
| `manuales` | `[{"archivo": "guia.pdf", "titulo": "Guía", "para": "Para quienes organizan torneos."}]` |
| `patron_privado` | Expresión regular opcional. Si algo en la página calza con ella, no se publica. Para ocho dígitos seguidos: `"\\b\\d{8}\\b"` |

Son textos entre comillas, separados por comas. Si falta una, el programa avisa y no publica.

## Partidas: `torneos/` y `ligas/`

`torneo;fecha;blancas;negras;handicap;ganador;rango_blancas;rango_negras`

- `handicap`: 0 es con komi, 1 es sin komi, de 2 a 9 son piedras.
- `ganador`: B (Blancas), N (Negras) o E (empate).
- Los rangos son los declarados, como `5k` o `1d`. Son opcionales, pero un debutante sin rango parte en 10k.
- No incluyas byes ni partidas que no se jugaron.
- Un archivo puede tener uno o varios torneos, y se pueden cargar en cualquier orden.

## Posiciones: `resultados/`

`torneo;fecha;posicion;jugador;pais;puntos;mms;sos;sosos;rondas`

Solo son obligatorias las cuatro primeras columnas. El nombre y la fecha del torneo deben ser iguales a los de las
partidas. No influyen en el rating. En `rondas` va una ronda por espacio:

| Se escribe | Significa |
|---|---|
| `12+` `12-` `12=` | Ganó, perdió o empató con el jugador de la fila 12 de ese torneo |
| `0+` `0-` | Bye, o ronda que no jugó |
| `12+!` | Ganó porque el rival no se presentó |
| `NN+` | El rival no tiene registro |
| `12?` | No se sabe el resultado |

Es la misma forma de escribir los resultados que usa OpenGotha.

## Torneos en formato EGD (`.h9`)

Es el formato de la European Go Database, que exporta OpenGotha. Un solo archivo en `torneos/` reemplaza al de partidas
y al de posiciones:

```
; EV[Copa Apertura]
; PC[PE, Lima]
; DT[2027-03-13,2027-03-13]
; HA[h9]
; Pl Name                Rk Co Club NBW SOS SOSOS
   1 Rojas Ana           1k PE LIM    2   1     5   3+  2+
   2 Diaz Eva            2k PE LIM    1   3     5   4+  1-
   3 Soto Luis           3k PE LIM    1   3     5   1-  4+
   4 Mora Juan           4k PE LIM    0   2     4   2-  3-
```

- **Revisa `EV` y `DT`** antes de subirlo: son el nombre y la fecha con que aparecerá el torneo.
- Los nombres vienen con el apellido primero. Si el jugador ya está en el ranking, se usa su nombre de siempre. Un
  apellido de dos palabras se une con guion bajo: `Perez_Lagos Eva`. Sin él, `NOMBRE POR REVISAR` avisa cómo quedó.
- `5+` es que ganó al jugador N.º 5. Con hándicap se agrega el color y las piedras: `5+/w2`, con Blancas y dando 2.
- `HA[h9]` son partidas parejas. `HA[h2]` es hándicap según la diferencia de rango menos 2.
- Cada partida está en la línea de los dos jugadores. Si no dicen lo mismo, no se publica y se indica cuál es.
- Si `PC` dice que se jugó en otro país, se toma como Internacional: cuenta solo si está entre los admitidos.
- Si no trae los colores, se anota con Blancas al mejor ubicado. Sin hándicap, el color no cambia el rating.

**Para guardar un torneo en este formato**, en un computador: `python main.py exportar "Copa Apertura"`. Queda en
`reportes/egd/`. Con `--fecha` se elige entre torneos del mismo nombre; `--clase A`, `--komi 7.5` y `--minutos 60` agregan
esos datos. Las victorias por ausencia quedan como `0+`. Si el torneo no tiene tabla de posiciones, no se sabe en qué
ronda fue cada partida: se reparten en la menor cantidad de rondas posible y se avisa. Ese archivo lleva la línea
`; rondas reconstruidas`; si lo subes, la página no muestra esas rondas como si fueran las verdaderas.

## Ligas: `ligas.csv`

`contiene;desde;hasta;liga;unidad`

Reúne en una liga los torneos cuyo nombre contiene un texto, entre dos fechas. La unidad es `fechas`, `grupos` o
`torneos`:

```
Liga de Clubes;2027-01-01;2027-12-31;Liga de Clubes 2027;fechas
```

## Correcciones

- **`paises.csv`** (`jugador;pais`): solo extranjeros, con el código de dos letras. Usa `?` si no sabes cuál es.
- **`jugadoras.csv`** (`jugador`): un nombre por línea. Agrega el símbolo ♀ junto a su nombre; no cambia nada más.
- **`ajustes.csv`** (`jugador;rango;fecha;motivo`): cambia un nivel desde esa fecha. Con la fecha vacía, corrige el
  nivel desde su debut. El motivo se muestra en la página.
- **`distintos.csv`** (`jugador;otro`): dos nombres parecidos que son personas distintas. Así no se vuelve a avisar.

## Imagen al compartir e ícono

Van junto a `pais.json` y son opcionales:

- `compartir.png`: aparece en WhatsApp y redes. Conviene que mida 1200 x 630 píxeles. Necesita `"direccion"` en
  `pais.json`, con la dirección completa de la página.
- `icono.png`: el de la pestaña del navegador. Cuadrado, de 192 píxeles o más.
- `logo.png`: el de la barra de arriba, cuadrado. Si falta, se usa `icono.png`.

## Perfiles y fotos

- `perfiles/perfiles.csv`: `jugador;club;descripcion`
- `perfiles/torneos.csv`: `torneo;fecha;ciudad;rondas;tipo;tentativo;descripcion`. El tipo es Nacional o Internacional.
  En `tentativo`, escribe Sí si los resultados están incompletos o reconstruidos.
- Foto de un jugador: `perfiles/fotos/Ana Rojas.jpg`, con el nombre igual al del ranking.
- Fotos de un torneo: en `perfiles/fotos_torneos/2027-03-13_copa-apertura/`. La portada es `portada.jpg` o la primera.

En un computador, `actualizar` agrega solo a estas tablas los jugadores y torneos nuevos, y crea las carpetas de fotos.
En GitHub no: ahí hay que agregar la fila a mano. Las fotos grandes se achican solas y se les quita la ubicación al
publicarlas, pero **el original que subes a un repositorio público conserva sus datos**. Si te importa, ejecuta antes
`actualizar` en tu computador y revisa la foto.

## Torneos que no cuentan

- **9x9:** partidas en `torneos_9x9/` y posiciones en `resultados_9x9/`, con los mismos formatos.
- **KPMC, WAGC y otros:** partidas en `torneos_internacionales/` y posiciones en `resultados_internacionales/`. Basta
  con las posiciones si no hay partidas. Allí se puede agregar una columna `rango`.
- **`internacionales.csv`:** `torneo;fecha;ciudad;rondas;tentativo;jugadores;nota`, con los datos de esas ediciones.
