pub fn can_reserve(quantity: u32, remaining: u32) -> bool {
    quantity > 0 && quantity <= remaining
}

pub fn reserve(quantity: u32, remaining: u32) -> Result<u32, String> {
    if !can_reserve(quantity, remaining) {
        return Err("not enough remaining".to_string());
    }
    Ok(remaining - quantity)
}
