from altara.rules import custom as cr


def ctx(**kw):
    base = dict(product_id="P1", category_id="BLD001", supplier="Orbit Tech", title="Licuadora Orbit X 700 W",
                description="La mejor licuadora del mercado.", supplier_text="Garantía de por vida",
                attrs={"potencia_w": cr.Attr(700.0, "W", "700 W"), "material_vaso": cr.Attr("Vidrio", None, "Vidrio")},
                labels={"potencia_w": "Potencia", "material_vaso": "Material del vaso", "garantia": "Garantía"})
    base.update(kw)
    return cr.Context(**base)


def rule(kind, config, effect="bloquea"):
    return cr.CustomRule("R11", "Prueba", kind, config, effect)


def test_kinds():
    assert cr.evaluate(rule("rango", {"attribute": "potencia_w", "min": 800, "max": None}), ctx())
    assert not cr.evaluate(rule("rango", {"attribute": "potencia_w", "min": 500, "max": 900}), ctx())
    assert cr.evaluate(rule("obligatorio", {"attributes": ["garantia"]}), ctx())
    assert not cr.evaluate(rule("obligatorio", {"attributes": ["no_en_plantilla"]}), ctx())
    msgs = cr.evaluate(rule("prohibidas", {"words": ["el mejor", "la mejor", "de por vida"],
                                           "fields": ["descripcion", "proveedor"]}), ctx())
    assert len(msgs) == 2 and "«la mejor»" in msgs[0]
    assert not cr.evaluate(rule("prohibidas", {"words": ["mejor"], "fields": ["titulo"]}), ctx())
    assert cr.evaluate(rule("permitidos", {"attribute": "material_vaso", "values": ["Plástico", "Acero"]}), ctx())
    assert not cr.evaluate(rule("permitidos", {"attribute": "material_vaso", "values": ["vidrios"]}), ctx())


def test_scope():
    r = rule("rango", {"attribute": "potencia_w", "min": 800, "categories": ["TV001"]})
    assert not cr.evaluate(r, ctx())
    r = rule("rango", {"attribute": "potencia_w", "min": 800, "suppliers": ["orbit tech"]})
    assert cr.evaluate(r, ctx())


def test_ia_rule_only_blocks_with_verifiable_quote():
    r = rule("ia", {"instruction": "No debe haber superlativos."})
    yes = lambda *_: cr.IaVerdict(cumple=False, motivo="Usa un superlativo", cita="La mejor licuadora")
    invented = lambda *_: cr.IaVerdict(cumple=False, motivo="Usa un superlativo", cita="la número uno")
    ok = lambda *_: cr.IaVerdict(cumple=True, motivo="", cita="")
    assert cr.evaluate(r, ctx(), yes) == ["Usa un superlativo: «La mejor licuadora»."]
    assert "no citó" in cr.evaluate(r, ctx(), invented)[0]
    assert cr.evaluate(r, ctx(), ok) == []
    findings, notes = cr.run([r], ctx(), judge=None)       # sin IA: no se evalúa y queda nota
    assert not findings and "solo al procesar con IA" in notes[0]
