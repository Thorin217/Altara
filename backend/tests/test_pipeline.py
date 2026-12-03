"""El pipeline sin IA contra el resultado esperado del caso (data/expected)."""
from altara.evaluate import evaluate, load_expected
from altara.ingest import load_package
from altara.pipeline import process_package
from altara.rules.settings import RuleSet


def records():
    return {r.product_id: r for r in process_package(load_package(), use_llm=False).records}


def test_no_llm_matches_expected():
    out = process_package(load_package(), use_llm=False)
    ev = evaluate(out.records, load_expected())
    assert ev["false_approvals"] == 0
    assert ev["status_hits"] == 25, ev["failures"]
    assert all(v == 25 for v in ev["hits"].values()), ev["failures"]


def test_traceability_examples():
    r = records()
    cap = next(a for a in r["P009"].attributes if a.name == "capacidad_l")
    assert cap.value == 1.7 and cap.status == "corregido_por_aclaracion" and cap.source_value == "1.5 L"
    assert "Correo_P009.txt" in cap.correction_note and "1.5" not in r["P009"].suggested_title

    ft3 = next(a for a in r["P011"].attributes if a.name == "capacidad_ft3")
    assert ft3.value == 18.0 and ft3.source_value == "510 L" and "28.3168" in ft3.conversion

    aut = next(a for a in r["P006"].attributes if a.name == "autonomía_horas")
    assert aut.value == 7 and aut.complement == "+ 21 h estuche"

    conflict = next(c for c in r["P013"].conflicts if not c.resolved)
    assert sorted(x.value for x in conflict.candidates) == ["A+", "A++"]

    assert r["P023"].reasons[0].code == "TITULO_ENGANOSO" and "3.0" not in r["P023"].suggested_title
    assert r["P007"].category_id == "MON001" and r["P007"].category_changed


def test_rule_parameters_change_outcome():
    rs = RuleSet()
    rs.params["R08"] = {"v_min": 210, "v_max": 240}       # otro mercado
    out = {r.product_id: r for r in process_package(load_package(), use_llm=False, ruleset=rs).records}
    assert out["P020"].status == "APROBADO"
    assert any(x.code == "VOLTAJE_INCOMPATIBLE" for x in out["P021"].reasons)


def test_invalid_citation_is_discarded():
    from altara.templates import Candidate
    from altara.verify_evidence import verify

    p = load_package().get("P009")
    good = Candidate(value="1.7", unit="L", fragment_id="F06", quote="Capacidad 1.7 L")
    invented = Candidate(value="1.8", unit="L", fragment_id="F06", quote="Capacidad 1.8 L")
    wrong_number = Candidate(value="2.0", unit="L", fragment_id="F06", quote="Capacidad 1.7 L")
    valid, rejected = verify({"capacidad_l": [good, invented, wrong_number]}, p.fragments)
    assert valid["capacidad_l"] == [good] and len(rejected) == 2
