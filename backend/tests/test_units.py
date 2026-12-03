"""Unidades: una unidad que no se reconoce no se toma por la del atributo; las conversiones
las calcula el código con factores aprobados; la IA solo reconoce la unidad y propone factores."""
import pytest

from altara import config
from altara.models import Fragment
from altara.normalize import parse_value
from altara.rules.conflicts import UnitGap, resolve
from altara.rules.units import reference_check
from altara.templates import AttributeSpec, Candidate

KG = AttributeSpec(name="peso_max_kg", key="peso_max_kg", label="Peso máximo", type="número", unit="kg", required=True)


@pytest.fixture(autouse=True)
def units_overlay():
    config.set_overlay({"extraction": {"unit_synonyms": {"lb": ["lb", "libras"], "g": ["gramos"]}},
                        "rules": {"unit_conversions": [{"from": "g", "to": "kg", "factor": 0.001}]}})
    yield
    config.set_overlay(None)


def frag(text: str, label: str = "Peso máximo") -> Fragment:
    return Fragment(fragment_id="f1", product_id="P1", source_type="ficha_pdf", doc_id="ficha.pdf", location="p.1",
                    label=label, text=f"{label} {text}")


def run(text: str, resolver=None):
    f = frag(text)
    return resolve(KG, [Candidate(value=text, unit=None, fragment_id="f1", quote=f.text)], {"f1": f}, 28.3168,
                   unit_resolver=resolver)


def test_unknown_unit_is_not_taken_as_the_attribute_unit():
    p = parse_value(KG, "220 lbs")
    assert p.unknown_unit and p.unit == "lbs"
    assert parse_value(KG, "12 aprox.").unit == "kg"            # palabra que no es unidad
    assert parse_value(KG, "120").unit == "kg"


def test_known_unit_without_factor_is_a_gap_not_a_missing_value():
    rz = run("220 lb")
    assert rz.value is None and rz.gaps == [UnitGap("peso_max_kg", "220 lb", "lb", "kg", True, "ficha.pdf", "Peso máximo 220 lb")]


def test_active_conversion_is_applied_by_code_with_formula():
    rz = run("350 g")
    assert rz.value.value == 0.35 and rz.value.source_value == "350 g"
    assert rz.value.conversion == "350 g × 0.001 = 0.35 kg"


def test_ai_recognized_unit_then_code_converts():
    config.set_overlay({"extraction": {"unit_synonyms": {"lb": ["lb"]}},
                        "rules": {"unit_conversions": [{"from": "lb", "to": "kg", "factor": 0.45359237}]}})
    asked = []
    rz = run("220 lbs.", resolver=lambda token, target, q: asked.append(token) or "lb")
    assert asked == ["lbs"] and rz.value.value == 99.8
    assert "«lbs» se interpretó como lb (IA)" in rz.value.conversion
    rz = run("220 lbs.", resolver=lambda *a: None)                # la IA no está segura → no se publica
    assert rz.value is None and not rz.gaps[0].known


def test_reference_check_verifies_ai_factor():
    assert reference_check("lb", "kg", 0.4536)[0] == "coincide"
    assert reference_check("lb", "kg", 0.5)[0] == "difiere"
    assert reference_check("qt", "L", 0.946)[0] == "sin_referencia"
