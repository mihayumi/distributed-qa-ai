use reservation::{can_reserve, reserve};

#[test]
fn reserve_within_remaining() {
    assert_eq!(reserve(3, 10), Ok(7));
}

#[test]
fn reserve_exact_remaining() {
    assert_eq!(reserve(10, 10), Ok(0));
    assert!(can_reserve(10, 10));
}

#[test]
fn reserve_too_many() {
    assert!(reserve(11, 10).is_err());
    assert!(!can_reserve(11, 10));
}
