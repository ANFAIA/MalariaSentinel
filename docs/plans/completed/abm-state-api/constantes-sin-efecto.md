# Constantes sin efecto al editarlas

Estado: revisión de la rama `sim/abm-state-api` (2026-12-11). Las listas salen de `mal-core/src/mal_core/abm/src/constants_*.txt`, generadas por `mal-core/src/mal_core/abm/tools/gen_unused_constants.py`. Los motivos de las constantes de la API vienen de `mal-core/src/mal_core/abm/src/pybind_module.cpp` (función `change_constant`). Si el código cambia, esta página se debe regenerar o revisar.

## 1. Qué significa esta lista

El inventario tiene 416 entradas de la configuración del modelo. Todas se pueden leer con la API de estado (`read_constants`). Algunas se pueden editar con `change_constant`. Esta página recoge las que, si las editas, no cambian nada: ni el estado de la simulación ni las salidas numéricas.

Cada constante aparece en una de las categorías de la sección 4, con el motivo de una línea. Hay dos excepciones que se explican aparte:

- Las constantes que **solo a veces** no cambian nada (sección 5): dependen de cómo se construyó la corrida.
- Las filas de especie que no son la activa (sección 4.9): se describen con un patrón, no una a una.

## 2. Cómo se aplica una edición

- **Día siguiente.** Una edición aceptada se guarda y se aplica al empezar el día siguiente. Durante un día en curso no se puede editar nada.
- **Condiciones iniciales.** Solo se aceptan antes del primer día. Después de un día completado, la API las rechaza con `READ_ONLY`.
- **Construcción.** Seis constantes (`constants_construction.txt`) solo se leen al construir el motor: el radio de la Tierra, los cuatro pesos de siembra con hospedadores (`host_seeking.*`) y el tamaño de celda del AOI. Un motor ya construido no vuelve a leerlas, así que la API las rechaza. Las charcas y el campo de sitios de enjambre también se fijan al construir, pero si la corrida los generó la API los regenera en la frontera de día (sección 5). `geodesy.earth_radius_m` se rechaza además por protección (secciones 4.7 y 6).
- **Rechazo.** Una edición rechazada no cambia el valor y devuelve un código (`READ_ONLY`, `WRONG_TYPE`, etc.) con el motivo.

## 3. Categorías

| Categoría | Qué significa |
|---|---|
| No la lee nadie | Ningún código del motor ni del pipeline la usa de forma que llegue a un cálculo o a una salida. |
| Validación | La lee solo la validación de configuración. Comprueba rangos o igualdades, pero no calcula nada. |
| Python del pipeline | La lee el Python de preparación de datos (ingesta, cargadores), no el motor. |
| GIF | La lee solo el dibujo del GIF. Cambia la imagen, no el estado ni los números. |
| Identidad | El motor la copia solo a la huella (hash) del modelo cargado. Ninguna dinámica la usa. |
| Condición inicial | Solo cambia algo antes del primer día. |
| Construcción | Se lee solo al construir el motor. |
| Texto | La API solo edita números, booleanos y listas. Los textos se rechazan por su tipo. |
| Especie no activa | Solo se lee la fila de la especie activa (patrón en 4.9). |
| Fijada por la API (`api_fixed`) | La API la deja fija por un motivo propio de cada fila: texto, identidad del artefacto, lectura solo del GIF o solo de la validación. Las categorías de la tabla se corresponden con las listas de `constants_*.txt`: `constants_unused.txt` (No la lee nadie), `constants_python_only.txt` (Python del pipeline), `constants_identity.txt` (Identidad), `constants_construction.txt` (Construcción) y `constants_api_fixed.txt` (Fijada por la API). Una constante puede estar en más de una lista; el motivo de cada una está en su fila. |

## 4. Constantes que no cambian nada

### 4.1 No la lee nadie

