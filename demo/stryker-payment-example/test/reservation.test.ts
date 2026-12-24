import { describe, expect, it } from "vitest";
import { ReservationService } from "../src/reservation";

describe("ReservationService", () => {
  it("deducts the remaining seats once per idempotency key", () => {
    const service = new ReservationService();
    const first = service.reserve(25_000, "k1");
    expect(service.reserve(25_000, "k1")).toEqual(first);
    expect(service.remainingSeats).toBe(75_000);
    expect(service.reservations).toBe(1);
  });

  it("rejects the same key with another quantity", () => {
    const service = new ReservationService();
    service.reserve(10_000, "k1");
    expect(() => service.reserve(20_000, "k1")).toThrow("another quantity");
  });

  it("rejects a reservation above the remaining seats", () => {
    expect(() => new ReservationService().reserve(100_001, "k1")).toThrow("not enough seats");
  });

  it("rejects a zero quantity", () => {
    expect(() => new ReservationService().reserve(0, "k1")).toThrow("must be positive");
  });
});
