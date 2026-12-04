"""axum and actix-web routes (rco.lang.rust.http)."""
from rco.core.model import Kind, SourceFile
from rco.lang.rust.http import RustHttpExtractor

EX = RustHttpExtractor()

SRC = """\
use axum::{Router, routing::{get, post, delete, any}};
use actix_web::{web, get};

fn app() -> Router {
    Router::new()
        .route("/users", get(list).post(create))
        .route("/users/:id", delete(destroy))
        .route("/health", any(health))
}

fn actix(cfg: &mut web::ServiceConfig) {
    cfg.route("/items", web::get().to(list))
       .service(
            web::resource("/items/{id}")
                .route(web::get().to(show))
                .route(web::delete().to(destroy))
       );
}

#[get("/ready")]
async fn ready() {}

#[actix_web::post("/items")]
async fn create() {}
"""


def test_axum_route_and_actix_resource_and_attrs():
    names = [n.name for n in EX.extract(SourceFile("web.rs", "0", SRC.encode()))]
    assert names == [
        "GET /users", "POST /users", "DELETE /users/:id", "ANY /health",
        "GET /items", "GET /items/{id}", "DELETE /items/{id}",
        "GET /ready", "POST /items",
    ]
    assert all(n.kind is Kind.ROUTE for n in EX.extract(SourceFile("web.rs", "0", SRC.encode())))


def test_a_file_without_routes_is_empty():
    assert EX.extract(SourceFile("lib.rs", "0", b"pub fn add(a: i32) -> i32 { a }\n")) == []
    assert EX.claims("lib.rs") and not EX.claims("lib.py")
