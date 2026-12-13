fn main() {
    // `generate_context!` requires the `frontendDist` directory to exist when the crate is compiled. The frontend
    // (mal-ui/frontend, built with `npm run build`) fills it; until then an empty one keeps `cargo build/test` working.
    let dist = std::path::Path::new("../frontend/dist");
    if !dist.exists() {
        let _ = std::fs::create_dir_all(dist);
    }
    tauri_build::build()
}
