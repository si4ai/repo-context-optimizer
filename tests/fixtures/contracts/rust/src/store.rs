/// The most items.
pub const LIMIT: u32 = 3;

/// A store of items.
pub struct Store {
    pub name: String,
    pub(crate) tag: String,
}

impl Store {
    /// Get one item.
    pub fn get(&self, key: &str) -> String { key.to_string() }
}

/// Open a store.
pub fn open() -> Store { Store { name: String::new() } }

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn gets() { open(); }
}
