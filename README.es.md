# Texture Autoloader

*[Read in English](README.md)*

Un auto-loader de texturas para Maya (Arnold) y Blender. Le apuntás a una
carpeta de texturas exportadas de Substance, y hace fuzzy-match de cada
mesh de la escena contra el set de texturas correcto — por nombre, o por
el material que ya tiene asignado — y te cablea el shader: un
`aiStandardSurface` en Maya, un grafo de nodos con Principled BSDF en
Blender.

Esta herramienta existe porque re-cablear redes de shading a mano
después de cada export de Substance es repetitivo, propenso a error, y
no escala más allá de un puñado de assets. Texture Autoloader convierte
"reconectar 8 mapas de textura por objeto, en 40 objetos" en "escanear
una carpeta, revisar los matches, click en Aplicar".

|                Maya                |               Blender                |
|:-----------------------------------:|:-------------------------------------:|
| ![Texture Autoloader en Maya](docs/screenshot_maya.png) | ![Texture Autoloader en Blender](docs/screenshot_blender.png) |

## Qué hace exactamente

1. **Escanea** una carpeta (opcionalmente recursiva) buscando archivos de
   textura, agrupándolos en sets por el nombre base del asset (quitando
   sufijos de tipo de mapa como `_BaseColor`, `_Roughness`, modificadores
   de resolución/UDIM, etc.).
2. **Matchea** cada mesh seleccionado contra un set de texturas, ya sea
   por el nombre del mesh o por el nombre del material que ya tiene
   asignado (con fallback automático a matching por nombre si el mesh
   todavía no tiene material propio). El matching es fuzzy (tolerante a
   typos/substrings) con un umbral de sensibilidad ajustable.
3. **Preview** del match por objeto y por canal, antes de tocar la
   escena — podés desactivar un canal que no querés, reasignar a mano un
   set de texturas (de una lista que se filtra escribiendo, con los sets
   más parecidos arriba) o un archivo puntual, o agregar un mapa que el
   escaneo no encontró (el botón `+` en Blender, `+ AGREGAR MAPA` en
   Maya). En Maya y Blender, un objeto con set siempre lista baseColor,
   normal, roughness, metallic y AO: uno vacío lo dice (o de qué canal del
   ORM sale) y se puede completar a mano. El preview además marca los
   matches que probablemente estén mal (ver más abajo), así los resolvés
   antes de aplicar.
4. **Aplica**: crea un shader nuevo por objeto y cablea baseColor,
   roughness, metallic, normal, emission, ambient occlusion (multiplicado
   sobre base color), opacity y — sólo si lo activás — displacement. Los
   mapas empaquetados de AO/Roughness/Metallic (`_OcclusionRoughnessMetallic`,
   `_ORM`, `_ARM`, como los del preset "Unreal Engine 4 (Packed)" de
   Substance) se separan por canal en Maya y Blender, y a un normal DirectX
   se le invierte el verde (ver `normal_format`).

   El **modo manual** (elegir archivos a mano para el objeto seleccionado)
   tiene un checkbox *Sumar a los mapas ya aplicados*, activado por
   defecto: los archivos que elegís se suman al material que la herramienta
   ya armó para ese objeto y solo reemplazan un mapa del mismo tipo — por
   ejemplo, sumar un AO a un set que aplicó el Auto-Loader sin perder el
   resto. Desactivalo para rearmar el material solo con esos archivos.
5. **Reporta** qué pasó con cada archivo: `✔` cableado, `✘` sin match /
   sin input para ese canal / error, `–` omitido a propósito (canal
   desactivado, displacement opcional, un duplicado de un mapa ya usado),
   más los sets de texturas que ningún objeto usó.

```
SM_Rock  →  Rock  (95%)  ·  M_Rock_MAT
    ✔ Rock_BaseColor.png → baseColor
    – Rock_Height.png → displacement: no se cablea, el displacement es opcional
    ✘ sin match: Rock_Curvature.png
```

**Conflictos de matcheo**: antes cada objeto se matcheaba por separado,
así que dos objetos podían reclamar el *mismo* set de texturas y uno de
los dos se quedaba calladamente con las texturas de otro asset — el
grafo de nodos perfecto, la asignación mal, y ningún aviso en ninguna
parte. Ahora el preview reporta, con un ⚠ en la fila misma:

- **Conflictos** — dos o más objetos reclamando un mismo set.
- **Matcheos ambiguos** — el segundo candidato está a menos de
  `ambiguity_margin` (por defecto 0.05), con los dos nombres y los dos
  puntajes.
