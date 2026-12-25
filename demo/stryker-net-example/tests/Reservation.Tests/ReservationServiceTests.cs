using Reservation;
using Xunit;

public class ReservationServiceTests
{
    [Fact] public void ReserveWithinRemaining()
        => Assert.Equal(7, ReservationService.Reserve(3, 10));

    [Fact] public void ReserveExactRemaining()
        => Assert.Equal(0, ReservationService.Reserve(10, 10));

    [Fact] public void ReserveTooManyThrows()
        => Assert.Throws<ArgumentOutOfRangeException>(
            () => ReservationService.Reserve(11, 10));

    [Fact] public void CanReserveZeroIsFalse()
        => Assert.False(ReservationService.CanReserve(0, 10));
}
