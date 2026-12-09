# E-DF — Smoke gate of the cycle with animals and no people (D-F)

Worktree analizado: `/Users/davidflorezmazuera/Downloads/MalariaSentinel-integ` (rama `sim/integracion-individualizacion`). Solo lectura: no se ejecutaron tests ni el motor (escribirían en `runs/`).

Referencias de archivo: `catalog.yaml` = `mal-core/src/mal_core/abm/tests/scenarios/catalog.yaml`; `E-DF.json` = `mal-core/src/mal_core/abm/tests/scenarios/E-DF.json`; `harness.py` = `mal-core/src/mal_core/abm/tests/scenarios/harness.py`; `test_bite_scenarios.py` = `mal-core/src/mal_core/abm/tests/test_bite_scenarios.py`; salidas = `runs/_check_current/_pools/E-DF/seed20262099/`.

## 1. Qué debería medir (teoría)

Según el catálogo (`catalog.yaml:1140-1165`):

- Una hembra sin personas al alcance hace el ciclo gonotrófico completo sobre animales: pica a un animal de su celda (regla D-F, `odd-2010-malariasentinel.tex:1807`), pone huevos en un criadero y los huevos eclosionan en larvas.
- Es un gate de humo: comprueba que el ciclo funciona de extremo a extremo, no la biología. Las constantes del ciclo no tienen fuente citada (S5/L6, `odd-2010-malariasentinel.tex:1845`). El supuesto S1 (encontrar un animal es picarlo) sobreestima las picaduras donde la densidad es alta.
- Criterio declarado (`catalog.yaml:1160-1165`): gate binario, `eggs_max > 0` y `larvae_max > 0` (máximo sobre los días).

Setup declarado (`catalog.yaml:1146-1151`): celda fila 8, columna 4 del AOI sintético, con animales `host_static` y sin personas; 800 criaderos candidatos en la celda; 5 mm de lluvia al día durante 14 días; 100 hembras buscadoras de huésped en el centro de la celda; semilla fija 20262099.

Lo que el texto dice que se verifica (`catalog.yaml:1152-1159`): D-F, la picadura sobre animal, el ciclo gonotrófico, la búsqueda del criadero, la oviposición y la eclosión están conectados.

## 2. Qué mide hoy (práctica) — con cifras de las salidas observadas

Archivos presentes para E-DF (no hay `runs/_check_current/E-DF/`, ni `E-DF.observed.json`, ni `E-DF.baseline.json`, ni `transmission_debug.jsonl`, ni GIF). El informe real es `runs/_check_current/_pools/E-DF.pools.observed.json` más 49 ficheros en `_pools/E-DF/seed20262099/`: `cohort.json`, `aquatic.json`, `day001..day014` (`.json` y `.tif`), `*_day0NN_aquatic.json`, `pool_metrics.json`, `run_manifest.json`, y la copia `model_constants.yaml`.

**Gate (`_pools/E-DF.pools.observed.json`):** `passed: true`, modo `gate`. `eggs_max` = 3743 (pass), `larvae_max` = 3443 (pass). Una sola réplica (semilla 20262099), así que `se = 0`.

**Serie diaria (`cohort.json`, índice 0 a 13):**

| día (cohort) | vivas | huevos | larvas | notas |
|---|---|---|---|---|
| 0 | 88 | 0 | 0 | 12 muertes el primer día |
| 6 | 36 | 0 | 0 | |
| 7 | 29 | **3743** | 0 | primera puesta (máximo de huevos) |
| 8 | 26 | 121 | **3443** | máximo de larvas |
| 9 | 24 | 0 | 2877 | |
| 10 | 20 | 0 | 2312 | |
| 11 | 18 | 0 | 1831 | |
| 12 | 15 | 1710 | 1430 | segunda puesta |
| 13 | 14 | 203 | 2724 | `eggs_end`, `larvae_end` |

Suma de hembras vivas-día: 549. Hembras con 100 al inicio; 14 vivas al final.

