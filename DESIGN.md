# NutritionAgent · Sistema visual

Superficie en modo **Operate**: la persona viene a registrar, consultar y decidir qué comer. El mundo visual sale del banner y del icono de la marca: un robot blanco con visor negro y ojos verde neón, sobre negro.

## Principios

- **El visor como firma.** El compositor del chat es el visor del robot: una cápsula oscura cuyo borde se enciende en verde neón al escribir y "escanea" mientras el agente piensa (cian cuando investiga en internet). Es el único brillo de la interfaz.
- **El neón es acción, no decoración.** `brand-300` (#6FF29A) solo en la acción principal, la selección actual, el progreso hacia el objetivo y el avatar. Texto tinta (`slate-950`) encima.
- **Superficies por elevación.** Fondo `slate-950`, superficies `slate-900` y `slate-800`. Nunca borde y sombra a la vez; sin tarjetas dentro de tarjetas.
- **Controles conocidos.** Pestañas, controles segmentados, inputs y botones estándar. Nada de costumbres de terminal o de "robot".

## Color

| Token | Oscuro | Claro | Uso |
|---|---|---|---|
| Fondo | `slate-950` #070A09 | `slate-100` #E8EEEA | Lienzo |
| Superficie | `slate-900` #111815 | `white` | Paneles, tarjetas |
| Superficie 2 | `slate-800` #1D2622 | `slate-50` | Campos, chips, hover |
| Texto | `slate-100`/`white` | `slate-900` | Cuerpo y títulos |
| Texto secundario | `slate-400` | `slate-500` | Ayudas, metadatos (≥4.5:1) |
| Acento | `brand-300` #6FF29A | `brand-300` relleno / `brand-700` texto | Acción, selección, progreso |
| Visor | `visor-400` #4FD8E3 | `cyan-700` texto | Solo "investigando en internet" |
| Estado | `rose`, `amber` | `rose`, `amber` | Error, aviso |

Los neutros `slate` llevan un leve tinte verde (ver `desktop/tailwind.config.js`). Tema oscuro por defecto; el claro es completo.

## Tipografía

- **Nunito Variable** (`font-display`), redondeada como el logotipo: títulos, nombre de la app, saludo del chat. Peso 800.
- **Inter Variable** (`font-sans`): todo lo demás. Cifras tabulares (`.tabular`) en nutrientes.
- Escala fija en rem, ratio ~1.2. Cuerpo del chat 15 px / 28 px.
- Fuentes empaquetadas con `@fontsource-variable` (sin CDN: la app funciona sin conexión).

## Movimiento

- 150–250 ms, `cubic-bezier(0.16, 1, 0.3, 1)`. El movimiento comunica estado: mensaje nuevo, panel que se abre, agente pensando.
- El avatar (Lottie) tiene estados `idle`, `pensando`, `investigando`, `hablando`, `feliz`, `error`. Con `prefers-reduced-motion` se muestra quieto.

## Estructura

- Rail izquierdo: logo, **Chat**, **Alimentación**, **Configuración**, estado del proveedor IA.
- Chat: conversación centrada (máx. 760 px), compositor-visor abajo, **panel del día** plegable a la derecha (kcal y macros frente al objetivo, comidas del día, historial).
- Alimentación: control segmentado **Recetas / Alimentos**, lista + ficha de detalle.
- Configuración: índice de secciones a la izquierda, formulario a la derecha.

## Recursos

`desktop/public/brand/` se genera con `tools/brand/build_assets.py` a partir de los originales (icono, banner y avatar). El avatar animado se genera con `tools/avatar/build_lottie.py`.