- **Sets sin usar** — los que ningún objeto reclamó, que es normalmente
  donde tenía que haber terminado el objeto que perdió el conflicto.
- **Una asignación 1 a 1 sugerida**, con un set para cada objeto. Es
  sólo una sugerencia: no se aplica nada hasta que la aceptés o
  reasignes a mano, y un set que elegís a mano queda fijo — la
  sugerencia se acomoda alrededor de tu elección en vez de deshacerla.
  Se desactiva con `suggest_conflict_resolution`.

```
⚠  CONFLICTOS — estos objetos compartirían un mismo set
    M_Bombilla  ←  BOMBILLA, BOMBILLA.001, picobombilla
⚠  AMBIGUOS — el segundo candidato está casi igual de cerca
    Text  →  M_Texto_2 (77%)   vs   M_Texto_MC (75%)
→  ASIGNACIÓN 1 A 1 SUGERIDA
    picobombilla  →  M_Bombilla_Pico
```

Los sufijos de duplicado se normalizan antes de comparar, así que el
`Text.001` de Blender y el `Text1` de Maya puntúan como `Text`, y un
nombre que coincide exacto una vez sacado el prefijo de estudio
(`MATE` ↔ `M_Mate`) puntúa 100% — que es justamente lo que hace resaltar
el reclamo más débil del duplicado. Todo conflicto que siga sin resolver
cuando aplicás queda registrado en el reporte.

**Motor de render (Maya)**: Arnold, Redshift o V-Ray, elegido desde la
UI. Lo único que cambia por motor es qué shader crear y a qué input va
cada canal — una plantilla por motor, no una herramienta distinta. Cada
atributo se verifica antes de conectar, así que un nombre que no exista
en tu versión del renderer sale como `✘` en el reporte en vez de romper
la corrida. Blender no necesita selector: el Principled BSDF sirve para
Cycles y EEVEE.

**Presets de naming**: cada estudio customiza los sufijos de export de
Substance (`_BaseColor` vs `_Albedo` vs `_BC`). En vez de editar
`map_types` a mano, nombrás tu convención una vez en el config y la
elegís desde la UI. Los sufijos del preset se buscan al *final* del
nombre, así que los cortos son seguros: `Rock_R.png` es roughness,
mientras que `Car_Rim_BC.png` es base color y no roughness por contener
`_R`.

## Por qué displacement es opt-in, y por qué la detección de UDIM tiene una lista negra

Dos decisiones que conviene conocer antes de usar esto en un asset real:

- **Displacement deforma la geometría real del render.** Cablear un mapa
  de height/displacement sin un scale ajustado a mano y sin subdivisión
  configurada en el mesh deja el objeto con aspecto "inflado". Esta
  herramienta detecta los mapas de displacement y los reporta, pero
  **no** los cablea a menos que actives explícitamente
  `enable_displacement_wiring` en el config.
- **La detección de UDIM está acotada a números de tile 1001–1999, con
  una lista negra de sufijos de resolución comunes** (512, 1024, 2048,
  4096, 8192, 16384). Sin esto, dos exports del mismo mapa en distinta
  resolución (ej. `Wall_BaseColor_1024.png` y `Wall_BaseColor_2048.png`)
  se leen como tiles UDIM por error, lo que rompe el tiling en el
  renderer.

Ambas decisiones salieron de encontrarme con el problema real en
producción, y están documentadas con más detalle en los comentarios del
código donde están implementadas.

## Estructura del repositorio

```
TextureAutoloader/
├── maya/
│   └── texture_autoloader_maya_standalone.py     # pegar en el Script Editor y correr — eso es todo
├── blender/
│   └── texture_autoloader_blender_standalone.py  # Install... este único archivo — eso es todo
├── advanced/                       # versión modular — ver "Versión avanzada / modular" abajo
│   ├── core/
│   │   └── texture_autoloader_core.py
│   ├── maya/
│   │   ├── texture_autoloader_maya.py
│   │   ├── install_shelf_button.py
│   │   └── tests/
│   ├── blender/
│   │   └── texture_autoloader_blender.py
│   └── tests/
├── unreal/                         # port a Unreal Engine — ver unreal/README.md
├── tests/                          # tests de integración, dentro de Maya / Blender / Unreal reales
├── build_standalone.py             # genera los dos archivos de un solo archivo desde advanced/
├── LICENSE
└── .gitignore
```

