use super::add::add;

pub fn mul(a: i64, b: i64) -> i64 {
    (0..b).fold(0, |acc, _| add(acc, a))
}
