def can_reserve(quantity, remaining):
    return 0 < quantity <= remaining


def reserve(quantity, remaining):
    if not can_reserve(quantity, remaining):
        raise ValueError("not enough remaining")
    return remaining - quantity
