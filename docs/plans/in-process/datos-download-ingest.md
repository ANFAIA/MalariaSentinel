# download + ingest para el ABM actual (accra-coastal-test)

Objetivo: desde `data/accra-coastal-test` vacío, `malariasim download --aoi accra-coastal-test --years 2024 --months 1,2,3`
y `malariasim ingest --aoi accra-coastal-test` dejan todo lo que el ABM lee, y `malariasim abm --aoi accra-coastal-test --days 30` corre.

## Qué lee el ABM (`run_abm_from_manifest`)

| Entrada | Clave de manifiesto | Quién la produce |
|---|---|---|
| env diario (NetCDF) | `env` (por año) | ingest (`build_env_tensor`) a partir de `chirps_rainfall_daily`, `era5_air_temp_daily`, `jrc_habitat_features`, `dw_class_fractions`, `coastline_land_mask` |
| capa de suelo 100 m | `lc_class_fractions_100m` | download (Earth Engine; máscara costera `coastline_mask` antes). Movido en `docs/plans/completed/lc_class_fractions_100m.md` |
| anfitriones | `host_static` | ingest (`build_host_dataset`) a partir de worldpop, glw_*, ghsl_urban, buildings, wildlife_proxy, worldpop_male_fraction |
| viento | `wind` | download (era5 `wind_6hourly`) |
| enjambres, escenario | `swarm_sites`, `scenario:<id>` | opcionales; el motor genera el campo de enjambres |

## Estado inicial (diagnóstico)

- `download` ya aceptaba `--months`, y chirps/era5 los respetan. Descargaba todo lo necesario, pero:
  - el perfil por defecto también lanzaba `modis` (retirado) y fallaba por un token caducado;
  - `wind_6hourly` devolvía el fichero fusionado en caché con el año entero aunque se pidieran 3 meses (el periodo del manifiesto decía 12 meses).
- `ingest` funcionaba solo con `--data-dir data/<aoi>` explícito; con `--aoi X` solo, `--output-dir runs/ingest` hacía de entrada y de salida y fallaba. Además:
  - `--year/--month` eran obligatorios en la práctica y solo servían de metadato;
  - el builder de anfitriones ignoraba los tif descargados y volvía a llamar a los loaders de los proveedores (con caída silenciosa a heurísticas);
  - la entrada `env` se registraba sin `required_for_abm` y solo para un año.
- Motor: `malariasim abm --compile` no pasaba `pybind11_DIR`/`Python_EXECUTABLE` a CMake y no encontraba arrow/netcdf: no construía el módulo en un worktree nuevo.

## Cambios

1. download: `modis` fuera del perfil por defecto; el loader de viento devuelve exactamente los meses pedidos.
2. ingest: `--data-root` (por defecto `data`, igual que `download --output-dir`), `--year/--month` opcionales (la ventana es el periodo descargado, `era5_air_temp_daily`); anfitriones leen los tif descargados vía manifiesto (sin proveedor); `env` registrado por cada año descargado y `required_for_abm`.
3. compile: pasa pybind11 y el intérprete a CMake y añade los prefijos de arrow y netcdf.
4. docs/concepts/{download,ingest} actualizados y regeneradas.

## Pendiente / opciones

- `lc_class_fractions_100m` ya no lo construye ingest: lo produce la etapa download (plan `docs/plans/completed/lc_class_fractions_100m.md`). Queda como referencia histórica de esta opción.
- `--aoi ghana`: tres meses de datos de un AOI costero de 55 x 55 km no cubren Ghana; el objetivo real es accra-coastal-test.
