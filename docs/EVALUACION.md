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

## Límites

- Las reglas comprueban que haya citas válidas, fuentes del tema y cifras respaldadas. No juzgan si la conclusión es médicamente correcta.
- 10 preguntas son pocas: sirven para detectar regresiones, no para dar un porcentaje de acierto general.
- Identificación de alimentos, porciones y cálculo se medirán con el motor de estimación (Fase 3).
