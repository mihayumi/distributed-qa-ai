class PaymentService:
    def __init__(self):
        self.balance = 1000_00
        self.seen_keys = {}
        self.charges = 0
    def charge(self, amount_cents, idempotency_key):
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        if idempotency_key in self.seen_keys:
            receipt = self.seen_keys[idempotency_key]
            if receipt["amount"] != amount_cents:
                raise ValueError("idempotency key reused with another amount")
            return receipt
        if amount_cents > self.balance:
            raise ValueError("insufficient funds")
        self.balance -= amount_cents
        self.charges += 1
        receipt = {"amount": amount_cents, "balance": self.balance}
        self.seen_keys[idempotency_key] = receipt
        return receipt
