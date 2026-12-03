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


def test_throttle_is_shared_between_threads(monkeypatch):
    """Con varios productos en paralelo, el RPM se respeta entre todos los hilos."""
    import threading
    import time as _t
    from altara.llm.client import LLMClient
    monkeypatch.setenv("GEMINI_RPM", "600")              # una llamada cada 0.1 s
    c = LLMClient()
    model = c.model_for("extraction")
    c._last_call.clear()
    stamps = []
    def call():
        c._throttle(model)
        stamps.append(_t.monotonic())
    threads = [threading.Thread(target=call) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    stamps.sort()
    assert all(b - a >= 0.09 for a, b in zip(stamps, stamps[1:]))
