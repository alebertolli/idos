# Correcciones de calidad y validación E2E — 2026-12-16

## Alcance autorizado y objetivo

El gestor aclaró que «A1» fue una transcripción: no existe un segmento solicitado con ese nombre. Autorizó avanzar con las correcciones del diagnóstico y una nueva validación E2E integral. La muestra operativa inicial se acota a AAPL, ASML y XLE, máximo dos Research fundamentales por ejecución, más la ruta sistemática cuando su señal sea elegible.

Objetivo: que Discovery, Research/AOIF, hipótesis, Assessment, autorización/bloqueo, persistencia y dashboard compartan datos verificables y estados coherentes. No se cambian pesos, umbrales de estrategia ni reglas económicas para provocar aprobaciones. Un bloqueo fundado es un resultado válido; un no-op no demuestra el recorrido.

## Análisis de impacto y correcciones

- **Precio y fecha:** `market/quotes.py` resuelve el último cierre positivo y finito unido a su fecha real. Rechaza arrays desalineados, fechas futuras y precios inválidos. El sitio deja de sustituir cotizaciones ausentes por valores antiguos del expediente. Los caches nuevos serializan faltantes numéricos como JSON null, conservando alineación y sin NaN/Infinity. Afecta Refresh, cache y presentación; no inventa ni interpola datos.
- **Escenarios:** el sitio valida reportes históricos contra generated_at y verifica su horizonte actual. Research y autorizaciones nuevas mantienen el contrato estricto de fecha actual. No se convierte un escenario antiguo en evidencia recién investigada.
- **Valoración:** Assessment, autorización automática y presentación comparten el contrato de valoración independiente existente. Un consenso sin base DCF admitida no aparece como intrínseco, target o zona de compra. Una entrada histórica puede permanecer visible para auditoría, con target ausente y condición bloqueante; el render no revoca ni modifica decisiones.
- **Datos ausentes:** normalización conserva ausencia y cero medido como estados diferentes; deja de inferir ROIC mediante ROE/(1+D/E), que no es su definición. Las métricas core faltantes bloquean con las reglas ya configuradas.
- **Antigüedad:** Assessment no renueva last_research_at. Sólo Research puede establecer que hubo investigación nueva.
- **Tesis:** controles deterministas rechazan contradicción explícita de categoría a precio justo frente a opinión infravalorada/sobrevalorada, ausencia de cobertura de intereses interpretada como cero, y predicciones alcistas de precio cuyo umbral ya se cumple. Se conserva el reporte anterior si falla el nuevo Research. El prompt recibe precio y fecha, exige hipótesis aún no satisfechas y distingue supuestos de hechos. Esto no sustituye verificación editorial/externa de todas las afirmaciones del modelo.
- **Proveedores:** se conserva la configuración de modelos. Los errores HTTP registran código y motivo con credencial activa redactada; la salud del servicio conserva el último fallo incluso si un fallback completa la tarea. El 400 de Gemini no se atribuye a un modelo inexistente sin evidencia de la respuesta real.

## E2E reproducible y límites de efectos

`scripts/validate_quality_e2e.py` crea un directorio nuevo de ejecución. Copia configuración y conocimiento público de los tickers seleccionados; nunca copia posiciones, saldos o ledger. Reproduce también el sitio histórico por separado. Ejecuta Refresh real, Discovery COMPOUNDER/MULTIBAGGERS y señal MOMENTUM_ETF; selecciona hasta dos investigaciones fundamentales de estrategias/tickers distintos, pasa los casos completados a Assessment y genera el sitio. Registra resultados por etapa, cobertura, salud de proveedores y fallos. Exige que al menos dos estrategias alcancen validación final y que haya Research fundamental útil.

La entrada quality_e2e del workflow CI usa permisos contents:read, no commitea, no despacha workflows y no publica Pages. No se suministran credenciales de notificaciones o broker. El artefacto incluye resumen, fuentes públicas, resultados y sitio de prueba, con retención de 14 días. Solicitudes previstas: datos de tres tickers y unas cuatro tareas LLM por Research fundamental, más el único reintento de hipótesis si es necesario. Se usan exclusivamente proveedores ya configurados, sin contratar servicios ni modificar límites de gasto.

## Criterios de aceptación

