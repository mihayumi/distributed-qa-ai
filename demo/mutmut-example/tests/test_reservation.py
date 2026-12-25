import pytest

from reservation.core import can_reserve, reserve


def test_reserve_within_remaining():
    assert reserve(3, 10) == 7


def test_reserve_exact_remaining():
    assert reserve(10, 10) == 0


def test_reserve_too_many():
    with pytest.raises(ValueError):
        reserve(11, 10)


def test_can_reserve_zero_is_false():
    assert not can_reserve(0, 10)
