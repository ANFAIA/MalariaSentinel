# Análisis de los escenarios del ABM (registro)

Fecha: 2026-12-09 · Base analizada: rama `sim/integracion-individualizacion` (HEAD 247e090, con cambios sin commit en `model_constants.yaml`, `config.hpp`, `test_scenarios.py`).

## Alcance y método

- 32 escenarios: E00–E22, E24–E28, E-DF, E40–E42 (E23 no existe).
- Para cada uno: qué debería medir según `catalog.yaml`, qué mide en la práctica (spec JSON, harness, tests) y qué se ve en el GIF.
- Un subagente Haiku por escenario con el mismo prompt, en dos rondas. La primera ronda miró sobre todo el primer fotograma; la segunda pidió primer, medio y último fotograma y lectura de código.
- Los informes completos por escenario (uno por escenario, salida de agentes) se retiraron de la carpeta al cerrar el plan; quedan en el historial de git de la rama, en `docs/plans/completed/abm-state-api/informes-escenarios/` (último commit con ellos: `fe0e8ea`).
- **Fiabilidad:** el contenido de los informes es salida de agentes y no está verificado, salvo lo que aquí se cita con fichero y línea (comprobado en el código).
- GIF solo existe para E00–E19 (más variantes de E10 y E27). El resto se revisó por informes JSON y tests.

## Veredictos de la segunda ronda (según los agentes)

| Veredicto | Escenarios |
|---|---|
| No coincide | E02, E03, E04, E05, E06, E07, E08, E10, E11, E12, E14, E15, E16, E17, E18, E24 |
| Parcial | E00, E01, E09, E13, E19, E20, E21, E27, E28, E40, E41, E42, E-DF |
| No verificable | E22, E25, E26 |

Cambios respecto a la primera ronda: E02, E06, E07 y E24 pasan de parcial a no coincide; E09 (su test pasa con cero infecciones) y E40 (el empate con w=1 no discrimina la fórmula) se matizan. Hallazgo nuevo: en E01 la hembra pone 108 huevos en un pool del AOI aunque el escenario declara `aquatic: []`.

## Defectos transversales

1. **Gates vacíos.** `expectations: []` con `passed: true` en E00, E01, E03, E04, E05, E06, E08, E09, E11, E12, E14, E15, E17, E18, E19 (15 gates). Pasan sin medir nada.
2. **`pending` cuenta como pasado.** `harness.py` (≈ líneas 479-505, 525-534, 803): `exit_code` ignora `pending`. Afecta a todos los gates de charcas (E20, E21, E22, E26, E-DF, E40). Verificado: `test_pool_scenarios.py:275-276` exige `passed` con estado `pending`.
3. **Tests que pasan sin evidencia.** E18 (`test_scenarios.py:238-240`) pasa con cero picaduras; E09 (`:398-402`) usa `set() <= X`, que pasa con cero infecciones. El test de fotogramas del GIF (`:253-261`) solo cubre E00/E01.
4. **Catálogo desactualizado.** `today` y `executable_today` no reflejan el código: p. ej. E26 figura como no ejecutable pero `POOLS_ENGINE_READY = True` (`harness.py:544`).
5. **Datos que el escenario necesita y no puede leer:** `age_days = 0` en E42; sin volumen de sangre en E04/E06; sin `ovarian_stage` en E12; sin IDs de humano ni picaduras por persona en E08; sin sitios de swarm ni ITN en E15/E16; `first_cycle_target_ul` y `blood_meal_refractory_days` se leen pero no se usan.

Los defectos 1 y 2 son del harness; el 5 es el que motiva la API (ver `abm-state-api.md`).

## Qué se hace con esto

- Se pausa el pulido de cada escenario hasta que exista la API de estado: con ella los escenarios podrán medir lo que hoy no ven.
- Los informes por escenario se retoman entonces, uno a uno.
- Los defectos 1 y 2 son independientes de la API y pueden corregirse antes.
