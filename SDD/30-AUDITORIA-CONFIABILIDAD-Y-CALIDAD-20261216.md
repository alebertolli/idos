# Auditoría inicial de confiabilidad y calidad de IDOS — 2026-12-16

## Objetivo

Determinar si IDOS puede utilizarse para filtrar y priorizar activos con datos trazables y comparables, ratios reproducibles, categorías coherentes y tesis sustentadas en evidencia. Demostrar por separado: (a) integridad operativa de Discovery, Research/AOIF, recuperación, Assessment, autorización y publicación; (b) calidad económica de la información y estabilidad del ranking.

El cierre exige que cada conclusión material pueda reconstruirse desde fuente, fecha de observación, período financiero, moneda, unidad, fórmula e identidad de oportunidad. Que un workflow termine en success no satisface este objetivo.

## Alcance de esta primera revisión

Se revisaron las especificaciones vigentes, código y resultados públicos remotos, el último DDD y sus logs, persistencia y publicación, y se contrastó preliminarmente una muestra de cuatro empresas con publicaciones primarias externas. No se implementaron correcciones de runtime, no se alteraron datos operativos ni autorizaciones y no se lanzaron proveedores, órdenes, simulación o workflows nuevos.

La mención del gestor a “A1” no se encontró como categoría literal en configuración/documentación local ni en los valores exactos del dataset publicado. Se solicitó aclaración. ASML, AAPL, NVDA y COST son una muestra preliminar; no se afirma que pertenezcan a A1. La aceptación de una categoría concreta queda pendiente de identificar su definición.

La copia local estaba en codex/skip-empty-monthly-ddd-20261020, HEAD 312df8ab0, detrás de su remoto y con numerosos cambios ajenos sin confirmar. Se preservó íntegra. Se auditó el remoto fijado a un SHA para no confundir cambios locales con comportamiento desplegado.

## Corte y evidencia

