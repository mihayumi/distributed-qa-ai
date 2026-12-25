namespace Reservation;

public static class ReservationService
{
    public static bool CanReserve(int quantity, int remaining)
        => quantity > 0 && quantity <= remaining;

    public static int Reserve(int quantity, int remaining)
    {
        if (!CanReserve(quantity, remaining))
            throw new ArgumentOutOfRangeException(nameof(quantity));
        return remaining - quantity;
    }
}