**Manifiesto de la corrida (`run_manifest.json`):**
- `rounds`: `df_encounters` 154, `df_misses` 0, `female_days` 154, `no_human_rounds` 154, `human_rounds` 0, `human_meals` 0, `split_animal` 0, `split_person` 0, `jump_distance_sum_m` 0.
- `heuristic_mode` `approx`; `heuristic_model` `tree:coluzzii-R50+wind-tree-703cad2511`; `cascade_version` `cascade-paso8c-v1+mobility-2d`; especie `coluzzii`.
- `non_human_bites`: `p_animal` 0.6, `animal_search_radius_m` 50, `animal_jump_radius_m` 50, `animal_ratio_reference` 0.406.
- `female_days` es, según `mosquito_submodel.hpp:122`, las hembras buscadoras que participan en la ronda, no los días vivos (549).

**Criaderos (`pool_metrics.json`):** 781 criaderos formados de 800 candidatos; `wet_fraction` 0.976; `water_fraction_formed_pools` 0.993; `rain_loss_fraction` 0.165; `loss_fraction` 0.193.

**Acuático (`aquatic.json` y `day0NN_aquatic.json`):** día 14 total 2927 (huevos 203, larvas 2724; L1 1613, L2 1111). Numeración de los ficheros desde 1: el fichero `day008_aquatic` contiene los 3743 huevos que en `cohort.json` aparecen con índice 7 (ver sección 5).

**Lectura:** el gate pasa, y el ciclo produce puesta, eclosión y una segunda puesta hacia el día 12. Los números son consistentes entre `cohort.json`, `aquatic`, `pool_metrics` y el gate. La única cifra que no concuerda es la del catálogo (3 449 larvas frente a 3 443).

## 3. El GIF frente al catálogo (qué se ve, qué debería verse, fotogramas revisados)

No hay GIF para E-DF. Búsqueda en `runs/_check_current` (`find -iname '*.gif'`, y `_pools/E-DF` en concreto): 0 resultados para E-DF. Los GIF que existen son de otros escenarios (E00 a E19, E10 variantes, E27 bajo `_pools/E27_*`). El catálogo lo dice explícitamente (`catalog.yaml:1174-1175`): "No transmission GIF is the object of this scenario." Además `run_pool_scenario` usa `enable_transmission=False` por defecto (`harness.py:1043`), y no existe `transmission_debug.jsonl` para E-DF.

Fotogramas revisados: ninguno. No hay nada que extraer ni inventar. El catálogo no pide ninguna imagen, así que no hay comparación que hacer.

## 4. Tests — tabla

Ninguno de los tests de E-DF se ejecutó en esta revisión.

| test (archivo:línea) | qué afirma | tipo (gate/pin/fidelidad) | ¿puede pasar sin medir? |
|---|---|---|---|
| `test_bite_scenarios.py:33` `test_bite_ids_are_e28_and_e_df_and_e27_belongs_to_the_mobility_plan` | E-DF está en `BITE_IDS` y existe `E-DF.json` | registro (no mide nada) | sí |
| `test_bite_scenarios.py:87` `test_agent_generator_expands_once_and_is_not_sent_to_the_engine` (aserción en :96-97) | E-DF expande a 100 hembras y `humans == []` | fidelidad (expansión, sin motor) | sí; no toca el ciclo |
| `test_bite_scenarios.py:124` `test_bite_metrics_condition_on_the_human_round` | la métrica `eggs_max`/`larvae_max` es el máximo de la serie (datos fabricados, no E-DF) | fidelidad de la función | sí; solo prueba la función con datos inventados |
| `test_bite_scenarios.py:191-199` `test_e_df_gate_eggs_and_larvae_appear_with_animals_and_no_people` (`needs_binary` en :190; se salta fuera de darwin, :25-26) | `exit_code == 0`; `eggs_max` y `larvae_max` medios > 0; `human_meals == 0`; `df_encounters > 0`; `human_rounds == 0` | **gate real** (ejecuta el motor) | parcialmente: `exit_code` no falla si la métrica falta (`pending`, `harness.py:802-803`), pero `pv.aggregate["eggs_max"]` lanza `KeyError` si falta, así que no pasa en vacío. No se ejecuta fuera de darwin |
| `test_scenarios.py:272` `test_catalog_documents_every_scenario` (E-DF vía `BITE_IDS`, `harness.py:45`) | E-DF tiene entrada de catálogo con los 10 campos no vacíos (`CATALOG_FIELDS`, `test_scenarios.py:268`) | registro / documentación | sí; solo comprueba que el texto existe |
| `test_scenarios.py:93` y `:107` (`parametrize` sobre `ALL_IDS`) | no incluyen E-DF (`ALL_IDS` = E00-E19, `harness.py:40`) | — | — (E-DF queda fuera) |
| `test_pool_scenarios.py:93-110` (`parametrize` sobre `POOL_IDS`) | no incluyen E-DF (`POOL_IDS` en `harness.py:43`) | — | — (E-DF queda fuera del test de esquema) |
| `mal-core/tests/` | sin referencias a E-DF (grep sobre `mal-core`, `.py`, `.cpp`, `.yaml`, `.json`) | — | — |

