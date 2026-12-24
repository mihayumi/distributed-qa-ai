package com.example.pay;

import java.util.HashMap;
import java.util.Map;

/** Fictional reservation service for the mutation-testing demo. No real data. */
public class PaymentService {
    private long remainingSeats = 100_000;
    private final Map<String, Confirmation> seenKeys = new HashMap<>();
    private int reservations = 0;

    public record Confirmation(long seats, long remainingSeats) {}

    public Confirmation reserve(long seats, String idempotencyKey) {
        if (seats <= 0) {
            throw new IllegalArgumentException("quantity must be positive");
        }
        if (seenKeys.containsKey(idempotencyKey)) {
            Confirmation previous = seenKeys.get(idempotencyKey);
            if (previous.seats() != seats) {
                throw new IllegalStateException("idempotency key reused with another quantity");
            }
            return previous;
        }
        if (seats > remainingSeats) {
            throw new IllegalArgumentException("not enough seats");
        }
        remainingSeats -= seats;
        reservations++;
        Confirmation confirmation = new Confirmation(seats, remainingSeats);
        seenKeys.put(idempotencyKey, confirmation);
        return confirmation;
    }

    public int reservations() { return reservations; }
    public long remainingSeats() { return remainingSeats; }
}
