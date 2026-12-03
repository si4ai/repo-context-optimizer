use crate::util::twice;
use calc::add;

#[test]
fn sums() {
    assert_eq!(add(2, 3), 5);
    assert_eq!(twice(add(1, 1)), 4);
}