1. Precios finitos y fechados coinciden por ticker entre oportunidades y Buy List; un faltante no se disfraza de cotización actual.
2. Escenarios históricos válidos siguen visibles, horizontes vencidos siguen bloqueados y una autorización nueva no admite escenarios viejos como recién generados.
3. No se publica upside, intrínseco o zona de compra derivados de consenso sin valoración independiente aceptada.
4. Faltante no equivale a cero ni a ratio reconstruido con fórmula sustituta; Research y Assessment conservan sus fechas propias.
5. Pruebas focalizadas, suite de regresión y pruebas de recovery/cola, cooldown y cuarentena, más ejecución live acotada con inspección de persistencia, artifacts y sitio renderizado.
6. Se registra qué activos y estrategias completaron el trayecto, cuáles fallaron y por qué. No se afirma éxito integral si faltan etapas o el proveedor impide completarlas.

## Migración y reversión

Los cambios de lectura soportan caches históricos con NaN; Refresh reescribe los nuevos en JSON estándar. El sitio retira del cálculo las valoraciones heredadas no sustentadas sin borrar expedientes ni decisiones. La actualización efectiva de propuestas operativas queda ligada a su siguiente Assessment/Research; esta prueba no escribe en main. No hay migración de schema. Rollback: revertir el commit de software; conservar historial y artefactos. No restaurar automáticamente aprobaciones revocadas.

## Evidencia de validación

Estado al implementar: 95 pruebas focalizadas de precios, sitio, escenarios, autorización, cache y proveedores pasaron; dos regresiones E2E cache → oportunidades → Buy List → sitio también pasaron. La suite completa, pruebas ampliadas de Research/recovery y ejecución remota quedan pendientes de registrar con sus SHAs y URLs. Esta sección se actualizará con los resultados observados antes de cerrar el trabajo.


## Primera validación observada y corrección adicional — 2026-12-17

- Commit de código: `848fab7b2b4162874dcf18f21e6adcf7aa6664bf`; PR #965.
- CI remoto [49837526831](https://github.com/alebertolli/idos/actions/runs/49837526831): success en Python 3.11 y 3.12. Suite local: 953 passed, 1 skipped, 694.31 s; el skip corresponde al límite Windows ya documentado. Las regresiones finales de normalización/proveedores también pasaron (44 tests).
- E2E live [49837529197](https://github.com/alebertolli/idos/actions/runs/49837529197): falló correctamente. Refresh obtuvo datos de AAPL/ASML/XLE; COMPOUNDER creó dos casos; MULTIBAGGERS admitió AAPL (75.13) y rechazó ASML (52.13) por umbral. XLE tuvo señal -0.8878 y CASH_FALLBACK. No se fuerza su selección.
- Gemini respondió HTTP 400 INVALID_ARGUMENT: API key not valid. Esto identifica credencial/configuración, no inexistencia del modelo. Groq respondió DDD e hipótesis, pero el control rechazó categoría quality_at_fair_price junto a opinión infravalorado. No hubo Assessment ni aprobación nueva. Artifact 17016874932 conserva los resultados y fuentes.
- Se detectó un defecto en el selector de la prueba: elegir primero AAPL/COMPOUNDER impedía cubrir MULTIBAGGERS porque ASML no había pasado ese filtro. La corrección elige la combinación que maximiza estrategias y luego tickers distintos, manteniendo dos investigaciones como máximo; con esa evidencia elige ASML/COMPOUNDER y AAPL/MULTIBAGGERS.
- Research ahora comunica una contradicción semántica al modelo y permite exactamente un reintento DDD completo antes de generar hipótesis. Si persiste, el mismo control sigue bloqueando y conserva el reporte anterior. No se reetiqueta una opinión por código ni se relajan gates.
- El replay de las 214 oportunidades no tiene precios numéricos sin fecha ni discrepancias por ticker. ASML usa 1271.57 al 2026-12-14 en ambos expedientes; intrínseco/target/zona no sustentados quedan ausentes. La vista Buy List renderizada muestra «Valoración independiente sin verificar» y «Target sin definir».

La clave Gemini requiere corrección por el titular en la configuración del servicio; no se leyó ni se modificó su valor. Los fallback existentes permiten continuar validando. La segunda E2E se registrará a continuación.
