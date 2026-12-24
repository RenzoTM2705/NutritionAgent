# Estado de NutritionAgent

Última actualización: 2026-12-23. Publicada: `v0.5.0`, con privacidad, evaluación, motor de investigación, micronutrientes, estimación de comidas, importación de recetas, asistente contextual, extensiones y seguimiento de salud. 960 pruebas pasan.

## Entorno

- Proyecto: E:\Proyectos\NutritionAgent
- Bóveda desarrollo: E:\Proyectos\NutritionAgent\data\vault
- Bóveda ejecutable: %LOCALAPPDATA%\NutritionAgent\data\vault
- Backups: <data_dir>.parent\backups
- Modelos Ollama: E:\Ollama\models (variable OLLAMA_MODELS)
- Modelo activo: qwen3:4b-instruct-2507-q4_K_M (2.5 GB, Q4_K_M)
- Python: 3.12.10 en .venv
- Ollama: 0.40.16
- PyInstaller: 6.x
- Inno Setup: 6.x
- Node.js + pnpm para compilar `desktop/` (React + Vite + Tailwind)

## Fases completadas

### Fase 1 — Estructura portable
Estructura de carpetas, venv, .env, .env.example, .gitignore,
bóveda inicial, Git. Sin tests.

### Fase 2 — Cliente Ollama (20 tests)
`app/ollama_client.py`, `app/config.py`, `app/errors.py`.
Conexión, ping, versión, listado de modelos, selección, prueba de
respuesta y JSON estructurado.

### Fase 3 — Sistema de memoria (92 tests)
`app/models/domain.py`, `app/storage/{fs,frontmatter,vault}.py`.
Modelos Pydantic, escritura atómica, backups con retención,
parser de frontmatter, Vault para perfil, objetivos, actividad,
alimentos, recetas y registro diario.

### Fase 4 — Motor nutricional (157 tests)
`app/core/{results,errors,units,nutrition,metabolic}.py`.
Conversión de unidades, cálculo por item, totales diarios, recetas,
BMR (Mifflin-St Jeor), factor de actividad, TDEE y balance.
Regla estricta: nutrientes desconocidos = None, nunca 0.

### Fase 5 — Asistente de configuración inicial
- `app/setup/wizard.py`: lógica pura. 13 tests.
- `app/setup/console.py`: capa Rich.
- `app/setup/checks.py`: estado de Ollama y mensajes. 10 tests.
- `app/main.py`: detecta perfil y lanza asistente o bucle.
- `app/_smoke_setup.py`: humo real. Exit 0.

### Fase 6 — Agente conversacional
- `app/agent/tools.py`: herramientas puras. 10 tests.
- `app/agent/operations.py`: operaciones validadas con Pydantic. 20 tests.
- `app/agent/interpreter.py`: lenguaje natural → operación. 8 tests.
- `app/agent/loop.py`: bucle conversacional. 6 tests.
- `app/_smoke_agent.py`: humo real. Exit 0.

**Incidencia corregida:** `interpretar` no incluía `_SISTEMA_PROMPT`;
el modelo devolvía JSON reflejando el contexto. Corregido.

### Fase 7 — Comandos, edición e integración con main
- `main.py` entra al bucle si hay perfil.
- Comandos: `/hoy`, `/perfil`, `/objetivos`, `/actividad`,
  `/alimentos`, `/recetas`, `/modelo`, `/configurar`, `/ayuda`, `/salir`.
- Comandos desconocidos (`/...`) se rechazan sin llamar al modelo.
- Alta de alimentos (`AltaAlimentoOp`) con confirmación.
- Edición de items (`EditarItemOp`) con confirmación.
- `app/_smoke_fase7.py`: humo real. Exit 0.

**Incidencia corregida:** `main.py` usaba `root_for_backup = project_root / "data"`
fijo. Cambiado a `data_dir.parent` para soportar bóvedas fuera del proyecto.

### Fase 8 — Actividad del día y balance real
- `ActividadDia` en `domain.py` y `RegistroDiario.actividad_dia`. 8 tests.
- Serialización `dia_<campo>` en `Vault`. 6 tests.
- `calcular_tdee_dia` en `metabolic.py`. 9 tests.
- `calcular_balance` usa `calcular_tdee_dia`. 10 tests.
- Operación `registrar_actividad` en el agente, con confirmación
  solo al sobrescribir.
