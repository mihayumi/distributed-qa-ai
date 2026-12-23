import { describe, expect, it } from "vitest";
import { PaymentService } from "../src/payment";

describe("PaymentService", () => {
  it("debits the balance once per idempotency key", () => {
    const service = new PaymentService();
    const first = service.charge(25_000, "k1");
    expect(service.charge(25_000, "k1")).toEqual(first);
    expect(service.balanceCents).toBe(75_000);
    expect(service.charges).toBe(1);
  });

  it("rejects the same key with another amount", () => {
    const service = new PaymentService();
    service.charge(10_000, "k1");
    expect(() => service.charge(20_000, "k1")).toThrow("another amount");
  });

  it("rejects a charge above the balance", () => {
    expect(() => new PaymentService().charge(100_001, "k1")).toThrow("insufficient funds");
  });

  it("rejects a zero amount", () => {
    expect(() => new PaymentService().charge(0, "k1")).toThrow("must be positive");
  });
});
