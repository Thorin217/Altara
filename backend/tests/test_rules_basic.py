from altara.decide import decide
from altara.models import ReviewReason
from altara.rules.units import liters_to_ft3
from altara.rules.voltage import is_compatible, parse_range
from altara.verify_evidence import quote_in_fragment


def test_units_510l():
    ft3, note = liters_to_ft3(510)
    assert ft3 == 18.0
    assert note == "510 L ÷ 28.3168 = 18.0 ft³"


def test_voltage():
    assert parse_range("Voltaje 220-240 V") == (220, 240)
    assert is_compatible("220-240 V") is False
    assert is_compatible("120 V") is True
    assert is_compatible("sin dato") is None


def test_evidence_quote_normalization():
    assert quote_in_fragment("capacidad 1,7 l", "Capacidad 1.7 L")
    assert quote_in_fragment("Energia", "Fuente de energía Batería")
    assert not quote_in_fragment("Capacidad 2.0 L", "Capacidad 1.7 L")


def test_decide():
    assert decide([]) == "APROBADO"
    assert decide([ReviewReason(code="VOLTAJE_INCOMPATIBLE", rule="R08", message="x")]) == "REVISION_HUMANA"
