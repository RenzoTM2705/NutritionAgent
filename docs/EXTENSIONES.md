# Extensiones

Una extensión adapta NutritionAgent a un caso concreto: límites, avisos, preguntas y guía. **Contiene datos, nunca código.** Se instala en Configuración → Extensiones desde un archivo `.nutriext`.

## Formato

Un `.nutriext` es un ZIP de hasta 1 MB con cuatro JSON en la raíz y nada más. Cualquier otro archivo, clave, operador o ruta hace que se rechace.

| Archivo | Contenido |
|---|---|
| `manifiesto.json` | `formato` (1), `id`, `nombre`, `version`, `app_minima`, `descripcion`, `autor`, `alcance`; opcionales `revisado_por`, `revisado_en` y `salud` |
| `reglas.json` | `{"reglas": [...]}`, hasta 100 |
| `textos.json` | `mensajes` (los que citan las reglas) y `guia` (apartados con título, texto y fuente) |
| `fuentes.json` | `id`, `titulo`, `url` (solo `https`) y `anio` |

`"salud": true` muestra la vista Salud, activa la guía en el chat y obliga a aceptar el aviso antes de activar la extensión.

Hay un ejemplo completo en [`ejemplos/mas-fibra-menos-sal`](ejemplos/mas-fibra-menos-sal). Para empaquetar y comprobar una carpeta:

```powershell
.venv\Scripts\python.exe tools\dev\crear_extension.py docs\ejemplos\mas-fibra-menos-sal
```

## Reglas

Todas llevan `id`, `tipo` y `texto`. Todas menos `preguntar` llevan también `fuente` y, si hace falta, `cuando`.

| Tipo | Qué hace |
|---|---|
| `maximo`, `minimo`, `rango` | Límite de una `metrica`, por `dia` (por defecto) o por `porcion` |
| `evitar` | Alimentos que no se sugieren y se marcan si aparecen (`alimentos`, con excepciones en `salvo`) |
| `avisar` | Igual, pero solo avisa |
| `informar` | Muestra cuánto se ha anotado de un hábito, sin juzgarlo. `referencia` puede citar la pregunta con la cifra del médico |
| `tema` | Muestra un texto en el chat cuando el mensaje menciona alguna de sus `palabras` |
| `preguntar` | Dato que solo sabe el usuario: `si_no`, `numero`, `opcion` o `fecha`, con `ayuda` opcional |

- **Métricas:** `kcal`, `proteina_g`, `grasa_g`, `carbo_g`, `sodio_mg`, `potasio_mg`, `fosforo_mg`, `fibra_g`, `azucares_g`, `grasa_saturada_g`.
- **Hábitos** (se anotan en Salud): `agua_ml`, `cafeina_mg` y `alcohol_bebidas` por `dia`; `ejercicio_min` y `fuerza_sesiones` por `semana` (los últimos 7 días); `presion_sistolica` y `presion_diastolica` por `lectura`.
- **Cifras:** `{"valor": 2000}`, `{"valor": 0.8, "por_kg": true}` (por kg de peso) o `{"respuesta": "id-de-pregunta"}`. Con `valor` y `respuesta` juntos, manda la respuesta del usuario. Con `por_kg`, `peso` puede citar una pregunta con el peso que se debe usar. Sin ninguna cifra disponible, no hay meta.
- **Condiciones** (`cuando`, deben cumplirse todas): `dato` es `edad`, `peso_kg`, `sexo` o `respuesta:id`; `operador` es `igual`, `distinto`, `desde`, `hasta` o `sin_respuesta` (se cumple mientras la pregunta esté vacía). Si falta el dato, la regla no se aplica y la pantalla de Extensiones lo dice.

## Cómo se evalúan

- Estados: `cumple`, `cerca` (más del 80 % del máximo), `supera`, `por_debajo` (de un mínimo), `en_curso` (hoy todavía no se alcanza), `informa` y `sin_datos`.
- **Un total incompleto nunca «cumple» un máximo.** Solo se afirma que lo supera si lo conocido ya lo pasa.
- Una receta o un plato se compara con el máximo del día: «cerca» si una porción se lleva más del 40 %. Es un criterio de la app, no clínico. Al estimar un plato en el chat se suma también lo ya registrado ese día.
- Si un objetivo personal choca con una regla, manda la regla y se explica. Entre dos extensiones, manda el límite más estricto.
- «¿Qué me falta hoy?» descarta lo que hay que evitar y lo que no cabe en los límites, y señala los alimentos sin dato.

## Seguridad y privacidad

- El paquete se lee en memoria: no se extrae a disco ni se ejecuta nada.
- Antes de instalar se muestran su contenido, el aviso de alcance y su SHA-256. Los que no publica el proyecto se marcan como «No oficial».
- El archivo instalado se vuelve a comprobar al cargarlo. Si cambió o falta, sus límites dejan de aplicarse y la app avisa.
- Las reglas se calculan en el equipo. Ni sus límites ni las respuestas se envían a una IA remota.
- Los paquetes están en la carpeta local de la app y las respuestas en `05-Extensiones/` de la bóveda, en texto plano. Quitar una extensión conserva las respuestas, salvo que se pida borrarlas.