| Constante | Motivo |
|---|---|
| `geodesy.metres_per_deg_lat` | Valor derivado: el motor calcula π·R/180 con `kMetresPerDegLat()` (`wire.hpp`). El valor guardado solo lo comprueba el validador. |
| `habitat_types.dynamics.wetland_pluvial` | Ningún código la lee. Además es texto. |
| `ingest.land_mask_threshold` | Solo se carga y se valida (`config.hpp:266-278`). |
| `ingest.ocean_mask_threshold` | Solo se carga y se valida (`config.hpp:266-278`). |
| `ingest.min_dilation_radius_cells` | Solo se carga y se valida (`config.hpp:266-278`). |
| `ingest.residential_from_indoor_frac` | Se copia a `HostCell::residential_fraction` al cargar el paisaje de anfitriones, y nadie la lee (`host_landscape.cpp`). |
| `integration.directed_flight_budget_h` | Ruta muerta: la cascada toma el valor de la fila de especie (`host_cascade.cpp:466-470`). |
| `integration.plume_memory_s` | Ruta muerta: igual que la anterior (`host_cascade.cpp:466-470`). |
| `mating.swarm_markers_source` | Solo se escribe en el registro de la línea de comandos (`run_cli.cpp`). Además es texto. |
| `mobility.indoor_fraction.DAWN`, `.DAY`, `.EVENING`, `.NIGHT` | La máscara de "en casa" se escribe por persona y nadie la consume todavía. El README del ABM lo dice (sección de movilidad). |
| `urban.beta_urban` | Solo alimenta el hábitat urbano persistente, que el GIF no recalcula. Ningún estado ni salida lo recibe (`CPP_IGNORES` en el generador). |
| `version` | Marca del esquema: la escriben los volcados y la valida Python. Nadie más la lee (`NO_READER` en el generador). |

### 4.2 Solo la validación de configuración

Estas constantes solo se comprueban en `mal-core/src/mal_core/config_validation.py`. Ninguna entra en un cálculo.

| Constante | Motivo |
|---|---|
| `mating.p_mate_male_fraction` | Probabilidad. Solo se comprueba que esté en [0, 1] (líneas 355, 615-616). |
| `mating.p_mate_pairs_per_individual` | Probabilidad. Solo se comprueba que esté en [0, 1] (líneas 356, 615-616). |
| `mating.local_swarm_male_offer_factor` | Factor de la oferta de un enjambre local. Solo se comprueba que esté en [0, 1] (líneas 366, 616). |
| `mating.p_mate_size_exponent` | Exponente. Solo se comprueba que sea ≥ 0 (líneas 357, 627). |
| `mating.pairs_intercept` | Intercepto de la ley de cópulas. Solo se comprueba que sea ≥ 0 (líneas 374, 631-632). |
| `mating.pairs_per_male_slope` | Pendiente de la ley de cópulas. Solo se comprueba que sea ≥ 0 (líneas 373, 630-632). |
| `mating.swarm_radius_m` | Parte de la zona de apareamiento. Solo se comprueba que sume con la distancia de detección hasta `mating.swarm_capture_radius_m`, que es la que lee el motor (líneas 375, 621, 638-644). |
| `mating.male_female_detection_distance_m` | Igual que la anterior (líneas 376, 621, 638-644). |
| `habitat_types.num_persistent` | Cuenta derivada de los tipos persistentes. Solo se comprueba su rango (líneas 680 y 931). |

### 4.3 Solo la lee el Python del pipeline

| Constante | Motivo |
|---|---|
| `contracts.env_nc` | Versión del contrato del NC de entrada. La leen el validador y la ingesta Python (`ingest/daily_nc.py`). Además es texto. |
| `gonotrophic.feeding_success_rate` | La lee solo `tools/equilibrium_check.py` (cálculo de equilibrio). El motor la copia y no la usa. |
| `habitat_types.types.0` a `.5` | Orden fijo de los tipos de hábitat. La leen el validador y `habitat/config.py` (se exporta como `HABITAT_TYPES`). El motor solo la carga y la serializa. Son texto. |
| `ingest.coastline_buffer_m` | Ancho de la banda costera. La leen `ingest/daily_nc.py` y `mal-commonlib/.../coastline.py`. |
| `ingest.coastline_resolution` | Resolución del shapefile GSHHG. La lee `mal-commonlib/.../coastline.py`. Es texto. |
| `ingest.fill_frac_valid_max` | Umbral de celda válida. Lo lee `ingest/daily_nc.py`. |
| `ingest.grid_degrees_step_max` | Paso máximo al reconstruir rejillas en grados. Lo lee `ingest/daily_nc.py`. |
| `ingest.nc_compression_level` | Compresión zlib del NC. La leen `ingest/daily_nc.py` y `mal-execution/scripts/make_synthetic_aoi.py`. |
| `ingest.nodata_sentinel_int` | Centinela entero de NoData. Lo leen los cargadores de `mal-commonlib` (`dynamic_world.py`, `ghsl.py`, `host_utils.py`). |
| `ingest.sea_water_floor` | Umbral de agua por fracción de tierra. Lo leen `coastline.py` y `ingest/daily_nc.py`. |
| `ingest.valid_count_epsilon` | Tolerancia para tomar un conteo válido como cero. La leen `dynamic_world.py` y `jrc_gsw.py`. |

