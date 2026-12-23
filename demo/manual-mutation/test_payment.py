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