Los dos builds de un solo archivo se **generan** desde `advanced/` con
`build_standalone.py` — antes eran copias hechas a mano, y divergieron.
Los cambios van en `advanced/`, después se corre el script y se
commitean los dos.

Si solo querés usar la herramienta, todo lo que necesitás es el único
archivo en `maya/` o `blender/` de arriba — nada más en este repo te
importa. `advanced/` guarda una segunda versión, modular, de la misma
herramienta, pensada solamente para quien extienda o mantenga la lógica
de matching en sí; andá directo a
[Versión avanzada / modular](#versión-avanzada--modular) si sos vos,
si no, ignorá esa carpeta por completo.

## Instalación

### Maya

Abrí `maya/texture_autoloader_maya_standalone.py`, copiá el archivo
completo, pegalo en el Script Editor de Maya (pestaña Python) y corrélo
— la herramienta se abre al toque, sin diálogos, sin elegir ninguna
carpeta, nunca. Pegalo de nuevo cualquier vez que quieras volver a
abrirla. Su config/estado/log viven en la carpeta de preferencias de
usuario de Maya, no "al lado del script", porque un script pegado no
tiene una carpeta propia.

### Blender

En Blender: **Edit > Preferences > Add-ons > Install...**, elegí
`blender/texture_autoloader_blender_standalone.py`, activalo. Abrí el
Sidebar del Viewport 3D (tecla `N`) — hay una pestaña **Texture
Autoloader**.

Los dos archivos son completamente autocontenidos (un solo archivo, sin
importar nada del resto del repo) — eso es toda la instalación.

## Versión avanzada / modular

Todo lo que sigue de acá en adelante sólo importa si vas a modificar la
lógica de matching/naming en sí, querés que Maya y Blender queden
siempre perfectamente sincronizados en esa lógica, o querés correr la
suite de tests automatizada. Si solo querés usar la herramienta, no
necesitás nada de esto — ver Instalación arriba.

La versión modular vive en `advanced/`: `advanced/core/texture_autoloader_core.py`
**no depende de Maya, Blender, ni ningún toolkit de UI**. La
normalización de nombres, el fuzzy matching, el colapso de UDIM, el
agrupamiento por tipo de mapa, la persistencia de config/estado, el
logging y la tabla de traducciones inglés/español viven ahí,
compartidos entre los dos front-ends
(`advanced/maya/texture_autoloader_maya.py` y
`advanced/blender/texture_autoloader_blender.py`). Cada front-end sólo
agrega lo genuinamente específico de su aplicación: el cableado real de
nodos de shading, y la interfaz. Por eso las dos UIs nunca quedan
desincronizadas en los textos traducidos — leen de la misma tabla. Los
dos builds de un solo archivo en `maya/` y `blender/` se **generan**
desde estas fuentes con `build_standalone.py`: se edita `advanced/`, se
corre el generador y se commitean los dos archivos generados. No los
edites a mano — `build_standalone.py --check` falla si quedaron viejos.

### Instalar la versión modular

**Maya** — mantené la estructura de carpetas de `advanced/` intacta
(`advanced/maya/texture_autoloader_maya.py` necesita a su hermana
`core/`) y ya sea agregá `advanced/maya/` a tu script path de Maya y
corré
```python
import texture_autoloader_maya as ta
ta.create_ui()
```
o usá el instalador de shelf de una sola vez,
`advanced/maya/install_shelf_button.py` (pegalo en el Script Editor y
corrélo una vez — te pide elegir la carpeta `TextureAutoloader/advanced`,
y agrega un botón al shelf para que las próximas veces sea un solo
click). **No pegues `advanced/maya/texture_autoloader_maya.py` directo
en el Script Editor** — depende de encontrar su carpeta hermana `core/`
en disco, algo que un script pegado no puede hacer; usá
`maya/texture_autoloader_maya_standalone.py` si querés pegar y correr.

**Blender** — mantené la estructura de carpetas del repo intacta y
cargá `advanced/blender/texture_autoloader_blender.py` como *script*
desde el Text Editor de Blender (Run Script), o agregá
`advanced/blender/` al path de `scripts/addons` de Blender vos mismo,
en vez de usar "Install..." directo sobre el archivo (el instalador de
un solo archivo de Blender copia sólo ese archivo, no su carpeta
hermana `core/`, y el addon falla con `RuntimeError: No module named
'texture_autoloader_core'` si lo intentás así). `advanced/blender/` y
`advanced/core/` necesitan seguir siendo carpetas hermanas.

## Configuración

La primera corrida crea `texture_autoloader_config.json` junto al script
que se está ejecutando, con valores por defecto razonables. Opciones
clave:

| Clave | Qué hace |
|---|---|
| `mesh_prefixes` | Prefijos de naming del estudio que se quitan antes de matchear (`SM_`, `SK_`, ...) |
| `match_threshold` | Sensibilidad de fuzzy-match por defecto (0.0–1.0); ajustable por sesión desde la UI |
| `match_mode` | `"object_name"` o `"material_id"` — estrategia de matching por defecto |
| `ambiguity_margin` | Qué tan cerca tiene que estar el segundo candidato para reportar el match como ambiguo (por defecto `0.05`) |
| `suggest_conflict_resolution` | Propone una asignación 1 a 1 cuando hay objetos en conflicto (por defecto `true`; nunca se aplica solo) |
| `enable_udim_detection` | Desactivalo si tu convención de nombres genera falsos positivos de UDIM |
| `preview_slots` | Qué slots de mapa lista siempre el preview, incluso vacíos (Maya y Blender). Los ids que no estén en `map_types` se ignoran |
| `enable_displacement_wiring` | Apagado por defecto — ver arriba |
| `normal_format` | `"auto"` (por defecto), `"opengl"` o `"directx"`. Auto lee `Normal_DirectX` / `Normal_OpenGL` / `_DX` / `_GL` del nombre y, si no dice nada, asume DirectX en un set que tiene un ORM empaquetado |
| `language` | `"en"` o `"es"` — idioma por defecto de la UI |
| `suffix_strip_list` / `map_types` | El vocabulario de tipos de mapa (baseColor, roughness, ...) — extendelo si tu preset de export de Substance usa otros sufijos |

Las preferencias de sesión personales (última carpeta usada, último
threshold, último modo de matching, idioma) se guardan aparte en
`texture_autoloader_state.json`, para que nunca pisen el config
compartido del estudio.

## Tests

Los tests unitarios cubren la lógica de matching sin Maya ni Blender
(`maya.cmds` se reemplaza por un stub):

```bash
pip install pytest
pytest advanced/tests -v        # lógica del core, sin necesitar Maya/Blender/Qt
pytest advanced/maya/tests -v   # wrapper de Maya y cableado, sobre el stub
```

Pero un stub acepta cualquier conexión, así que no puede decir si el
grafo de shading realmente se armó. Para eso está `tests/`: esos scripts
corren adentro de un Maya y un Blender reales, sin interfaz, y revisan el
resultado — y cubren también los builds de un solo archivo, no sólo el
modular. Ver [tests/README.md](tests/README.md):

```bash
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tests/integration_maya.py
blender -b --factory-startup --python-exit-code 1 --python tests/integration_blender.py
```

En `advanced/tests/TESTING.md` y `advanced/maya/tests/TESTING.md` está el
detalle de qué cubre cada suite unitaria y por qué. Ninguna de las dos
capas maneja la UI más allá de construir el diálogo de Qt, así que para
juzgar cómo se siente la herramienta sigue haciendo falta abrirla.

## Limitaciones conocidas

- El fuzzy matching usa [rapidfuzz](https://github.com/rapidfuzz/rapidfuzz)
  si está instalado en el Python de tu Maya/Blender, y si no, cae al
  `difflib` de la librería estándar — sin auto-instalación, sin llamadas
  de red que vos no hayas pedido.
- El port de Blender es más nuevo que la versión de Maya y tiene menos
  uso real acumulado — reportá cualquier cosa rara que veas, en especial
  con UDIM y con nombres de sockets de nodos (Blender renombró algunos
  sockets del Principled BSDF entre versiones).
- Redshift y V-Ray están escritos con los nombres de nodos y atributos
  que documenta cada renderer y verificados contra un stub, pero no
  corrieron en un Maya con esos renderers instalados. Arnold sí está
  verificado en un Maya real.
- El port a Unreal reporta y saltea los sets UDIM (Unreal los importa
  como virtual textures, que necesitan un sampler propio en el master
  material), y no cablea displacement ni separa mapas empaquetados.
- Todavía no hay miniaturas de textura ni "guardar esta configuración de
  canales como preset por personaje".

## Licencia

MIT — ver [LICENSE](LICENSE).
