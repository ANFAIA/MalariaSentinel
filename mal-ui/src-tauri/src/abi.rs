// SPDX-License-Identifier: MIT
//! Safe wrapper over the plain C ABI of the ABM state API (`mal_abm_state.h`), loaded at run time with `libloading`.
//!
//! Every string the library returns is copied and released with `mal_abm_state_free_string`, whatever the outcome;
//! the JSON envelope `{ok,result}` / `{ok:false,error:{code,token,message}}` becomes a `Result`.

use libloading::Library;
use serde_json::Value;
use std::ffi::{c_char, c_int, c_void, CStr, CString};
use std::fmt;
use std::path::{Path, PathBuf};
use std::sync::Arc;

pub const EXPECTED_ABI_VERSION: c_int = 1;

/// A refusal of the engine (or of the layer) with its stable code and token.
#[derive(Debug, Clone, PartialEq)]
pub struct AbiError {
    pub code: i64,
    pub token: String,
    pub message: String,
}

impl AbiError {
    fn local(token: &str, message: impl Into<String>) -> Self {
        AbiError {
            code: 1000,
            token: token.to_string(),
            message: message.into(),
        }
    }
}

impl fmt::Display for AbiError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{} ({}): {}", self.token, self.code, self.message)
    }
}

impl std::error::Error for AbiError {}

/// File name of the engine's C ABI library on this platform (CMake builds `mal_abm_state_capi` as a SHARED target).
pub fn library_file_name() -> &'static str {
    if cfg!(target_os = "macos") {
        "libmal_abm_state_capi.dylib"
    } else if cfg!(windows) {
        "mal_abm_state_capi.dll"
    } else {
        "libmal_abm_state_capi.so"
    }
}

/// Default location of the library in a checkout: `<repo>/mal-core/src/mal_core/abm/build/src/`.
pub fn default_library_path() -> PathBuf {
    library_path(None)
}

/// The engine library. `MAL_ABM_CAPI_LIB` wins; then the copy packaged with the app (`packaged_dir`, the `engine`
/// folder of the app's resources, when it holds the library); then the build of the checkout.
pub fn library_path(packaged_dir: Option<&Path>) -> PathBuf {
    if let Some(p) = std::env::var_os("MAL_ABM_CAPI_LIB") {
        return PathBuf::from(p);
    }
    if let Some(dir) = packaged_dir {
        let p = dir.join(library_file_name());
        if p.exists() {
            return p;
        }
    }
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("..");
    let dir = repo.join("mal-core/src/mal_core/abm/build/src");
    for ext in ["dylib", "so"] {
        let p = dir.join(format!("libmal_abm_state_capi.{ext}"));
        if p.exists() {
            return p;
        }
    }
    dir.join(if cfg!(target_os = "macos") {
        "libmal_abm_state_capi.dylib"
    } else {
        "libmal_abm_state_capi.so"
    })
}

/// The constants file the engine reads: the copy in the bundle (`engine/`), else the one of the workspace
/// (`mal-core/config/`), else None (the engine then reports its own missing-file error).
pub fn model_constants_path(packaged_dir: Option<&Path>, workspace: Option<&Path>) -> Option<PathBuf> {
    let packaged = packaged_dir.map(|d| d.join("model_constants.yaml"));
    let in_workspace = workspace.map(|w| w.join("mal-core/config/model_constants.yaml"));
    packaged
        .into_iter()
        .chain(in_workspace)
        .find(|p| p.is_file())
        .map(|p| p.canonicalize().unwrap_or(p))
}

/// The engine reads `model_constants.yaml` from `MAL_MODEL_CONSTANTS`; when unset, the one of the repository.
pub fn ensure_model_constants() {
    if std::env::var_os("MAL_MODEL_CONSTANTS").is_none() {
        let p = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../mal-core/config/model_constants.yaml");
        if p.exists() {
            std::env::set_var("MAL_MODEL_CONSTANTS", p.canonicalize().unwrap_or(p));
        }
    }
}

type CreateFn = unsafe extern "C" fn(*const c_char, *mut *mut c_void, *mut *mut c_char) -> c_int;
type CallFn = unsafe extern "C" fn(*mut c_void, *const c_char, *const c_char) -> *mut c_char;
type StopFn = unsafe extern "C" fn(*mut c_void) -> c_int;
type IsRunningFn = unsafe extern "C" fn(*const c_void) -> c_int;
type DestroyFn = unsafe extern "C" fn(*mut c_void);
type FreeFn = unsafe extern "C" fn(*mut c_char);

/// The loaded library with its entry points. Shared by the engines created from it.
pub struct Api {
    create: CreateFn,
    call: CallFn,
    stop_now: StopFn,
    is_running: IsRunningFn,
    completed_days: IsRunningFn,
    destroy: DestroyFn,
    free_string: FreeFn,
    _lib: Library, // keeps the code mapped for as long as the pointers above are used
}

