package com.example.pay;

import java.util.HashMap;
import java.util.Map;

/** Fictional payment service for the mutation-testing demo. No real money. */
public class PaymentService {
    private long balanceCents = 100_000;
    private final Map<String, Receipt> seenKeys = new HashMap<>();
    private int charges = 0;

    public record Receipt(long amountCents, long balanceCents) {}

    public Receipt charge(long amountCents, String idempotencyKey) {
        if (amountCents <= 0) {
            throw new IllegalArgumentException("amount must be positive");
        }
        if (seenKeys.containsKey(idempotencyKey)) {
            Receipt previous = seenKeys.get(idempotencyKey);
            if (previous.amountCents() != amountCents) {
                throw new IllegalStateException("idempotency key reused with another amount");
            }
            return previous;
        }
        if (amountCents > balanceCents) {
            throw new IllegalArgumentException("insufficient funds");
        }
        balanceCents -= amountCents;
        charges++;
        Receipt receipt = new Receipt(amountCents, balanceCents);
        seenKeys.put(idempotencyKey, receipt);
        return receipt;
    }

    public int charges() { return charges; }
    public long balanceCents() { return balanceCents; }
}
