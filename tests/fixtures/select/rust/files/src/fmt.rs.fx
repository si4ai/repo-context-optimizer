#[path = "fmt_impl.rs"]
mod imp;

pub fn show(x: i64) -> String {
    imp::render(x)
}
