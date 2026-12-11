pub mod craft;
pub mod currency;
pub mod error;
pub mod flips;
pub mod market;
pub mod recipes;
pub mod sources;
pub mod storage;

pub use reqwest::Client as HttpClient;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AppInfo {
    pub name: String,
    pub version: String,
    pub backend: String,
}

pub fn get_app_info() -> AppInfo {
    AppInfo {
        name: "PoeDirector".to_string(),
        version: env!("CARGO_PKG_VERSION").to_string(),
        backend: "tauri-rust".to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn returns_expected_app_info() {
        let info = get_app_info();
        assert_eq!(info.name, "PoeDirector");
        assert_eq!(info.backend, "tauri-rust");
        assert!(!info.version.is_empty());
    }
}
