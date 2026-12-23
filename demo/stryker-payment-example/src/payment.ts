export type Receipt = { amountCents: number; balanceCents: number };

export class PaymentService {
  balanceCents = 100_000;
  charges = 0;
  private readonly seenKeys = new Map<string, Receipt>();

  charge(amountCents: number, idempotencyKey: string): Receipt {
    const previous = this.seenKeys.get(idempotencyKey);
    if (previous) {
      if (previous.amountCents !== amountCents) {
        throw new Error("idempotency key reused with another amount");
      }
      return previous;
    }
    if (amountCents <= 0) {
      throw new Error("amount must be positive");
    }
    if (amountCents > this.balanceCents) {
      throw new Error("insufficient funds");
    }
    this.balanceCents -= amountCents;
    this.charges += 1;
    const receipt = { amountCents, balanceCents: this.balanceCents };
    this.seenKeys.set(idempotencyKey, receipt);
    return receipt;
  }
}
