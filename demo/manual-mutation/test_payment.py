from payment import PaymentService
def test_charge_debits_balance():
    s = PaymentService(); r = s.charge(250_00, "k1"); assert r["balance"] == 750_00
def test_same_key_charges_once():
    s = PaymentService(); s.charge(100_00, "k1"); s.charge(100_00, "k1"); assert s.charges == 1
def test_rejects_non_positive():
    s = PaymentService()
    try:
        s.charge(0, "k1"); assert False
    except ValueError: pass
def test_rejects_above_balance():
    s = PaymentService()
    try:
        s.charge(1000_01, "k1"); assert False
    except ValueError: pass
    assert s.balance == 1000_00
def test_accepts_exact_balance():
    assert PaymentService().charge(1000_00, "k1")["balance"] == 0
def test_same_key_other_amount_conflicts():
    s = PaymentService(); s.charge(100_00, "k1")
    try:
        s.charge(200_00, "k1"); assert False
    except ValueError: pass
    assert s.charges == 1
