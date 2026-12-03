import time

from altara.llm.client import LLMClient


def test_throttle_spaces_calls(monkeypatch):
    c = LLMClient(provider="none")
    c.cfg = {**c.cfg, "rate_limits": {"m": {"rpm": 600}}}   # una llamada cada 0.1 s
    slept = []
    monkeypatch.setattr(time, "sleep", lambda s: slept.append(s))
    c._throttle("m")
    c._throttle("m")
    assert slept and 0 < slept[0] <= 0.1


def test_unknown_price_is_flagged_not_free():
    c = LLMClient(provider="none")
    assert c._cost("modelo-sin-precio", 1000, 1000) == -1.0
    assert c._cost("gemini-3.5-flash-lite", 1_000_000, 0) == 0.30


def test_no_llm_mode_is_disabled():
    assert LLMClient(provider="none").enabled is False