- `app/_smoke_fase8.py`: humo real. Exit 0.

### Fase 9 — Reportes
- `app/core/report_models.py`: modelos de reporte. 9 tests.
- `app/core/reports.py`: generación diaria, semanal, mensual. 8 tests.
- `Vault`: `write_reporte_*` / `read_reporte_*`. 8 tests.
- Comandos `/reporte`, `/reporte-semana`, `/reporte-mes`. 3 tests.
- `app/_smoke_fase9.py`: humo real. Exit 0.

## Fase 10 — Distribución

### Completado

- **10.1** — `docs/DISTRIBUCION.md`: diseño del empaquetado.
  `requirements-dev.txt` con PyInstaller.
- **10.2** — `app/config.py` adaptado a modo congelado:
  - Detecta `sys.frozen` y `sys._MEIPASS`.
  - `data_dir`: `%LOCALAPPDATA%\NutritionAgent\data\vault` por defecto
    en modo congelado. `NUTRITIONAGENT_DATA_DIR` sigue teniendo prioridad.
  - `.env`: `%LOCALAPPDATA%\NutritionAgent\.env`, creado desde
    `.env.example` la primera vez.
  - `backup_root = data_dir.parent / "backups"`.
- **10.3** — PyInstaller:
  - `nutritionagent.spec` (onedir, sin UPX). Desde 0.2.0, con
    `console=False` e icono `assets/nutritionagent.ico`.
  - `run.py` como entry point.
  - Ejecutable generado en `dist/NutritionAgent/`.
  - Probado en local: arranca, asistente, perfil guardado en
    `%LOCALAPPDATA%\NutritionAgent\data\vault\01-Perfil\perfil.md`,
    `.env` creado a partir de `.env.example`.
- **10.4** — Inno Setup: `installer.iss`, instalador por usuario,
  accesos directos, aviso de Ollama, preservación de datos.
- **10.5** — GitHub Releases: `docs/RELEASE.md` con las notas y el
  SHA256 de `v0.1.0`; tag `v0.1.0` publicado.
