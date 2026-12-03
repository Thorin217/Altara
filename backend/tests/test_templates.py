from altara.ingest import load_package
from altara.templates import describe, extraction_model, template_for


def test_units_and_types_from_names():
    assert describe("capacidad_l", True).unit == "L"
    assert describe("velocidad_máxima_kmh", True).unit == "km/h"       # sufijo largo antes que _h
    assert describe("autonomía_horas", True).unit == "h"
    assert describe("velocidades", True).type == "entero"
    assert describe("plegable", True).type == "sí/no"
    v = describe("voltaje", True)
    assert v.type == "texto" and v.unit == "V"                         # admite rangos "220-240 V"
    assert describe("área_carrera_cm", False).type == "texto"
    assert describe("puertos_hdmi", True).label == "Puertos HDMI"


def test_every_taxonomy_attribute_gets_a_spec():
    for cat in load_package().taxonomy.values():
        tpl = template_for(cat)
        assert len(tpl.attributes) == len(cat.required) + len(cat.optional)
        assert all(a.key.isascii() for a in tpl.attributes)


def test_extraction_model_accepts_candidate_lists():
    cat = load_package().taxonomy["BLD001"]
    Model = extraction_model(template_for(cat))
    m = Model.model_validate({"capacidad_l": [{"value": "1.7", "unit": "L", "fragment_id": "F06", "quote": "Capacidad 1.7 L"}]})
    assert m.capacidad_l[0].value == "1.7"
    assert m.potencia_w == []                                           # "no encontrado" es válido