Otras comprobaciones: no hay `xfail` ni `skip` específicos de E-DF; el único `skip` es `needs_binary` (solo darwin). En Linux, el gate de E-DF no se ejecuta.

## 5. Inconsistencias (catálogo vs JSON vs código vs salidas)

1. **Cifra de larvas en el catálogo.** `catalog.yaml:1168-1170` dice "hatches into 3 449 larvae on day 8". `cohort.json` día 8 tiene `n_larvae` 3443, y el gate da `larvae_max` 3443. El catálogo tiene 6 larvas de más.
2. **Numeración de días.** `cohort.json` es 0-based (`day` 0 a 13; los 3743 huevos están en `day` 7). Los ficheros `day001..day014` y `*_aquatic` son 1-based (los 3743 huevos están en `day008_aquatic`). El catálogo usa "day 7" y "day 8" en la numeración del cohort sin decirlo.
3. **El catálogo promete más de lo que el gate mide.** `catalog.yaml:1141-1145` (purpose) y `:1152-1159` (implies) hablan de picadura sobre un animal de su celda, búsqueda de criadero y oviposición. El `expected` (`:1160-1165`) y `E-DF.json:52-66` solo tienen `eggs_max > 0` y `larvae_max > 0`. Que D-F ocurra (`df_encounters > 0`, sin personas) solo lo comprueba el test (`test_bite_scenarios.py:199-200`), y eso no figura en el catálogo. Nada comprueba que la picadura sea en la celda de la hembra.
4. **"Respeta el esquema congelado" no está respaldado.** `catalog.yaml:1171-1173` (verified_now) lo afirma, pero el test de esquema solo cubre `POOL_IDS` (`test_pool_scenarios.py:93`, `harness.py:43`), y E-DF no está ahí. El test `test_pool_scenarios.py:77` valida un fixture de ejemplo, no `E-DF.json`.
5. **"Las cien hembras pican animales el primer día" no es observable.** `catalog.yaml:1168-1170` (today) lo afirma. Los datos son agregados (`df_encounters` 154 en total). No hay `transmission_debug.jsonl` ni registro por picadura para E-DF, y `enable_transmission` es `False`. Dato sin verificar.
6. **Gate que puede pasar con una métrica sin observar.** `harness.py:802-803`: si la métrica no está, el resultado es `pending`, y `exit_code` (`harness.py:525-531`) solo falla con `fail`. Un gate sin la métrica pasa en silencio. (Este fallo es del arnés, pero afecta a E-DF.)
7. **Una sola réplica.** `E-DF.json:6-9`: `replicas: 1`, `seeds: [20262099]`. El gate descansa en una semilla; no hay varianza ni robustez.
8. **Descripción del test.** `test_bite_scenarios.py:8`: "(no people, animals, rain)" es ambiguo. E-DF tiene animales y lluvia de 5 mm/día (`E-DF.json:35-50`); la frase debería decir "con animales, sin personas, con lluvia".
9. **Ficheros nombrados.** La petición menciona `E-DF.observed.json` y `E-DF.baseline.json`. No existen; el equivalente es `_pools/E-DF.pools.observed.json`. No es una inconsistencia del escenario, pero hay que saberlo para leer las salidas.
10. **Binario frente al código.** `abm/bin/mal_abm_fast_darwin` tiene fecha 9 dic 08:43; la salida de E-DF es de 09:02. `git status` del worktree muestra cambios sin commitear en `mosquito_submodel.cpp`, `host_cascade.cpp`, `config.cc`. No se puede confirmar que el binario se compiló desde ese estado. Sin verificar.

## 6. Datos que el escenario necesitaría observar y hoy no puede leer fácilmente