- **10.7** — Fase 10 fusionada (PR #10).

### Pendiente

- **10.6** — Prueba en máquina limpia (ver `docs/DISTRIBUCION.md`).

## Versión 0.2.0 — App de escritorio (publicada el 2026-12-12)

Tag `v0.2.0` sobre `develop`, release en GitHub con
`NutritionAgent-Setup-0.2.0.exe` (SHA256 en `docs/RELEASE.md`). Además de
lo de abajo incluye: formularios simples con id automático, búsqueda en
USDA, Open Food Facts y web (Tavily), conversación persistente y memoria
del asistente (últimos 6 turnos y botón «Registrar … hoy»).

- `app/desktop.py`: ventana nativa con pywebview que carga la SPA de
  `app/web/dist`. `app/desktop_api.py` expone el backend a la interfaz.
- `desktop/`: React + Vite + Tailwind. Vistas Hoy, Registro, Alimentos,
  Recetas, Asistente y Ajustes, con tema claro y oscuro.
- `app/providers/`: Ollama, API compatible con OpenAI (catálogo de
  proveedores detectados por la API Key) y modo solo memoria.
- `app/security/credentials.py`: API Key en el llavero de Windows.
- `app/settings_store.py`: ajustes en `%LOCALAPPDATA%\NutritionAgent\settings.json`.
- Logo de `assets/nutritionagent.ico` en el `.exe`, el instalador, el
  favicon, la barra lateral y la pantalla de carga (`desktop/public/`).
- `app/search/`: búsqueda de alimentos.
  - `usda.py`: USDA FoodData Central, con `DEMO_KEY` o la clave del
    usuario y un reintento ante errores pasajeros.
  - `openfoodfacts.py`: Open Food Facts, con el buscador nuevo y el
    clásico como respaldo.
  - `traduccion.py`: traducción con la IA o con el diccionario.
  - `web.py`: Tavily más la extracción verificada.
  - `lector.py`: lector sin IA de los formatos habituales de las fichas
    nutricionales. Va antes que la IA, que solo lee lo que el lector no
    entendió.
  - `agregador.py` (`BuscadorAlimentos`): consulta las fuentes en
    paralelo, da avisos por fuente y guarda una caché de 10 minutos.
  - `base.py`: tipos comunes.
- Ajustes → Búsqueda (`desktop/src/views/AjustesBusqueda.jsx`).

## Versión 0.3.0 — NutritionAgent, rediseño y agente investigador (2026-12-16)

- **Renombrado** a NutritionAgent. `app/entorno.py` centraliza el nombre,
  lee las variables `NUTRITIONAGENT_*` con respaldo en `NUTRICIONAGENT_*` y
  copia (sin mover ni borrar) la carpeta `%LOCALAPPDATA%\NutricionAgent`.
  `app/security/credentials.py` copia las claves del servicio de llavero
  antiguo la primera vez que se leen. El instalador mantiene el AppId.
- **Interfaz**: tres pestañas (Chat, Alimentación, Configuración), paleta
  negro + verde neón (`DESIGN.md`), Inter + Nunito empaquetadas, tema
  oscuro por defecto. Hoy y Registro pasan a `components/PanelDia.jsx` y
  `components/Historial.jsx` (cajón). pnpm sustituye a npm.
- **Avatar Lottie** generado por `tools/avatar/build_lottie.py` (7 estados);
  recursos de marca con `tools/brand/build_assets.py`.
- **Agente**: operaciones `investigar`, `buscar_receta_web` y `sugerir`
  (`app/agent/investigacion.py`, `app/core/sugerencias.py`) y guardarraíl
  de tema (`app/agent/tema.py` + reglas del prompt). Sugerencia proactiva
  en el chat vacío (`sugerencia_proactiva`), desactivable.
- **Proveedores**: claves de Google AI Studio (`AIza` y `AQ.`),
  `app/providers/errores.py` distingue modelo de pago, cuota agotada,
  clave rechazada y proveedor saturado; `verificar_modelo` prueba cada
  modelo elegido en Configuración. Reintentos ante 502/503.
- **Búsqueda profunda**: el agente usa Tavily avanzado con el texto
  completo de cada página y, con Gemini, la herramienta URL Context
  (`OpenAICompatibleClient.leer_urls`, API nativa de Gemini). Con la web
  como única fuente activa, la búsqueda de alimentos la usa directamente.
- **Desarrollo**: `tools/dev/bridge.py` expone la API por HTTP para
  probar la interfaz en el navegador (`pnpm dev:bridge`).
- 556 pruebas pasan.

### Auditoría de `develop` (2026-12-11)

Diez correcciones sobre `ce2c2e1`, fusionadas con `--no-ff`: foco y
Escape en los modales, kcal de recetas con las reglas de
`app/core/units.py`, prueba del proveedor en Ajustes, `title` en `Pill`,
días incompletos en ámbar en Registro, pestañas con flechas, imports sin
usar, versión 0.2.0 y URL del instalador. Lint (`ruff`, reglas E, F, W, B):
solo queda `B905` en `app/core/reports.py`, fuera de alcance.

## Hacia la 0.4.0 — Inteligencia del agente (publicada con la 0.5.0)

- **Fase 0, línea base y privacidad:** el perfil y los totales no salen a una IA remota; el agente ve los alimentos relacionados con el mensaje; prompts versionados en `app/prompts/`; banco y evaluador (`docs/EVALUACION.md`).
- **Fase 1, investigación fiable:** `app/research/` (enrutador, Europe PMC, PubMed, evidencia, citas, motor) y `app/storage/cache.py`. Modos Auto, Web y Profundo.
- **Fase 2, micronutrientes:** catálogo en `app/models/nutrientes.py`, cobertura en `app/core/cobertura.py`, completado en `app/services/completar.py`. No alteran la `Fuente` ni kcal y macros. Un total incompleto queda en `None` y `cobertura[...].minimo` guarda la suma conocida.
- **Ciqual (ANSES, Francia):** la edición 2020 está en data.gouv.fr con Licence Ouverte, que permite incluirla en una app citando a la Anses y la fecha. La licencia de la edición que la reemplaza no se pudo comprobar (servidor en mantenimiento). No se ha incluido: USDA ya cubre estos datos.
- **Fase 3, estimación:** `app/estimation/` (motor, porciones, guardado, fotos). `porciones.json` se genera con `tools/dev/generar_porciones.py` a partir de los ZIP públicos de USDA: los valores y los gramos por medida son suyos; cuántas medidas lleva una porción es criterio de la app. La IA solo identifica ingredientes; las cantidades que el usuario no dijo se descartan. Tarjeta en `EstimacionComida.jsx`, fotos en `Fotos.jsx`.
- **Fase 4, recetas propias:** `app/recetas_import/` (`extraer.py` para PDF, Word y texto; `enlace.py` para páginas; `borrador.py` para la IA y las comprobaciones) y `ImportarReceta.jsx`. Reutiliza el motor de estimación con `suponer=False`: sin cantidad escrita no se supone ninguna. `Receta` añade `pasos`, `url`, `sin_contar` y `al_gusto`; los dos últimos hacen que el total sea parcial. `app/core/condimentos.py` decide qué puede ir «al gusto» sin anular las kcal.
- **Enlaces:** la IP se comprueba con la conexión abierta y antes de enviar nada, así que ni una redirección ni un DNS cambiante llegan a la red local. No se usa Trafilatura: basta con `schema.org/Recipe` y un lector propio de HTML.
- **Fase 5, asistente contextual:** `app/assistant/`. `capacidades.py` es el registro cerrado de lo que un botón puede hacer y de qué necesita cada función; `contextual.py` elige las acciones con reglas y recuerda lo mostrado (en memoria), lo usado y lo descartado (`AjustesApp.asistente`, sin nombres de alimentos). `AgentService.ejecutar_accion` lanza la operación: si escribe, solo la propone y la guarda `confirmar`.
- **Fase 6, extensiones:** `app/extensions/` (`paquete.py` valida el formato cerrado; `reglas.py` es el motor, sin IA ni red; `gestor.py` instala, activa y guarda respuestas) y `docs/EXTENSIONES.md`. `AgentService.motor_reglas()` devuelve las reglas activas, y las usan sugerencias, panel, recetas, estimaciones, reportes y el aviso al registrar. No hay paquetes oficiales todavía: `OFICIALES` está vacío. La plantilla de prueba está en `docs/ejemplos/`.

## Versión 0.5.0 — Seguimiento de salud (publicada)

- `app/salud/`: `seguridad.py` (filtro previo a la IA), `registro.py` (`05-Salud/AAAA-MM.md`) e `informe.py` (resumen y hoja para la consulta).
- `app/core/cambios.py`: de dónde viene un exceso en una receta y qué cambiar.
- `Resultado.para_modelo`: lo que puede volver a la IA en el historial; vacío significa nada.
- `tests/test_salud.py`: reglas, conflictos y privacidad. Se omite si `extensiones/` no está en el equipo.
- Las extensiones de salud no se versionan ni se publican sin revisión profesional.

## Reglas fijadas (todas las fases)

- Nutrientes desconocidos: `None`, nunca `0`.
- Fuente explícita: calculado, estimado, parcial, desconocido, pendiente.
- Recetas: si un ingrediente no aporta un nutriente, el total de ese
  nutriente es `None` y la fuente es `PARCIAL`.
- No se inventan densidades g↔ml; requiere que el alimento lo declare.
- El motor no escribe en la bóveda; solo lee y calcula.
- El motor no redondea; devuelve floats.
- Registro diario: lista plana de items (sin desayuno/almuerzo/cena).
- BMR: Mifflin-St Jeor. Factores de actividad 1.2 / 1.375 / 1.55 / 1.725.
- Actividad del día > actividad habitual > nada. Si se usa la habitual,
  el balance es `PARCIAL` y se nota.
- Las sugerencias de qué comer se calculan en Python con la bóveda; el
  modelo no aporta cifras. En las respuestas investigadas, las cifras que
  no aparecen en las páginas se avisan y las citas inválidas se quitan.
- Todo vive en la bóveda. Desde 0.2.0, la única consulta externa es la
  búsqueda (alimentos y, desde 0.3.0, preguntas y recetas del agente), y
  solo cuando el usuario la pide. Va primero a
  USDA FoodData Central y Open Food Facts; la web (Tavily) solo con petición
  expresa y clave propia (la IA es opcional). El resultado no se guarda hasta
  que el usuario elige una opción.
- El modelo nunca escribe valores nutricionales de memoria. En la web los
  extrae de páginas reales, pero cada número tiene que aparecer en el texto
  de la página; la conversión a 100 g la hace la app.
- Las claves de USDA y Tavily nunca caen a `NUTRITIONAGENT_API_KEY`, que es
  la clave de la IA.
- El modelo nunca decide la fecha “porque sí”: si la incluye, es porque
  el usuario la mencionó; el bucle la valida con `parsear_fecha`.
- `.env` y `data/` excluidos de Git. Nunca commitear datos personales.
- Días sin datos no cuentan como 0 en promedios de reportes.
- Si falta un nutriente en algún día con datos, el promedio es `None`.
- Comparación con periodo anterior solo si hay datos del anterior.
- Peso histórico: no disponible. Los reportes lo indican.

## Git

- `main`: versiones publicadas (`v0.1.0`, `v0.2.0`, `v0.3.0`, `v0.5.0`). Se actualiza
  fusionando `develop` por pull request al publicar.
- `develop`: integración. Las ramas `feat/*`, `fix/*` y `docs/*` salen de
  `develop` y vuelven con `--no-ff` (o por pull request).
- Commits en español, con un título corto (`tipo(ámbito): resumen`) y una
  descripción que explica el porqué.
- Remoto: `origin` (GitHub, `RenzoTM2705/NutritionAgent`).
- `.agents/`, `.claude/`, `.codex/`, `.dsh/`, `.opencode/` y `PRODUCT.md`
  son de los asistentes de IA y están en `.gitignore`.

## Incidencias corregidas (histórico)

- **Perfil vacío rompía el arranque.** `Vault.read_perfil` construía
  `Perfil(**meta)` sin filtrar `tipo`/`version` y sin datos mínimos.
  Fix: filtra claves y devuelve `None` si faltan `edad`, `peso_kg`,
  `altura_cm`. Tests en `tests/test_vault_perfil_vacio.py`.
- **`main` usaba `root_for_backup` fijo.** Rompía bóvedas fuera del
  proyecto. Fix: `data_dir.parent`.
- **`interpretar` no enviaba el esquema al modelo.** El modelo reflejaba
  el contexto. Fix: anteponer `_SISTEMA_PROMPT` y envolver contexto.
- **Rama `RegistrarActividadOp` mal colocada** dentro de
  `_confirmar_registrar_actividad` (después del `return`). Movida a
  `_ejecutar_operacion`.
- **`write_registro` perdió el bloque `actividad`** al añadir
  `actividad_dia`. Restaurado. Ambos coexisten en el frontmatter.
- **`test_balance_calculado` y `test_flujo_completo`** esperaban
  `CALCULADO` con actividad habitual. Actualizados a `PARCIAL`.

## Ideas para la 0.4.0 (sin empezar)

- Panel del día: un solo selector de alimentos con búsqueda al escribir.
- Ofrecer unidades (unidad, porción) solo si el alimento tiene
  `peso_referencia_g`.
- Completar desde el chat los ingredientes de una receta web que no
  estaban guardados (buscarlos y guardarlos en un paso).
- Tablas peruanas del INS/CENAN como fuente (revisar antes la licencia).
- Lint pendiente: `B905` en `app/core/reports.py:44`.
- URL Context también en la búsqueda de alimentos web (hoy solo el agente).

## Próximos pasos tras Fase 10

- Firma de código (code signing) con certificado comercial.
- Auto-update.
- Distribución Linux/macOS.
- Integración opcional con Obsidian (no necesaria: los archivos ya son
  Markdown).

## Limpieza y datos de ejemplo

- Los datos de ejemplo de los scripts de humo se eliminaron tras Fase 5.
  Los scripts `app/_smoke_*.py` citados en las fases ya no están en el
  repositorio; la verificación se hace con `pytest`.
- `data/` real del proyecto contiene el perfil del usuario y los datos
  que haya generado. No se versiona.
- `%LOCALAPPDATA%\NutritionAgent\` contiene los datos del ejecutable.
  No se versiona.