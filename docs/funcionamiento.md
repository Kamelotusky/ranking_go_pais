# Funcionamiento

```
Subes un CSV a torneos/  →  GitHub Actions lo revisa  →  calcula el ranking  →  publica la página
                                   │
                                   └─ si hay un error: avisa y la página queda como estaba
```

El programa no guarda nada intermedio. Cada vez parte de cero: lee todos los archivos, ordena los torneos por fecha y
calcula el ranking completo. Por eso:

- Para corregir un resultado antiguo, basta con corregir su archivo.
- El orden en que se cargan los torneos no importa.
- El historial de GitHub muestra quién cambió qué, y permite volver atrás.

## Cómo se calcula

Todas las partidas de un torneo se calculan con el rating que cada jugador tenía al empezar:

```
rating nuevo = rating + con × (resultado − esperado) + bonus

esperado = 1 / (1 + exp(beta(rival) − beta(propio)))
beta(r)  = −7 × ln(3300 − r)
con      = ((3300 − r) / 200)^1,6
bonus    = ln(1 + exp((2300 − r) / 80)) / 5
```

Cada rango son 100 puntos: 10k = 1100, 1k = 2000, 1d = 2100. El mínimo es −900 (30k).

- **Debutantes:** parten con el rango que declararon. Sin rango, en 10k.
- **Ascensos:** quien declara 2 o más rangos sobre el mejor que había declarado parte desde ese rango nuevo.
- **Hándicap:** a Negras se le suman 100 × (H − 0,5) puntos para calcular lo esperado.
- **Incertidumbre (±):** en la ficha y en Comparar, informa qué tan preciso es cada rating y no lo cambia. Parte alta,
  disminuye con las partidas y crece con el tiempo. `ranking.csv` la incluye, junto a `provisional`: «si» en quienes
  tienen menos de 12 partidas.
- **Todos los torneos pesan igual.** Esto y el debut en 10k son decisiones de este sistema, no de la EGF.

Los números están en `ranking/config.py`. Si los cambias, cambia también el texto de Info, en `ranking/plantilla.html`
(busca `function paginaInfo`).

## Qué torneos cuentan

1. Todos los de `torneos/` y `ligas/`, salvo los casos siguientes.
2. No cuenta uno anotado como **Internacional** en `perfiles/torneos.csv`, a menos que su nombre esté en
   `internacionales_admitidos` o sea de la liga por equipos.
3. No cuenta uno cuyo nombre calce con `otros_torneos`, como el KPMC, a menos que diga «clasificatorio», esté anotado
   como **Nacional**, o esa serie tenga `"algunas_cuentan": true`.

Cuando un torneo de `torneos/` no cuenta, aparece el aviso `NO CUENTA` con el motivo.

## Avisos

No detienen el cálculo. En GitHub están en **Actions**, dentro del paso «Calcular el ranking»; en el computador, en
`reportes/avisos.txt`.

| Aviso | Qué hacer |
|---|---|
| `POSIBLE DUPLICADO` | Si es la misma persona, usa `renombrar "Duplicado" "Correcto" --unir`. Si no, anótalos en `distintos.csv` |
| `NOMBRE POR REVISAR` | En un `.h9`, no quedó claro dónde termina el apellido. Únelo con guion bajo en el archivo |
| `REVISAR FECHA` | En un `.h9`, el año del nombre y el de la fecha no coinciden |
| `REVISAR NIVEL` | Declara 3 o más rangos menos que su rating. Se puede bajar en `ajustes.csv` |
| `TORNEO REPETIDO`, `OMITIDO` | El mismo torneo está en dos archivos. Deja uno |
| `PARTIDA REPETIDA` | Se cuenta igual. Revisa que no sea un error de copia |
| `NO CUENTA` | Quedó fuera por las reglas |
| `RESULTADOS`, `PERFILES`, `PAISES`, `FOTOS`, `MANUALES` | Un dato no calza con ningún torneo o jugador. El aviso dice la línea |
| `Jugador nuevo`, `SIN RANGO`, `REINICIO` | Informativos |

## Problemas frecuentes

| Problema | Solución |
|---|---|
| Actions está en rojo en «Calcular» | Abre la ejecución y lee la línea que empieza con `ERROR` |
| Actions está en rojo en «publicar» | Falta **Settings → Pages → Source → GitHub Actions** |
| Actions no se ejecuta | La rama principal debe llamarse `main`. Si Actions está desactivado, actívalo en su pestaña |
| La página no cambia | Espera un par de minutos y recarga con Ctrl + F5 |
| Las tildes se ven mal | Guarda el archivo como «CSV UTF-8» |
| No se puede guardar un archivo | Ciérralo en Excel |

## Trabajar entre varias personas

- Agrega colaboradores en **Settings → Collaborators**.
- Si alguien sin acceso propone un torneo con un *pull request*, GitHub revisa el archivo antes de que lo aceptes.

## Cambiar el código

`python -m unittest` ejecuta las pruebas; GitHub también las corre antes de publicar.

| Archivo | Qué hace |
|---|---|
| `main.py` | Los comandos |
| `ranking/construir.py` | Lee todo y arma el ranking |
| `ranking/motor.py`, `ranking/rating.py` | Torneos y fórmula |
| `ranking/confianza.py` | La incertidumbre (±) |
| `ranking/egd.py` | Leer y escribir torneos de la EGD |
| `ranking/ambito.py` | Qué torneos cuentan y las ligas |
| `ranking/progreso.py`, `ranking/plantilla.html` | La página |
| `ranking/publicar.py` | Deja la página en `publicar/` |
| `.github/workflows/publicar.yml` | Lo que hace GitHub |
