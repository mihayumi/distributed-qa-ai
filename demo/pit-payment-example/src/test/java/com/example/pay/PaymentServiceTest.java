package com.example.pay;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PaymentServiceTest {
    @Test void chargeDebitsBalance() {
        var service = new PaymentService();
        var receipt = service.charge(25_000, "k1");
        assertEquals(75_000, receipt.balanceCents());
        // Deliberately missing: assertEquals(25_000, receipt.amountCents());
        // That gap is the surviving mutant this demo is meant to surface.
    }

    @Test void sameKeyChargesOnce() {
        var service = new PaymentService();
        service.charge(10_000, "k1");
        service.charge(10_000, "k1");
        assertEquals(1, service.charges());
    }

    @Test void acceptsExactBalance() {
        var service = new PaymentService();
        assertEquals(0, service.charge(100_000, "k1").balanceCents());
    }

    @Test void sameKeyOtherAmountConflicts() {
        var service = new PaymentService();
        service.charge(10_000, "k1");
        assertThrows(IllegalStateException.class, () -> service.charge(20_000, "k1"));
        assertEquals(1, service.charges());
    }

    @Test void rejectsNonPositive() {
        var service = new PaymentService();
        assertThrows(IllegalArgumentException.class, () -> service.charge(0, "k1"));
    }

    @Test void rejectsAboveBalance() {
        var service = new PaymentService();
        assertThrows(IllegalArgumentException.class, () -> service.charge(100_001, "k1"));
    }
}
