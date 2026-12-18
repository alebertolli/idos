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

## Segunda E2E e inspección económica — 2026-12-17

- Commit `804e5ace07373fd0e091396ee17be29e07beb424`: CI [50058560200](https://github.com/alebertolli/idos/actions/runs/50058560200) success en Python 3.11/3.12. Pruebas Research/calidad: 71 passed; recovery/colas/cooldown/cuarentena e interrupción antes del reemplazo atómico: 70 passed.
- E2E [50058597175](https://github.com/alebertolli/idos/actions/runs/50058597175): completó ASML/COMPOUNDER y AAPL/MULTIBAGGERS, escenarios y Assessment; 3 oportunidades y 0 entradas Buy List. ASML obtuvo 65, bloqueado por RULE_008; AAPL obtuvo 60, bloqueado por RULE_005/RULE_008. XLE siguió CASH_FALLBACK. No se operó cartera ni se publicó el sitio.
- Artefacto 17119995139, SHA-256 del ZIP `092b07c23c9c9634617810c92f60360245391ff45b32344849b973743796a986`, retención hasta 2026-12-31. Gemini mantuvo error de clave inválida; Groq alcanzó cuota 429 y OpenAI completó tareas por fallback.
- La inspección posterior detectó una hipótesis de ASML que describía crecimiento del FCF hacia 2.8 mil millones USD sin base trazable ni consenso sustentado. Por lo tanto el éxito técnico de esa ejecución NO certifica su calidad económica.

### Correcciones derivadas de los artefactos

1. Se unifica la coerción numérica entre Research y Assessment, preservando faltantes y ceros medidos. Se elimina también en Research la fórmula sustituta de ROIC. D/E deja de dividirse por 100 por ser mayor que 1: Yahoo ya convierte su porcentaje en el adaptador; StockAnalysis reporta un ratio (1.45 sigue siendo 1.45).
2. Las series de estados financieros conservan moneda y escala explícitas de la página, sin multiplicar EPS por millones. Las bases para hipótesis se expresan en unidades de moneda y mantienen período, cierre y URL. Un cache sin denominación explícita no se promueve mediante la moneda global de otro proveedor. La evidencia Research deja de aplicar una moneda global a campos mezclados.
3. El generador recibe esas bases. Todo objetivo financiero absoluto debe copiar una base exacta, mantener su métrica y moneda, y no denominar crecimiento a un importe inferior. Se permite el mismo único reintento de hipótesis; si no corrige, no se reemplaza el DDD anterior ni se llega a Assessment. Las predicciones relativas y los supuestos siguen sujetos a revisión económica: este control no comprueba cualquier frase libre del modelo.
4. La base aceptada se persiste en YAML/SQLite y se muestra con la predicción. No se inventa FX ni consenso. Los identificadores de organización/proyecto/cuenta en errores de proveedor se redactan también.
5. El sitio marca las evaluaciones históricas con intrínseco sin sustento, retira su contribución de valoración y oculta su convicción agregada del ranking hasta reevaluación. Conserva el expediente histórico sin simular una autorización nueva.

Impacto: cambios en normalización compartida, evidencia del parser, contrato de hipótesis y lectura del sitio. Campo opcional `financial_baseline` compatible con expedientes anteriores; no hay cambio de tabla SQLite ni migración destructiva. Los datos previos sin moneda/escala requieren Refresh/Research para disponer de esa evidencia, no se completan por suposición. Fuente del caso de regresión: [ASML financials](https://stockanalysis.com/stocks/asml/financials/), encabezado «Financials in millions EUR»; los importes se usan como prueba de unidades del proveedor, no como certificación de su exactitud contable.

Validación focalizada posterior: 70 passed en 6.73 s, incluyendo parser → base normalizada → persistencia YAML/SQLite, rechazo de escala/moneda/crecimiento incoherentes y conservación de D/E. La suite completa actualizada y una nueva ejecución live se registrarán con sus resultados antes del cierre. La repetición con Gemini, Groq y OpenAI y los datos públicos/contexto Research de AAPL, ASML y XLE fue autorizada expresamente por el gestor, con máximo dos investigaciones fundamentales y sin efectos en producción.

### Contraste externo adicional de las bases

Se contrastaron los caches de la segunda E2E con fuentes primarias, sin usar la tesis generada como evidencia de sus propios datos:

| Dato | Reconstrucción independiente | Resultado |
| --- | --- | --- |
| Apple ingresos FY2026 | USD 478,834 millones en el estado oficial | Historia del proveedor 478,834 millones; scalar de estadísticas USD 478.83 mil millones, diferencia de redondeo. |
| Apple FCF FY2026 | Cálculo CFO 145,097 − PPE 9,041 = USD 136,056 millones | Coincide con historia 136,056 millones y scalar redondeado 136.06 mil millones. |
| ASML ingresos TTM al 2026-09-27 | Q4 2025 + nueve meses 2026 = EUR 39,473.5 millones | Historia del proveedor 39,474 millones; consistente por redondeo. El scalar de estadísticas 44.98 mil millones tiene denominación diferente/no reconciliada; no hereda EUR por mezclar proveedores. |
| ASML FCF TTM | CFO 22,725.3 − PPE 1,563.0 = EUR 21,162.3 millones; incluyendo intangibles 162.9 adicionales, EUR 20,999.4 millones | La historia de StockAnalysis 21,162 corresponde a PPE. La definición de ASML incluye intangibles. No equiparar ambos FCF ni tratar la base del proveedor como FCF ajustado propio o valoración independiente. |

Fuentes: [Apple FY2026 estados oficiales](https://www.apple.com/newsroom/pdfs/fy2026q4/FY26_Q4_Consolidated_Financial_Statements.pdf), [ASML Q3 2026 estados presentados en SEC](https://www.sec.gov/Archives/edgar/data/937966/000162828026065813/financial_statementsxusx.htm) y [definición de FCF de ASML](https://ourbrand.asml.com/asset/9078cf4d-91fd-4dd9-a5d5-d1caab6dc046/2026_07_15_Presentation-Investor-Relations-Q2-2026.pdf). Los cálculos son reconstrucciones de esta auditoría; no se ejecutó conversión FX. ROIC del proveedor no se certifica por este contraste de ingresos/caja: exige definición NOPAT/capital invertido y reconciliación separadas. Tampoco se certifican todas las afirmaciones narrativas por pasar el contrato de hipótesis.

## Tercera E2E y precisión del control de unidades

Código `56ac9b2bef58444b4763e2b2d1fac87992e9bab6`: CI [50061165019](https://github.com/alebertolli/idos/actions/runs/50061165019) success en 3.11/3.12. E2E [50061225455](https://github.com/alebertolli/idos/actions/runs/50061225455) falló la aceptación integral: ASML terminó hypothesis_validation_failed por falta de base exacta en H1 después del único reintento; AAPL/MULTIBAGGERS completó y quedó BLOCKED (61, RULE_005/RULE_008). Refresh sin errores, 3 oportunidades, 0 Buy List y replay histórico sin errores de integridad. El sitio no presenta ASML como Research completado.

Se reprodujo además un defecto del control mediante prueba determinista: «ventas High-NA» con unidad «unidades» es una cuenta operacional y no debe compararse con ingresos monetarios. Se corrige ese caso conservando la obligación de base para importes y para FCF/beneficios; no se cambia ningún umbral económico. La ejecución fallida no conservaba la hipótesis rechazada, por lo que no se atribuye su H1 a esa causa sin evidencia. Se añade el resultado rechazado y sus bases al evento de validación en YAML/SQLite, preservando el DDD anterior. Pruebas focalizadas tras la corrección: 12 passed; recovery/presentación: 73 passed. Una nueva ejecución acotada comprobará el caso real con esta observabilidad.

## E2E integral de dos estrategias — 2026-12-18

Commit `c7bf8aa0012803fb76b2607f0fd7d77484d62449`: CI [50062868989](https://github.com/alebertolli/idos/actions/runs/50062868989) success en Python 3.11/3.12. Suite local 965 passed, 1 skipped (572.35 s). E2E [50295602620](https://github.com/alebertolli/idos/actions/runs/50295602620) success; artefacto 17226652300, SHA-256 `1fd40a90b38ac35ed8ae789a5f0ebef76a4b1151995454e7a4d4680928baffd5`, vence 2027-01-01. El resumen persistido registra `errors=[]`, 3 oportunidades públicas, 0 Buy List y 0 errores de replay histórico. ASML/COMPOUNDER: Research completo con 4 hipótesis; Assessment 65, BLOCKED por RULE_008. AAPL/MULTIBAGGERS: Research completo con 3 hipótesis; Assessment 60, BLOCKED por RULE_005/RULE_008. XLE no dio señal para Research sistemático. Gemini: clave inválida HTTP 400; Groq: cuota HTTP 429; OpenAI completó fallback.

Inspección del contenido: los objetivos financieros de AAPL usan ingresos FY2026 USD 478,834 millones y FCF FY2026 USD 136,056 millones como bases y períodos explícitos. ASML usa ingresos TTM EUR 39,474 millones y FCF TTM EUR 21,162 millones con URL/fecha, sin inventar conversión FX. Sin embargo, las metas de «crecimiento» de ASML eran base + 1 EUR: una diferencia nominal que no constituye un umbral económico útil. Se añade rechazo determinista de incremento menor o igual a una unidad monetaria y una prueba con el caso observado (9 passed); no se impone un porcentaje mínimo de crecimiento inventado. La salida previa permanece en el artefacto para auditoría; una ejecución posterior debe comprobar la nueva regla. La descripción de ASML como compounder y las aseveraciones sobre High-NA siguen pendientes de contraste editorial; el score técnico no certifica una oportunidad invertible. El FCF de ASML debe leerse con la definición de la fuente detallada arriba.

### Control de metas relativas — ejecución 50296915620

El commit `5da978bd0c49259ec672a99c504a259f00496bc8` tuvo una E2E [50296915620](https://github.com/alebertolli/idos/actions/runs/50296915620) fallida: ASML no avanzó a Assessment, AAPL sí. El evento conservó las cuatro hipótesis rechazadas. H1 y H2 propusieron crecimientos relativos del 10% de ingresos y 5% de FCF, con la base exacta en EUR, pero la magnitud declaró `unidad: porcentaje`. El validador no reconocía esa palabra completa y la trató como objetivo monetario absoluto, provocando un falso rechazo de moneda. Se añade `porcentaje`/`percentage` al conjunto de unidades relativas y regresión con el texto real (9 passed). Para porcentajes no se exige igualdad con la moneda de la base; sí se conserva su período y procedencia para trazabilidad. Queda pendiente confirmar el cambio en E2E live y no se interpreta el porcentaje previsto como forecast validado.

La siguiente E2E [50298942845](https://github.com/alebertolli/idos/actions/runs/50298942845), commit `4d0ab53c6b9a6bf3ba17ebf4069bfffdc3178968`, volvió a bloquear ASML mientras AAPL completó Assessment/BLOCKED. El evento demostró que H2 y H3 eran crecimientos/márgenes relativos con unidades calificadas (`porcentaje; umbral...`, `porcentaje; mínimo`), todavía no reconocidas; no eran importes monetarios sin base. El parser ahora admite ese prefijo sólo si la métrica es relativa y la unidad no contiene moneda. Prueba focalizada 9 passed. En el mismo resultado, una hipótesis de precio de ASML usó EUR para una cotización de referencia USD: queda como inconsistencia económica abierta y requiere un control específico de moneda de cotización antes de usarla para decisión. Los rechazos observados son evidencia de fail closed, pero esta última ejecución no acredita un E2E completo de dos estrategias. La ejecución [50295602620](https://github.com/alebertolli/idos/actions/runs/50295602620) sí recorrió ambas hasta Assessment; su inspección motivó los controles adicionales. Ninguna de estas pruebas constituye autorización de compra ni certificación de tesis.

## Confirmación final de la ruta E2E — 2026-12-18

Commit `cca077dac91b2e34b9e0bde3922509006261e284`: CI [50299858556](https://github.com/alebertolli/idos/actions/runs/50299858556) success (Python 3.11 y 3.12); E2E aislada [50299907981](https://github.com/alebertolli/idos/actions/runs/50299907981) success. Artefacto 17226469695, SHA-256 `69d9d61aa43b252b4c8d19a95152431adc7b1977ecd7d03f64670accac449f66`, vence 2027-01-01. Resumen persistido: errores=[], 3 oportunidades, Buy List=0, replay histórico sin errores. ASML/COMPOUNDER completó Research (3 hipótesis) y Assessment BLOCKED por RULE_008. AAPL/MULTIBAGGERS completó Research (3 hipótesis) y Assessment BLOCKED por RULE_005/RULE_008; ninguna aprobación de board. XLE siguió la ruta de señal sin oportunidad sistemática elegible.

La inspección de hypotheses.yml encontró en ASML crecimiento de ingresos TTM +5% y FCF TTM +5%, cada uno con base de estado financiero fechada; AAPL registró crecimiento FY2027 +3% frente a FY2026 y margen de FCF de 25% como objetivos, sin tratarlos como hechos consumados. Las predicciones de rentabilidad son hipótesis, no valoración independiente. El contrato evita la meta trivial de base + 1 y acepta unidades porcentuales calificadas. Persisten límites editoriales: definición de FCF de ASML distinta entre proveedor y compañía, ROIC sin reconciliación independiente, calidad causal de las tesis y moneda de cualquier futura predicción de precio absoluto. El éxito técnico no convierte los scores en ranking de compra confiable. Para decidir con esos ratios hace falta cerrar estas revisiones y actualizar los expedientes históricos mediante Research/Assessment sobre la versión corregida.
