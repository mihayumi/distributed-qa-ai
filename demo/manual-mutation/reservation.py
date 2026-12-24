class ReservationService:
    def __init__(self):
        self.remaining = 1000_00
        self.seen_keys = {}
        self.reservations = 0
    def reserve(self, seats, idempotency_key):
        if seats <= 0:
            raise ValueError("quantity must be positive")
        if idempotency_key in self.seen_keys:
            confirmation = self.seen_keys[idempotency_key]
            if confirmation["quantity"] != seats:
                raise ValueError("idempotency key reused with another quantity")
            return confirmation
        if seats > self.remaining:
            raise ValueError("not enough seats")
        self.remaining -= seats
        self.reservations += 1
        confirmation = {"quantity": seats, "remaining": self.remaining}
        self.seen_keys[idempotency_key] = confirmation
        return confirmation