impl Api {
    pub fn load(path: &Path) -> Result<Arc<Api>, AbiError> {
        unsafe {
            let lib = Library::new(path).map_err(|e| {
                AbiError::local(
                    "LIBRARY_NOT_FOUND",
                    format!("cannot load {}: {e}", path.display()),
                )
            })?;
            macro_rules! sym {
                ($name:literal, $t:ty) => {
                    *lib.get::<$t>($name).map_err(|e| {
                        AbiError::local("LIBRARY_NOT_FOUND", format!("missing symbol: {e}"))
                    })?
                };
            }
            let version: unsafe extern "C" fn() -> c_int = sym!(
                b"mal_abm_state_abi_version",
                unsafe extern "C" fn() -> c_int
            );
            if version() != EXPECTED_ABI_VERSION {
                return Err(AbiError::local(
                    "ABI_VERSION",
                    format!("ABI version {} is not {}", version(), EXPECTED_ABI_VERSION),
                ));
            }
            Ok(Arc::new(Api {
                create: sym!(b"mal_abm_state_create", CreateFn),
                call: sym!(b"mal_abm_state_call", CallFn),
                stop_now: sym!(b"mal_abm_state_stop_now", StopFn),
                is_running: sym!(b"mal_abm_state_is_running", IsRunningFn),
                completed_days: sym!(b"mal_abm_state_completed_days", IsRunningFn),
                destroy: sym!(b"mal_abm_state_destroy", DestroyFn),
                free_string: sym!(b"mal_abm_state_free_string", FreeFn),
                _lib: lib,
            }))
        }
    }

    /// Copies a library string and gives it back to the library, always.
    fn take(&self, ptr: *mut c_char) -> Result<String, AbiError> {
        if ptr.is_null() {
            return Err(AbiError::local(
                "ENGINE_FAILED",
                "the library returned no string (out of memory)",
            ));
        }
        let text = unsafe { CStr::from_ptr(ptr) }
            .to_string_lossy()
            .into_owned();
        unsafe { (self.free_string)(ptr) };
        Ok(text)
    }

    /// Opens an envelope: `Ok(result)` or the error it carries.
    fn open_envelope(&self, ptr: *mut c_char) -> Result<Value, AbiError> {
        let text = self.take(ptr)?;
        let env: Value = serde_json::from_str(&text).map_err(|e| {
            AbiError::local("ENGINE_FAILED", format!("the envelope is not JSON: {e}"))
        })?;
        if env.get("ok").and_then(Value::as_bool) == Some(true) {
            return Ok(env.get("result").cloned().unwrap_or(Value::Null));
        }
        let err = env.get("error").cloned().unwrap_or(Value::Null);
        Err(AbiError {
            code: err.get("code").and_then(Value::as_i64).unwrap_or(1000),
            token: err
                .get("token")
                .and_then(Value::as_str)
                .unwrap_or("ENGINE_FAILED")
                .to_string(),
            message: err
                .get("message")
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string(),
        })
    }
}

/// One engine. Calls on it are serialized by the library; `stop_now`, `is_running` and `completed_days` are
/// lock-free and may come from any thread. Destroyed on `Drop` (the caller joins the threads that use it first).
pub struct Engine {
    api: Arc<Api>,
    ptr: *mut c_void,
}

// SAFETY: the header guarantees thread safety per engine (a mutex inside `call`; atomics for the three others);
// only `destroy` needs exclusion, and `Drop` runs when the last `Arc<Engine>` goes.
unsafe impl Send for Engine {}
unsafe impl Sync for Engine {}

impl Engine {
    /// Builds an engine from its configuration (slow: it reads the data). Returns it with the creation result
    /// `{max_days, completed_days}`.
    pub fn create(api: &Arc<Api>, config: &Value) -> Result<(Engine, Value), AbiError> {
        let text = CString::new(config.to_string())
            .map_err(|_| AbiError::local("WRONG_VALUE", "NUL in the configuration"))?;
        let mut engine: *mut c_void = std::ptr::null_mut();
        let mut out: *mut c_char = std::ptr::null_mut();
        let code = unsafe { (api.create)(text.as_ptr(), &mut engine, &mut out) };
        let envelope = api.open_envelope(out);
        if code != 0 || engine.is_null() {
            if !engine.is_null() {
                unsafe { (api.destroy)(engine) };
            }
            return Err(envelope.err().unwrap_or_else(|| {
                AbiError::local("ENGINE_FAILED", format!("create returned {code}"))
            }));
        }
        let engine = Engine {
            api: Arc::clone(api),
            ptr: engine,
        };
        Ok((engine, envelope.unwrap_or(Value::Null)))
    }

    /// One operation by name with JSON arguments (`{}` when none).
    pub fn call(&self, op: &str, args: &Value) -> Result<Value, AbiError> {
        let op =
            CString::new(op).map_err(|_| AbiError::local("WRONG_VALUE", "NUL in the operation"))?;
        let args = CString::new(args.to_string())
            .map_err(|_| AbiError::local("WRONG_VALUE", "NUL in the arguments"))?;
        let ptr = unsafe { (self.api.call)(self.ptr, op.as_ptr(), args.as_ptr()) };
        self.api.open_envelope(ptr)
    }

    pub fn stop_now(&self) {
        unsafe { (self.api.stop_now)(self.ptr) };
    }

    pub fn is_running(&self) -> bool {
        unsafe { (self.api.is_running)(self.ptr) == 1 }
    }

    pub fn completed_days(&self) -> i64 {
        unsafe { (self.api.completed_days)(self.ptr) as i64 }
    }
}

impl Drop for Engine {
    fn drop(&mut self) {
        unsafe { (self.api.destroy)(self.ptr) };
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn packaged_library_is_preferred_to_the_checkout() {
        if std::env::var_os("MAL_ABM_CAPI_LIB").is_some() {
            return; // the override wins by design; nothing to check
        }
        let dir = std::env::temp_dir().join(format!("mal-ui-abi-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let lib = dir.join(library_file_name());
        std::fs::write(&lib, b"").unwrap();
        assert_eq!(library_path(Some(&dir)), lib);
        assert_eq!(
            library_path(Some(&dir.join("absent"))),
            default_library_path()
        );
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
