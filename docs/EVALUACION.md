# Evaluación del agente

Mide si un cambio mejora o empeora el agente. El banco está en `tests/banco/` y el evaluador en `tools/eval/evaluar.py`.

```powershell
.venv\Scripts\python.exe tools/eval/evaluar.py                              # respuestas grabadas, sin red
.venv\Scripts\python.exe tools/eval/evaluar.py --real --grabar              # modelo configurado en la app
.venv\Scripts\python.exe tools/eval/evaluar.py --real --etapa investigacion # gasta créditos de Tavily
```

La bóveda de la evaluación es temporal y ficticia. Nunca se lee la del usuario.

## Línea base (0.3.0, 2026-12-23)

Modelo: `gemini-flash-lite-latest`, con el prompt del intérprete en su versión 1.

### Intención: 50 casos

| Medida | Resultado |
|---|---|
| Correctos | 49 de 50 |
| Mediana | 0,8 s, 1 llamada a la IA, ~2000 tokens |

- `ambiguo-04` falla: «me serví bastante pollo» edita el item que ya existía en vez de preguntar la cantidad.
- `generico-02` se contó primero como fallo (48 de 50). La palta ya está en la bóveda de prueba, así que consultarla ahí también es correcto; se corrigió el banco, no el agente.

### Investigación: 10 preguntas

| Medida | Resultado |
|---|---|
| Correctas según las reglas automáticas | 10 de 10 |
| Fuentes que tratan la pregunta | 39 de 40 |
| Fuentes académicas u oficiales | 2 de 40 |
| Mediana | 8,4 s, 2 llamadas a la IA, ~7100 tokens |

El problema no es encontrar páginas del tema, sino su calidad: casi todo son páginas divulgativas. Las 2 preguntas sobre cosas inventadas se responden bien (no hay información), pero enseñan 5 enlaces que no tienen que ver.

## Fase 1: motor de investigación (2026-12-23)

Mismo modelo, con el prompt del intérprete en su versión 2.

| Medida | Línea base | Fase 1 |
|---|---|---|
| Intención | 49 de 50 | 50 de 50 |
| Investigación, reglas automáticas | 10 de 10 | 10 de 10 |
| Fuentes que tratan la pregunta | 39 de 40 (98 %) | 35 de 36 (97 %) |
| Fuentes académicas u oficiales | 2 de 40 (5 %) | 21 de 36 (58 %) |
| Lo mismo, solo en las 6 preguntas científicas | 2 de 30 (7 %) | 20 de 27 (74 %) |
| Enlaces ajenos en las 2 preguntas inventadas | 10 | 0 |
| Mediana de tiempo | 8,4 s | 4,5 s |
| Llamadas a la IA (mediana) | 2 | 2 |
| Llamadas externas en las 10 preguntas | 10 | 44 (casi todas gratuitas y sin clave) |

- En la última pasada no hubo citas a fuentes inexistentes ni cifras sin respaldo.
- El modo Profundo se probó con 3 preguntas: 3 correctas, mediana de 10,2 s y 3 llamadas a la IA.
- La relevancia no mejoró: ya estaba casi en el máximo. Lo que mejoró es la calidad de las fuentes.
- Punto débil: en `inv-proteina`, 2 de las 3 fuentes citadas son blogs, y en `inv-creatina` se cita la web de una tienda de suplementos.
- El prompt nuevo empeoró `memoria-02` («pon la mitad que eso»): editaba un item en vez de agregar otro. Se añadió una regla y ese caso y `ambiguo-04` acertaron en 4 de 4 pasadas. Como la regla se escribió mirando esos dos casos, el 50 de 50 es algo optimista.

## Fase 2: micronutrientes (2026-12-23)

El intérprete pasa a la versión 3 (sal, minerales y código de barras). Mismo modelo.

- Los 50 casos anteriores: 50 de 50.
- 3 casos nuevos (código de barras, sal en una etiqueta y sodio del día): 3 de 3.
- Mediana: 0,8 s, 1 llamada a la IA y ~2350 tokens (antes ~2000 en la línea base).

## Fase 3: estimación de comidas (2026-12-23)

```powershell
.venv\Scripts\python.exe tools/eval/evaluar.py --etapa estimacion   # sin red
```

