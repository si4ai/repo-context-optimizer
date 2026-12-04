pub mod add;
pub(crate) mod mul_impl;

pub mod mul {
    pub use super::mul_impl::mul;
}