- main: [8c70cac61fd411d4a7d676d786a0bcff6419e099](https://github.com/alebertolli/idos/commit/8c70cac61fd411d4a7d676d786a0bcff6419e099).
- Dataset público: [data.json](https://alebertolli.github.io/idos/data.json), generado 2026-12-16T02:13:14.634314-03:00. SHA-256 de los bytes descargados: 2ce7fa8089fb00284c8f2c0b3648a14795171ec05f7d7562c607f55e29876e4c. La URL es mutable; los conteos siguientes corresponden exclusivamente a este corte.
- 214 oportunidades: 150 MULTIBAGGERS, 62 COMPOUNDER y 2 MOMENTUM_ETF; 207 UNDER_RESEARCH y 7 UNDER_DEEP_DD. Buy List contiene una entrada: ASML/OPP-20261022-001.
- DDD observado: [49723277848](https://github.com/alebertolli/idos/actions/runs/49723277848), entrada main/95ad86751a6d00b13e889ce57cd724255f45dcc9, job 153171739679. La reanudación del branch de resultados y el merge posterior se observan en logs; no se presume que todo el trabajo haya corrido exclusivamente sobre el SHA de entrada.
- Research persistido en 367117d2063e8938e767624da9011a302133c68e y publicado por PR #963 en el SHA de main citado.
- CI de main: [49724453342](https://github.com/alebertolli/idos/actions/runs/49724453342), success.
- Pages: [49724469665](https://github.com/alebertolli/idos/actions/runs/49724469665), build y deploy success. Se abrió el dashboard real y se verificaron Buy List y ficha ASML mediante interfaz.
- Contratos relevantes: SDD/requirements.md, SDD/25.PLAN-E2E-EN-RAMA-DE-PRUEBA.md, SDD/26.AUDITORIA-FUNCIONAL-COBERTURA.md, SDD/28-AUTONOMIA-RAMPA-RESEARCH.md y SDD/29-AUTONOMIA-BUYLIST-E-INVALIDACION.md, leídos en el SHA auditado.
- La política vigente de Buy List admite automáticamente cuando pasan los gates. Los registros históricos que exigen revisión humana no representan por sí solos el contrato operativo actual.

## Verificación 1 — Funcionamiento E2E

### Evidencia positiva y límites

El último DDD completó un Research real para COST/OPP-MB-COST, ejecutó Assessment y persistió/publicó los resultados. Convicción 53; recomendación BLOCKED; fallaron RULE-001/003/005/008. Esto demuestra ejecución de ese trayecto con bloqueo final, no aprobación de la calidad completa del Research.

El checkpoint publicado registra pending=[], paused=false, last_successful_batch_size=1 y next_batch_size=2. El log no despacha continuación porque no queda trabajo vencido fuera de cuarentena. Existen 17 casos en cuarentena, que no deben contabilizarse como Research completado. Esta observación no prueba idempotencia frente a una interrupción ni los objetivos agregados de disponibilidad/recuperación de la especificación.

Los logs contienen Gemini HTTP 400 contra gemini-3.8-flash y Groq HTTP 429. Hubo fallback y el trabajo terminó; por tanto success oculta degradación de proveedores. No se atribuye el 400 a una causa exacta sin revisar la respuesta y configuración efectiva. No se verificaron credenciales ni se expusieron valores secretos.

### Hallazgos

| ID | Prioridad | Observación verificable | Impacto y trabajo requerido |
| --- | --- | --- | --- |
| F-01 | Alta | 181/214 oportunidades no tienen price_date. En cache/ASML.json, AAPL.json y COST.json el último precio del 2026-12-15 es NaN; existe un cierre finito del 2026-12-14. SiteBuilder._market_price sólo examina el último elemento y devuelve ausencia ante NaN; _load_opportunity conserva el precio antiguo propio del expediente. | La misma ASML aparece a 1560.54 en MULTIBAGGERS y 1303.08 en COMPOUNDER. El precio y el upside no son comparables. Corregir saneamiento en ingreso/persistencia y resolver el último par precio-fecha válido con una política explícita de antigüedad; nunca inventar una cotización ni presentar el refresco del cache como fecha de precio. |
| F-02 | Alta | 212/214 escenarios publicados son invalid_pending_revision. Los DDD persistidos de ASML, AAPL y NVDA eran válidos en su fecha de análisis. El builder llama validate_scenario_analysis sin pasar fecha histórica; el validador exige as_of_date igual a hoy. | Un escenario histórico se vuelve “inválido” al día siguiente, aunque su horizonte no haya vencido. Separar validez al generarse, vigencia actual y revalidación para una decisión nueva. No relajar la exigencia de evidencia actual en autorización. |
| F-03 | Alta | ASML figura AUTO_APPROVED y está en Buy List mientras su ficha muestra RULE-008 bloqueada por F-02. Publica intrinsic_value=2112.82, exactamente el target_consensus.promedio del 2026-11-26. El opportunity.yml no contiene base independiente de valoración en sus campos raíz. | La corrección de SDD/29 limpia consensos heredados al reevaluar; el dato publicado muestra que la migración no está demostrada para ASML. Auditar también conviction y decisión completa antes de concluir su revocación; mostrar o retirar consistentemente el dato no respaldado y reevaluar con reglas vigentes. |
| F-04 | Media | NVDA aún muestra PENDING_HUMAN_REVIEW con reglas históricas pasadas, aunque el contrato vigente es automático. | Verificar cobertura y finalización de la migración acotada y sus causas de omisión. No aprobar NVDA por conservar gates antiguos. |
| F-05 | Media | Gemini 400 y Groq 429 en run exitoso; 17 cuarentenas persistidas. | Exponer salud de proveedores, último éxito útil, cobertura del universo y cuarentena. Medir fallos por candidato y por proveedor; revalidar configuración y recovery sin ampliar gasto de forma implícita. |

## Verificación 2 — Calidad de datos, categorías, ratios y tesis

### AAPL — Datos core contrastados; tesis y categoría requieren revisión

Los [estados financieros FY2026 de Apple](https://www.apple.com/newsroom/pdfs/fy2026q4/FY26_Q4_Consolidated_Financial_Statements.pdf) permiten reproducir:

| Métrica FY terminado 2026-09-26 | Cálculo externo | Cache IDOS | Resultado |
| --- | --- | --- | --- |
| Ingresos | USD 478.834 mil millones | USD 478.830 mil millones | Compatible con redondeo del proveedor |
| Margen operativo | 158063 / 478834 × 100 = 33.01% | 33.01% | Coincide al redondeo mostrado |
| Crecimiento de ingresos | (478834 / 416161 − 1) × 100 = 15.06% | 15.06% | Coincide |
| FCF | CFO 145097 − capex 9041 = USD 136.056 mil millones | USD 136.060 mil millones | Compatible con redondeo |

El mismo documento muestra crecimiento anual de Servicios de 12.96%. El supuesto Bull de más de 20% debe presentarse como aceleración hipotética y justificar sus drivers. No se considera un dato probado.

La clasificación publicada es quality_at_fair_price y explica ausencia de descuento significativo, pero opinion_valoracion dice infravalorado. Los hechos numéricos se mezclan en inferencias_llm y hechos_verificados está vacío. La tasa de adopción de Vision Pro que sostiene parte del upside necesita evidencia específica. IDOS bloquea la oportunidad por convicción/asimetría; eso no corrige la contradicción editorial.

### ASML — Negocio respaldado; precio y valoración no certificados

La [publicación oficial Q3 2026](https://www.investor.asml.com/news-releases/news-release-details/asml-reports-eu11.7-billion-total-net-sales-and-eu5.0-billion-net-income-q3-2026) respalda fortaleza operativa: ventas trimestrales EUR 11.662 mil millones y margen bruto 57.5%, con perspectivas de expansión de capacidad. No certifica el valor intrínseco USD 2112.82 ni los objetivos de escenarios.

El expediente justifica infravaloración mediante la diferencia con el consenso de analistas. Sus escenarios USD 900/2800 se apoyan en extremos del consenso y narrativa; falta una valoración independiente reconstruible. Un consenso de dos agregadores tampoco prueba independencia de sus datos subyacentes.

La hipótesis publicada afirma crecimiento del FCF de al menos 15% y a la vez usa como predicción EUR 7.5 mil millones para FY2027, mientras el resumen cita aproximadamente EUR 23.7 mil millones TTM. Los períodos son distintos; sin un puente y una base FY comparable no se puede presentar el umbral 7.5 como prueba de crecimiento. Las 30 unidades High-NA requieren contrastar un guidance o modelo de capacidad concreto.

Clasificar el negocio como compounder puede ser razonable, pero no elimina su exposición al ciclo de inversión de semiconductores ni demuestra infravaloración. El ranking actual no es fiable para esta oportunidad por F-01/02/03.

### NVDA — Potencia operativa respaldada; errores materiales de investigación

La [publicación oficial Q3 FY2027 de NVIDIA](https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-third-quarter-fiscal-2027) respalda demanda y escala del negocio, pero sitúa el producto en Vera Rubin; la hipótesis del expediente sobre un lanzamiento de “Hopper+” en Q2 2027 no queda respaldada y contradice esa hoja de ruta vigente. Debe revisarse, no tratarse como hecho.

Research presenta cobertura de intereses 0 como riesgo aunque su snapshot de entrada dice N/D (sin dato verificado) y el ratio normalizado figura unavailable. Ausente no equivale a cero ni demuestra incapacidad de pagar intereses.

El expediente deja nueve de diez ratios de la revisión MULTIBAGGERS como unavailable y conserva un estado financiero global good/5 de 5 métricas core. Son coberturas diferentes; la etiqueta good no certifica todos los ratios ni toda la tesis.

El precio de entrada al Research del 2026-11-19 estaba fechado 2026-10-26 (215.52), el publicado es 148.52 y no trae fecha; falta reconstruir y verificar la serie de mercado. Intrinsic_value 246.67 coincide con el consenso, sin evidencia aquí de modelo independiente. El B/R alto no basta para admitir o priorizar el activo.

### COST — Bloqueo final observado; narrativa y supuestos pendientes

El [8-K y resultados oficiales Q1 FY2027](https://www.sec.gov/Archives/edgar/data/909832/000090983226000181/costex9918-k121026.htm) respaldan el crecimiento de ventas y el modelo de membresía. El [suplemento oficial](https://www.sec.gov/Archives/edgar/data/909832/000090983226000181/costex9928-k121026.htm) identifica beneficios fiscales y arancelarios extraordinarios; una tesis sobre crecimiento sostenible debe distinguirlos del resultado recurrente.

La tesis IDOS habla de margen de seguridad frente al consenso, pero el propio Assessment conserva intrinsic_value ausente y bloquea la asimetría. La hipótesis generada en el último DDD de superar USD 600 es trivial respecto al precio utilizado por ese mismo Research, aproximadamente USD 1036.56; no discrimina si la tesis aporta valor. Los supuestos Bull incluyen un aumento de tarifas en 2025–2026 dentro de una proyección iniciada en diciembre de 2026: separar hechos ya ocurridos de futuros catalizadores.

En Q1, EBIT USD 2920 millones e intereses USD 33 millones permiten una cobertura trimestral aproximada 88.48 veces. Es un ejemplo reproducible, no sustituto de un ratio TTM ni confirmación de todos los ratios de IDOS. La auditoría final debe mantener período y definición.

### Hallazgos transversales

- En 195/214 oportunidades hechos_verificados está vacío; en 140, además, financial_data_quality.status es good. Esto no demuestra que todos sus números sean falsos: demuestra que cobertura core y evidencia de la tesis no son el mismo control.
- Probabilidades de catalizadores sin evidencia de calibración no deben presentarse como frecuencias estimadas verificadas.
- research/rerating.py convierte scores en probabilidades fijas 0.31/0.43/0.55/0.72. La revisión del código confirma la tabla, no calibración histórica. RecoveryAssessmentEngine también usa bases y valores por defecto; falta documentar cobertura por dimensión y sensibilidad a datos ausentes antes de interpretar el score como probabilidad económica.
- “Más alto” no siempre es mejor: ROIC/FCF yield tienen dirección distinta a endeudamiento/múltiplos. Deben compararse período, sector, base contable, moneda y calidad de evidencia. Un ratio extremo puede provenir de denominador pequeño, evento extraordinario o dato ausente.

## Plan implementable y aceptación

| Orden | Trabajo | Prueba requerida | Cierre |
| --- | --- | --- | --- |
| 1 | Congelar corte remoto, mapear requisitos a etapas y distinguir estados históricos de política vigente | Inventario de refs, snapshots, decisiones y fuentes | Línea base reproducible; toda limitación identificada |
| 2 | Corregir precios no finitos y resolución precio/fecha | Regresión con NaN final, fechas desalineadas, precios no positivos, ausencia completa; integración cache → oportunidad/Buy List → HTML | Mismo precio fechado por ticker; ausencia/antigüedad visible; ningún retorno sobre precio no confiable |
| 3 | Separar validación histórica y vigencia de escenarios; reconciliar autorización y migración de valoración | Generación en día D y render en D+1; horizonte vencido; fuente futura; autorización nueva; consenso heredado sin DCF | No contradicción de gates/Buy List; no consenso mostrado como intrínseco; historial inmutable |
| 4 | Auditar recovery y proveedores | Fallos controlados antes/después de persistir, reinicio, duplicación, 429/5xx, cooldown, cuarentena y reanudación | Sin pérdida de cola, duplicaciones ni falso completado; métricas reales de recuperación |
| 5 | Normalizar ratios/categorías y controles de tesis | Recálculo externo en mismos períodos, faltantes vs cero, GAAP/non-GAAP, FX, CAGR, deuda neta y denominadores no significativos; contradicciones y predicción ya satisfecha | Cada ratio con inputs/fórmula/período/fuente; categorías canónicas y tesis coherente |
| 6 | Ejecutar E2E acotada con una muestra confirmada | Discovery → Research/AOIF → hipótesis → Assessment → autorización/bloqueo → persistencia → dashboard renderizado | Estado y datos coinciden entre etapas; no-op separado de trabajo útil; revisión de artefactos y privacidad |
| 7 | Evaluar ranking | Orden antes/después de reconciliar datos; sensibilidad a precios, supuestos y faltantes; comparación dentro de la misma estrategia | Activos no verificables excluidos o identificados; razones de posición en ranking reproducibles |

No se proponen cambios arbitrarios de pesos o umbrales económicos para conseguir aprobaciones. Los requisitos de calibración o nuevas reglas de inversión deben quedar versionados y decididos explícitamente.

## Resultado y trabajo restante

**Conclusión de la revisión inicial: IDOS ejecuta trabajo útil y bloquea algunos casos correctamente, pero el ranking y sus etiquetas económicas aún requieren correcciones y validación. No queda certificado para tomar decisiones sólo por score, upside o B/R.**

Se verificaron logs, resultados persistidos, payload público y la ficha ASML renderizada. Se reprodujeron conteos, la selección defectuosa de precios y el recálculo financiero de Apple. No se ejecutó una suite nueva ni inyección de fallos: no hubo cambio de código y estas verificaciones no equivalen a una nueva E2E integral.

Las correcciones, su análisis de impacto, pruebas, migración y rollback deben implementarse en commits posteriores y comprobarse sobre datos reales. La aprobación técnica no certifica rentabilidad futura ni constituye orden o sizing de cartera.
