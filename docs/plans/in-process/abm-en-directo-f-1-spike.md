# F-1: spike de infraestructura de abm-en-directo (resultado)

* **Estado:** HECHO el 2026-12-13. Rama `sim/ui-spike`. Plan padre: `abm-en-directo.md` (fase F-1).
* **Resultado:** el test pytest + Selenium de la app Tauri mínima pasa dentro del contenedor (1 passed en 1,28 s) y `mal_abm_fast_core` compila allí.
* **Arquitectura:** `linux/arm64` (aarch64) nativa en el Mac con OrbStack. No hay emulación x86.

## Reproducir (desde la raíz del worktree)

```bash
# 1. Imagen (primera vez ~3,5 min; con capas en caché, segundos)
docker build --platform linux/arm64 -t malariasentinel-ui:spike -f mal-ui/docker/Dockerfile mal-ui/docker

# 2. Motor: compila la librería estática mal_abm_fast_core (build fuera del árbol)
mal-ui/docker/run.sh /work/mal-ui/docker/build-engine.sh

# 3. Test de interfaz de la app mínima (compila la app Tauri y lanza pytest bajo Xvfb)
mal-ui/docker/run.sh /work/mal-ui/spike/minimal-app/run-test.sh
```

`mal-ui/docker/run.sh` monta el worktree en `/work` y las builds en
`~/.cache/malariasentinel-ui/<nombre-del-worktree>/{cargo-target,cmake-build}` (D1 = b);
fija `CARGO_TARGET_DIR` y `CMAKE_BUILD_DIR`. No se toca `.gitignore` ni el árbol de la rama
(salvo el `Cargo.lock` de la app mínima, que se versiona para fijar el árbol de crates).

## Medidas

| Medida | Valor |
|---|---|
| Build de la imagen en frío (apt + Arrow + Rust + `tauri-driver`) | ~3 min 30 s |
| Tamaño de la imagen | 3,88 GB (3 881 865 573 bytes) |
| `mal_abm_fast_core` en frío (42 pasos Ninja, 10 hilos del contenedor) | 10,8 s reloj (78 s CPU); 20,4 s cuando compartía CPU con la app |
| Tamaño de `libmal_abm_fast_core.a` | 4 637 708 bytes |
| App Tauri mínima, `cargo build --release` en frío (~330 crates) | 1 min 11 s (17 s si solo se recompila la app) |
| `target/` de cargo de la app mínima | 1,0 GB (fuera del árbol) |
| Test de interfaz (arranque de `tauri-driver`, app y 3 comprobaciones) | 1,28 s |

## Versiones fijadas

| Pieza | Versión | Cómo se fija |
|---|---|---|
| Base | `debian:trixie-slim` arm64 | digest `sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0` |
| WebKitGTK (`libwebkit2gtk-4.1`) | 2.54.3-1~deb13u1 | paquete de Debian trixie (resuelto en la fecha del build; ver «Riesgos») |
| `WebKitWebDriver` (`webkit2gtk-driver`) | 2.54.3-1~deb13u1 | ídem, misma versión que WebKitGTK |
| Rust | 1.92.0 | `rustup`, `ARG RUST_VERSION` |
| `tauri-driver` | 2.0.5 | `cargo install --version =2.0.5 --locked` |
| Tauri (crate) | 2.13.1 (`tauri-build` 2.8.1, `wry` 0.58.2, `tao` 0.38.0) | `mal-ui/spike/minimal-app/src-tauri/Cargo.lock` |
| Node | 20.19.2 | paquete de Debian |
| Python / pytest / selenium | 3.13.5 / 8.3.4 / 4.27.1 | venv con `pip` fijado |
| CMake / Ninja | 3.31.6 / 1.12.1 | Debian |
| GDAL / netCDF / Eigen | 3.10.3 / 4.9.3 / 3.4.0 | Debian |
| nlohmann-json / CLI11 / GoogleTest / pybind11 | 3.11.3 / 2.4.1 / 1.16.0 / 2.13.6 | Debian |
| Arrow / Parquet | 26.0.1-1 | repositorio apt oficial de Apache (Debian trixie no los trae) |

## Problemas encontrados

1. **`libarrow-dev` no está en Debian trixie.** Solución: repositorio oficial de Apache
   (`packages.apache.org/artifactory/arrow/debian/apache-arrow-apt-source-latest-trixie.deb`).
   La versión (26.0.1) no está fijada por la Dockerfile: la resuelve el repositorio en el momento del build.
   CMake emite un aviso (`Could not find a package configuration file provided by "re2"`) que no impide
   la configuración: el módulo `re2` se encuentra después por pkg-config.
2. **Tauri 2.13 exige rustc >= 1.92.** Con 1.89.0 el build falló con la salida literal
   `tauri@2.13.1 requires rustc 1.92 ... wry@0.58.2 requires rustc 1.92`. Se subió `RUST_VERSION` a 1.92.0.
   Con `tauri = "2"` sin tope, un `Cargo.lock` nuevo sube la versión mínima de rustc: por eso se versiona el `Cargo.lock`.
3. **`xvfb-run` se cuelga como proceso 1 del contenedor** (esperaba una señal USR1 que el `sh` del PID 1 no entrega;
   el contenedor quedó parado sin lanzar `pytest`). Solución: arrancar `Xvfb :99` a mano y exportar `DISPLAY`
   (`run-test.sh`). Los avisos `dbus-run-session: ignoring unknown child process` al final son inofensivos.
4. `tauri-driver --version` no existe (muestra la ayuda); la versión se lee de `cargo install`.
5. `time` no existe en `sh` de Debian (dash): los scripts usan `#!/bin/bash`.
6. Capacidades de Selenium: el test usa `ChromeOptions` solo como contenedor W3C con
   `browserName=wry` y `tauri:options.application`; `tauri-driver` lo traduce a `WebKitWebDriver`. Funciona.
   Aviso de Selenium 4.27 (`DeprecationWarning` de `remote_server_addr`), no afecta.

## Riesgos y decisiones para F1

* La imagen no es reproducible byte a byte: `apt-get` de Debian trixie y el repo de Apache se resuelven al
  construir. Para CI conviene fijar versiones de apt o reconstruir sobre un digest de imagen publicado.
* El `Cargo.lock` de la app mínima no es el de la app real; la app real debe versionar el suyo.
* La imagen incluye `libomp-dev` además de `libgomp` (OpenMP del GCC); el motor usa el de GCC (`OpenMP found`).
* Las pruebas `[UI]` corren solo en el contenedor; el `[host]` puede correr también en el Mac.
* No se compilaron los tests de GoogleTest ni el módulo `pybind11` del motor (solo el objetivo `mal_abm_fast_core`,
  como pedía el spike); sus dependencias (GTest, pybind11) están en la imagen y `find_package(GTest REQUIRED)` pasó.

## Qué contiene la app mínima

`mal-ui/spike/minimal-app/`: frontend estático (`dist/index.html`) con el día en un `<span aria-live="polite"
data-day>`, una rejilla `role="grid"` de 3x3 `role="gridcell"` con `data-row`/`data-col` y un botón
`aria-label="Avanzar un dia"`. El test (`tests/test_minimal_app.py`) arranca `tauri-driver`, abre la app,
lee `data-day`, comprueba las 9 celdas y pulsa el botón hasta ver `data-day == 1`.