Para decir "la hembra pica un animal de su celda, pone huevos en un criadero y los huevos eclosionan" hace falta leer estado interno que hoy solo existe agregado.

- **Por hembra:** id, estado (buscadora, grávida, en reposo), edad, etapa gonotrófica, días desde la última picadura, número de puestas, huevos por puesta, id del criadero de la puesta. Hoy: solo contadores diarios en `cohort.json`.
- **Por picadura:** día, id de la hembra, celda, id del animal, tipo de ronda (D-F acertada o fallida), posición. Hoy: `df_encounters` agregado; el registro por día solo con `enable_transmission` y `transmission_debug.jsonl`.
- **Animales:** posición, especie, número por celda. Hoy: `livestock: []` en E-DF; no hay salida de la población animal.
- **Criaderos:** estado por día (formado o seco, área, huevos y larvas por instar, desarrollo) para todos los criaderos. Hoy: `aquatic.json` solo da los 10 primeros.
- **Lluvia a criadero:** cuántos criaderos se forman y se secan cada día. Hoy: solo el agregado `pool_metrics`.
- **Constantes efectivas en tiempo de ejecución:** duración del ciclo, radio de búsqueda D-F, `p_animal`. Hoy: parte está en `run_manifest.json`; las del ciclo no.
- **Eventos:** oviposición, eclosión, muerte con causa, transición de estado de cada hembra. Hoy: ninguno.
- **Control:** poder fijar el estado de una hembra en un día dado, parar en el día d y leer el estado sin parsear ficheros. Hoy: solo se puede sembrar el estado inicial (`agents`).

Esto alimenta una API de observación/control: lectura de estado por entidad y por día, registro de eventos tipados, y parada/lectura en un día concreto.

## 7. Acciones concretas para pulir el escenario, priorizadas

**P0 (bloquea que mida lo que dice):**
- a. Hacer que el gate mida lo que el catálogo dice. Añadir a `E-DF.json` expectativas para `df_encounters > 0` y `human_meals == 0` (el tipo `metric_bound` solo admite `gt`/`lt`; hace falta `eq` o `lt: 1`), y reflejarlas en `catalog.yaml:1160-1165`. Alternativa: reducir `purpose`/`implies` (`:1141-1159`) a lo que el gate mide.
- b. Que una métrica no observada en un gate falle y no pase en silencio: en `harness.py:802-803`, un gate con `pending` debe contar como fallo (o al menos registrarse en `exit_code`).

**P1:**
- c. Corregir 3 449 por 3 443 en `catalog.yaml:1169`, o generar la cifra desde la salida.
- d. Documentar la numeración de días del catálogo (índice 0-based de `cohort.json`), o unificarla con los ficheros 1-based.
- e. Añadir E-DF al test de esquema (una lista propia o `POOL_IDS`), o quitar "respeta el esquema congelado" de `verified_now`.
- f. Quitar de `today` la frase "pican animales el primer día", o verificarla con un registro de picaduras (depende de la API de la sección 6).

**P2:**
- g. Aumentar las réplicas de E-DF (3 a 5 semillas) para tener varianza (`E-DF.json:6-9`).
- h. Corregir la redacción de `test_bite_scenarios.py:8`.
- i. Registrar en el catálogo o en la salida el commit o hash del binario, y comprobar que coincide con el worktree.
- j. Revisar el balance de huevos entre día 7 y día 8 (3743 huevos, después 121 huevos y 3443 larvas): la pérdida de unos 179 huevos no tiene trazabilidad.

## 8. Dictamen

**Dictamen: parcial.** El gate mide que aparecen huevos y larvas (pasa: 3743 y 3443), y eso coincide con el `expected` del catálogo. No mide lo que el texto del catálogo dice además: la picadura sobre animal en la celda de la hembra, la búsqueda del criadero y la oviposición. El test añade `df_encounters > 0` y `human_meals == 0`, pero esas comprobaciones no están en el catálogo ni en el JSON del gate. La cifra de larvas del catálogo no coincide con la salida, y "bita el primer día" no es observable.

**Confianza: alta** en las cifras de las salidas y en las inconsistencias de texto (lectura directa de ficheros y líneas). **Media** en el comportamiento de los tests: no se ejecutaron (escribirían en `runs/`), así que el análisis de "puede pasar sin medir" es de lectura del código.