### 4.4 Solo la lee el dibujo del GIF

| Constante | Motivo |
|---|---|
| `habitat_types.dynamics.crop_pluvial` | Texto. Solo la lee el dibujo del GIF (máscara de zonas persistentes de `viz.cpp`). |
| `habitat_types.dynamics.open_pluvial` | Texto. Igual que la anterior. |
| `habitat_types.dynamics.surface_persistent` | Texto. Igual que la anterior. |
| `habitat_types.dynamics.urban_persistent` | Texto. Igual que la anterior. |
| `urban.rain_pools_built_damage` | Solo la lee el GIF, que guarda en caché la máscara pluvial en el primer fotograma (`viz.cpp`, `ensure_pluvial_mask`). |

### 4.5 Solo la identidad del artefacto o del modelo

| Constante | Motivo |
|---|---|
| `integration.landing_speed_mm_s` | El motor la copia a la huella (hash) del modelo de rondas que valida el artefacto cargado (`cascade_params_hash`). Ninguna dinámica la lee: la puerta de velocidad no está implementada. Editarla dejaría el modelo cargado desalineado sin aviso. |

### 4.6 Condición inicial (solo antes del primer día)

Estas tres constantes cambian algo, pero solo antes del primer día. Después, la API las rechaza. Además, en algunas corridas tampoco cambian nada (sección 5).

| Constante | Motivo |
|---|---|
| `pluvial.cold_start_z` | Se aplica al construir el motor (`coordinator.cpp:46`) y otra vez en el borde del primer día (`pybind_module.cpp:190-193`). Después se rechaza. |
| `transmission.initial_human_prevalence` | Siembra inicial de personas. Solo tiene efecto con el modelo de transmisión encendido y en el modo `uniform-legacy`. Antes del primer día se siembra de nuevo al instante (`pybind_module.cpp:424-430`, `1105-1106`). |
| `transmission.initial_vector_infected_frac` | Siembra inicial de vectores. Solo tiene efecto con el modelo de transmisión encendido. Antes del primer día se siembra de nuevo al instante (`pybind_module.cpp:424-430`). |

### 4.7 Solo se leen al construir el motor (y una protegida)

| Constante | Motivo |
|---|---|
| `geodesy.earth_radius_m` | Se rechaza (`READ_ONLY`) por protección, no porque no tenga efecto. La malla, las charcas, los hospedadores y el clima se fijan al construir con este radio, y el movimiento de los mosquitos lo lee en cada paso vía `kMetresPerDegLat()` (`mosquito_submodel.cpp:755-756, 783, 816, 1805`). Editarlo a mitad de corrida dejaría posiciones y celdas incoherentes. Ver la sección 6, decisión 1. |
| `host_seeking.indoor_attraction_add` | Solo lo lee la siembra con pesos de anfitrión (`--seeding-mode host-weighted` con paisaje de anfitriones), que se ejecuta una vez al construir (`coordinator.cpp`). |
| `host_seeking.indoor_fraction_rural` | Igual que la anterior. |
| `host_seeking.indoor_fraction_urban` | Igual que la anterior. |
| `host_seeking.urbanicity_add` | Igual que la anterior. |
| `ingest.cell_size_hint_m` | Resolución por defecto del AOI y de la línea de comandos. La malla se construye con la resolución del AOI (`wire.hpp`, `run_cli.cpp`). |
| `pools.block_degrees` | Tamaño de bloque: es la identidad del artefacto de charcas. El generador rechaza otro tamaño (`pool_registry.cpp`). |

### 4.8 Constantes de texto

La API no edita textos. Las constantes de texto que no aparecen en las categorías anteriores son:

| Constante | Motivo |
|---|---|
| `contracts.cogs_state` | Versión escrita en el sidecar de cada salida (`CONTRACT_VERSION`). La API no la edita. |
| `contracts.habitat` | Versión que el constructor de `PoolRuntime` lee al construir (`pool_runtime.cpp`). |
| `host_seeking.heuristic_mode` | Modo de búsqueda (`oracle` o `approx`) elegido al construir el motor. |
| `species.default_species` | Especie activa. Se elige al cargar el proceso. |
| `habitat_types.dynamics.wetland_persistent` | Texto sin motivo propio en las listas. La API lo rechaza por su tipo. |

Los textos de otras categorías (`contracts.env_nc`, `habitat_types.types.*`, `ingest.coastline_resolution`, `habitat_types.dynamics.wetland_pluvial`, `mating.swarm_markers_source`, `species.<fila>.anemotaxis_rule` y `species.<fila>.wind_reference`) están listados en su categoría.

### 4.9 Filas de especie que no son la activa

La especie activa es `species.default_species` (hoy `coluzzii`). Cada fila de especie tiene 34 campos. El patrón es este:

- **En las seis filas**, 11 campos no los lee nadie: `aestivation_supported`, `anemotaxis_rule`, `arrested_daily_survival`, `blood_meal_refractory_days`, `blood_meal_size_ul`, `blood_meal_target_ul`, `eggs_per_ul`, `first_cycle_target_ul`, `meal_size_min_ul`, `weights` y `wind_reference`. Están en `constants_unused.txt`. Dos de ellos son texto.
- **En las cinco filas no activas** (`arabiensis`, `funestus`, `gambiae_ss`, `melas`, `stephensi`), los otros 23 campos se rechazan con el motivo "solo se lee la especie activa". En la especie activa esos 23 campos son los que la API acepta (por ejemplo `flight_speed_ms`, `pref`, `male_daily_survival`).

Con esto, se rechazan 66 + 115 = 181 valores de especie. Ninguna de estas filas cambia nada mientras no sea la activa.

## 5. Constantes que solo a veces no cambian nada

Estas constantes sí cambian algo en algunas corridas. La API las acepta o las rechaza según la configuración con la que se construyó el motor.

| Constante | Cuándo se rechaza | Cuándo sí tiene efecto |
|---|---|---|
| `pools.area_ln_mu`, `pools.area_ln_sigma`, `pools.area_min_m2`, `pools.area_max_m2`, `pools.area_xi_correlation`, `pools.n0_per_km2`, `pools.shoreline_width_m`, `pools.water_block_min_fraction` | Si las charcas se dieron una a una (escenario sin artefacto de charcas). | Con artefacto de charcas: se aceptan y el registro se regenera con la nueva configuración (`pool_runtime.cpp:150-153`). |
| `mating.swarm_markers_per_km2`, `mating.swarm_min_separation_m` | Si el campo de sitios de enjambre no lo generó esta corrida, si ya hay un día completado o si hubo ediciones de entidades. | Antes del primer día, sin ediciones de entidades y con el campo generado por la corrida: se regenera el campo. |
| `species.<fila>.pref` (lista) | Si cambia cualquiera de las entradas `cattle`, `goat`, `sheep` o `wildlife`. Solo las lee la siembra con pesos de anfitrión, al construir. | Cambiar la entrada `human` siempre se acepta. |
| `species.neutral.weights` | Si cambia el peso de la zona bosque (sexto elemento): ningún tipo de charca lo lee. | Cambiar los otros cinco pesos. |
| `mobility.male_fraction_default` | Con paisaje de anfitriones: el sexo sale del paisaje. | Sin paisaje de anfitriones. |
| `transmission.human_infectious_days` | Antes del primer día, con el modelo de transmisión encendido y tras ediciones de entidades (la edición re-siembra a las personas). | Sin ediciones de entidades, o con el modelo de transmisión apagado. |

## 6. Decisiones tomadas por el autor

