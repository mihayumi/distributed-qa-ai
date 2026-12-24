export type Confirmation = { seats: number; remainingSeats: number };

export class ReservationService {
  remainingSeats = 100_000;
  reservations = 0;
  private readonly seenKeys = new Map<string, Confirmation>();

  reserve(seats: number, idempotencyKey: string): Confirmation {
    const previous = this.seenKeys.get(idempotencyKey);
    if (previous) {
      if (previous.seats !== seats) {
        throw new Error("idempotency key reused with another quantity");
      }
      return previous;
    }
    if (seats <= 0) {
      throw new Error("quantity must be positive");
    }
    if (seats > this.remainingSeats) {
      throw new Error("not enough seats");
    }
    this.remainingSeats -= seats;
    this.reservations += 1;
    const confirmation = { seats, remainingSeats: this.remainingSeats };
    this.seenKeys.set(idempotencyKey, confirmation);
    return confirmation;
  }
}
