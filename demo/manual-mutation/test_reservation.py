from reservation import ReservationService
def test_reserve_deducts_remaining():
    s = ReservationService(); r = s.reserve(250_00, "k1"); assert r["remaining"] == 750_00
def test_same_key_reservations_once():
    s = ReservationService(); s.reserve(100_00, "k1"); s.reserve(100_00, "k1"); assert s.reservations == 1
def test_rejects_non_positive():
    s = ReservationService()
    try:
        s.reserve(0, "k1"); assert False
    except ValueError: pass
def test_rejects_above_remaining():
    s = ReservationService()
    try:
        s.reserve(1000_01, "k1"); assert False
    except ValueError: pass
    assert s.remaining == 1000_00
def test_accepts_exact_remaining():
    assert ReservationService().reserve(1000_00, "k1")["remaining"] == 0
def test_same_key_other_quantity_conflicts():
    s = ReservationService(); s.reserve(100_00, "k1")
    try:
        s.reserve(200_00, "k1"); assert False
    except ValueError: pass
    assert s.reservations == 1