1. **`geodesy.earth_radius_m` se rechaza por protección, no porque no tenga efecto.** La malla, las charcas, los hospedadores y el clima se fijan al construir con este radio, y el movimiento de los mosquitos calcula grados con `kMetresPerDegLat()` en cada paso (`mosquito_submodel.cpp:755-756, 783, 816, 1805`). Editarlo a mitad de corrida dejaría posiciones y celdas incoherentes. Decisión del autor (2026-12-11), tomada en la revisión de esta página (antes sección 7.5).
2. **`landing_speed_mm_s` es de solo lectura.** Es una constante de identidad: el motor la copia a la huella del modelo de rondas (`cascade_params_hash`) y ninguna dinámica la lee, porque la puerta de velocidad no está implementada (sección 4.5).
3. **`habitat_types.dynamics.wetland_pluvial` no se usa.** Ningún código la lee y es texto (sección 4.1).
4. **Los pesos de siembra con hospedadores son solo de construcción.** `host_seeking.indoor_attraction_add`, `host_seeking.indoor_fraction_rural`, `host_seeking.indoor_fraction_urban` y `host_seeking.urbanicity_add` se leen una sola vez, al construir la siembra con pesos de anfitrión (sección 4.7).
5. **`urban.rain_pools_built_damage` es de solo lectura.** Solo la lee el GIF, que guarda en caché la máscara pluvial en el primer fotograma (sección 4.4).
6. **Las charcas con artefacto se regeneran al editarlas.** Con artefacto de charcas, la API acepta las constantes `pools.*` y regenera el registro en la frontera de día (`pool_runtime.cpp:150-153`). Las ediciones del usuario sobreviven a la regeneración (`test_14_pool_user_edits.py` edita `pools.n0_per_km2` y espera efecto). Las secciones 2 y 5 describen este comportamiento; sin artefacto, las charcas se generan una a una y la API las rechaza.

## 7. Decisiones pendientes del autor

1. **`thermal.efd_max_eggs_per_day`.** Según el autor, solo tiene efecto cuando el modificador vale 0, y el validador exige que sea mayor que 0 (`config_validation.py:848-851`). La condición del modificador no se reverificó en esta pasada. Confirmar si la constante se debe marcar como condicional. Desde la pasada del 2026-12-11 se lee en vivo y se rechaza un valor negativo (`919db86`).
2. **`mobility.indoor_fraction.*`.** La máscara `indoor_mask` solo se escribe. El README dice que una fase futura la leerá. Decidir si estas constantes siguen sin efecto hasta esa fase.
3. **Dimensiones del AOI frente a las del entorno.** Según el autor, los mosquitos y las personas convierten metros con las dimensiones del AOI, mientras que las charcas usan las del entorno. No se reverificó. Decidir si esa diferencia es intencionada. Las conversiones de `aoi.hpp` entran en la misma pregunta.
4. **Posible cuelgue con dos motores CLI grandes en un proceso.** No reproducido en unos 40 motores creados en secuencia dentro de un proceso. Reproducirlo o descartarlo.
5. **`version` y `contracts.cogs_state` no se editan.** `version` no la lee nadie. `contracts.cogs_state` es la versión escrita en cada salida. Confirmar que deben seguir de solo lectura (antes sección 6, decisión 3).
6. **`pref.human` y `species.neutral.weights` tienen efecto condicional.** La API no puede crear charcas de tipo superficie, urbano, humedal o cultivo, así que solo algunos pesos y preferencias se leen con el motor en marcha (sección 5). Confirmar si se documenta así.
7. **`seeding.cpp` usa 111,32 km por grado** (`kKmPerDegLat`, línea 51), para latitud y longitud en la búsqueda del parche más cercano. Es una cifra fija, no configurable. `pool_registry.cpp:21` usa 111,32 para la longitud en el ecuador, y `pool_registry.cpp:22` usa 110,574 para la latitud, en el tamaño de bloque (`pool_registry.cpp:134`). Confirmar si se dejan así o se unifican con `kMetresPerDegLat()`. La cifra de la sensibilidad (0,11 %) no está reverificada.

## 8. Fuentes

- Listas: `mal-core/src/mal_core/abm/src/constants_unused.txt`, `constants_python_only.txt`, `constants_construction.txt`, `constants_identity.txt`, `constants_api_fixed.txt`.
- Generador de listas: `mal-core/src/mal_core/abm/tools/gen_unused_constants.py`. Uso: `python tools/gen_unused_constants.py build/src/config_dump src`.
- Motivos de la API: `mal-core/src/mal_core/abm/src/pybind_module.cpp` (`change_constant`, `read_constants`).
- Inventario por constante con el resultado de cada edición: se generó con un script de solo lectura fuera del repositorio.
