use axum::{Router, routing::{get, post, delete, any}};

fn app() -> Router {
    Router::new()
        .route("/users", get(list).post(create))
        .route("/users/:id", delete(destroy))
        .route("/health", any(health))
}