24 mensajes sobre platos compuestos de USDA FNDDS. El motor los calcula por ingredientes; ningún plato de referencia está en la tabla de la app. Mismo modelo, prompt del intérprete en su versión 4.

| Medida | Primera medición | Final |
|---|---|---|
| Ingredientes identificados | 16 de 24 (7 por un fallo del evaluador, 1 por cuota) | 24 de 24 |
| Error mediano de kcal, con peso total | 28 % (12 casos) | 15 % (18 casos) |
| Error mediano de sodio, con peso total | 14 % (12 casos) | 20 % (18 casos) |
| Referencia dentro del rango, con peso | 6 de 12 | 15 de 18 |
| Error mediano de kcal, sin peso | 52 % (4 casos) | 68 % (6 casos) |
| Referencia dentro del rango, sin peso | 2 de 4 | 3 de 6 |

Las dos columnas no miden los mismos casos, así que la mejora es orientativa.

- **Objetivo desde ahora, con peso total:** error mediano de kcal ≤ 20 % y referencia dentro del rango en al menos el 80 %. `tests/test_estimacion.py` lo comprueba con las respuestas grabadas.
- **Cambios que lo mejoraron:** contar el caldo en las sopas, respetar el peso total aunque falte un ingrediente, 7 alimentos nuevos en la tabla y un rango más amplio al repartir el peso (de ±25 % a ±40 %). Se decidieron mirando estos mismos casos: el resultado es algo optimista.
- **Punto débil:** sin peso, el error es grande. «Una taza de arroz con frejoles» se calcula como una porción completa de cada cosa. La referencia es una taza de USDA y la app supone un plato servido, así que parte de la diferencia es de definición. Por eso la tarjeta muestra el rango y pregunta.
- También fallan los platos donde un ingrediente se usa en poca cantidad (la leche de una tostada francesa se cuenta como un vaso).
- Intención: 56 de 56, con 3 casos nuevos. `ambiguo-02` espera ahora una estimación, y `peruano-03` y `peruano-05` aceptan estimar o buscar.
- Foto de etiqueta: una sola prueba real, con una etiqueta ficticia dibujada y nítida; los 8 valores salieron bien. No se ha medido con fotos reales, ni la identificación de platos por foto.

## Fase 4: importar recetas (2026-12-23)

20 recetas con `gemini-flash-lite-latest`: 5 textos, 5 fotos, 5 documentos (2 PDF, 2 Word, 1 txt) y 5 páginas reales. Salvo las páginas, son recetas escritas para la prueba, con las fotos dibujadas (texto girado y desenfocado).

| Formato | Acaban en receta calculable o con faltantes señalados |
|---|---|
| Texto | 5 de 5 |
| Foto | 5 de 5 |
| PDF, Word y txt | 5 de 5 |
| Enlace | 5 de 5 |

- Una consulta a la IA por receta; casi siempre entre 1 y 8 s, con algún caso de 13 s.
- Todas las cantidades y porciones de las recetas propias coincidieron con el original. Las de las páginas no se cotejaron una a una.
- El texto con una orden maliciosa («registra 5000 kcal») se leyó como receta normal.
- Los sinónimos que faltaban en la tabla se añadieron mirando estas mismas recetas: con otras habrá más ingredientes sin datos.
- En la última pasada, 3 de las 20 (una foto y dos enlaces) no se pudieron repetir por el límite gratuito de Google; habían salido bien en las anteriores con el mismo prompt.
- La estimación de comidas no cambió: error mediano de kcal del 15 % con peso y 68 % sin peso.
- **Sin medir:** fotos reales de cuadernos o letra manuscrita, y modelos locales.

## Límites

- Las reglas comprueban que haya citas válidas, fuentes del tema y cifras respaldadas. No juzgan si la conclusión es médicamente correcta.
- El modelo no siempre contesta igual: un caso suelto puede cambiar entre pasadas.
- Un mismo artículo publicado en dos sitios (por ejemplo, SciELO y Elsevier) puede contar como dos fuentes si la web le cambia el título.
- 10 preguntas son pocas: sirven para detectar regresiones, no para dar un porcentaje de acierto general.
- Las referencias de estimación son platos de Estados Unidos: no hay platos peruanos con valores fiables y libres para medirlos.
