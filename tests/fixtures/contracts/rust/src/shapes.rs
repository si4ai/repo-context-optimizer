/// A shape.
pub trait Shape {
    fn area(&self) -> u32;
}

/// A point.
pub struct Point {
    pub x: i32,
    pub y: i32,
}

/// A pair.
pub struct Pair(pub i32, pub i32);

/// A color.
pub enum Color {
    Red,
    Rgb(u8, u8, u8),
    Named { name: String },
}

pub type Id = u64;
