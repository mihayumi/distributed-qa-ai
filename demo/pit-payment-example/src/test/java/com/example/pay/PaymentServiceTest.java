package com.example.pay;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PaymentServiceTest {
    @Test void reserveDeductsRemaining() {
        var service = new PaymentService();
        var confirmation = service.reserve(25_000, "k1");
        assertEquals(75_000, confirmation.remainingSeats());
        // Deliberately missing: assertEquals(25_000, confirmation.seats());
        // That gap is the surviving mutant this demo is meant to surface.
    }

    @Test void sameKeyReservesOnce() {
        var service = new PaymentService();
        service.reserve(10_000, "k1");
        service.reserve(10_000, "k1");
        assertEquals(1, service.reservations());
    }

    @Test void acceptsExactRemaining() {
        var service = new PaymentService();
        assertEquals(0, service.reserve(100_000, "k1").remainingSeats());
    }

    @Test void sameKeyOtherQuantityConflicts() {
        var service = new PaymentService();
        service.reserve(10_000, "k1");
        assertThrows(IllegalStateException.class, () -> service.reserve(20_000, "k1"));
        assertEquals(1, service.reservations());
    }

    @Test void rejectsNonPositive() {
        var service = new PaymentService();
        assertThrows(IllegalArgumentException.class, () -> service.reserve(0, "k1"));
    }

    @Test void rejectsAboveRemaining() {
        var service = new PaymentService();
        assertThrows(IllegalArgumentException.class, () -> service.reserve(100_001, "k1"));
    }
}
