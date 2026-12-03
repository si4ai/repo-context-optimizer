[package]
name = "calc"
version = "0.1.0"
edition = "2021"
autotests = false

[[test]]
name = "integration"
path = "tests/all.rs"

[[test]]
name = "products"
path = "tests/products.rs"

[[test]]
name = "render"
path = "tests/render.rs"
