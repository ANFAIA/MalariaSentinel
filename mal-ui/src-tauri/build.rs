// SPDX-License-Identifier: MIT
fn main() {
    // `generate_context!` requires the `frontendDist` directory to exist when the crate is compiled. The frontend
    // (mal-ui/frontend, built with `npm run build`) fills it; until then an empty one keeps `cargo build/test` working.
    let dist = std::path::Path::new("../frontend/dist");
    if !dist.exists() {
        let _ = std::fs::create_dir_all(dist);
    }
    // The files of the frontend are embedded in the binary: a rebuilt frontend must rebuild the app. A directory is not
    // enough (npm overwrites files without changing the directory), so every file is a dependency.
    fn watch(dir: &std::path::Path) {
        println!("cargo:rerun-if-changed={}", dir.display());
        if let Ok(entries) = std::fs::read_dir(dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path.is_dir() {
                    watch(&path);
                } else {
                    println!("cargo:rerun-if-changed={}", path.display());
                }
            }
        }
    }
    watch(dist);
    tauri_build::build()
}
