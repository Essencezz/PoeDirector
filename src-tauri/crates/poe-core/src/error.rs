use thiserror::Error;

#[derive(Debug, Error)]
pub enum CoreError {
    #[error("Ошибка SQLite: {0}")]
    Db(#[from] rusqlite::Error),

    #[error("Ошибка ввода-вывода: {0}")]
    Io(#[from] std::io::Error),

    #[error("Ошибка JSON: {0}")]
    Json(#[from] serde_json::Error),

    #[error("Ошибка HTTP-запроса: {0}")]
    Http(#[from] reqwest::Error),

    #[error("Следующий запрос к {host} после {until_label}.")]
    FetchCooldown {
        host: String,
        until: i64,
        until_label: String,
    },

    #[error("{0}")]
    Message(String),
}
