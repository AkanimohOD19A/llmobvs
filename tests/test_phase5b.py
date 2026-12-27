import urllib.request

from evals import loop, sinks
from traffic import seed


def test_wait_before_run():
    assert loop.wait_before_run(None, 86400) == 0          # unknown: run
    assert loop.wait_before_run(10**9, 86400) == 0         # empty table (1970): run now
    assert loop.wait_before_run(600, 86400) == 86400 - 600  # recent run: wait the remainder
    assert loop.wait_before_run(86400, 86400) == 0


def test_seed_skips_when_already_seeded(monkeypatch):
    monkeypatch.setattr(seed, "already_seeded", lambda sink=None: True)
    monkeypatch.setattr(seed.subprocess, "call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
    assert seed.main([]) == 0


def test_seed_runs_both_steps_in_order_when_empty_or_forced(monkeypatch):
    calls = []
    monkeypatch.setattr(seed, "already_seeded", lambda sink=None: True)  # forced anyway
    monkeypatch.setattr(seed.time, "sleep", lambda s: None)
    monkeypatch.setattr(seed.subprocess, "call", lambda cmd, **k: calls.append(cmd) or 0)
    assert seed.main(["--force"]) == 0
    assert [c[1:3] for c in calls] == [["-m", "evals.runner"], ["-m", "traffic.generate"]]


def test_seed_stops_on_first_failure(monkeypatch):
    monkeypatch.setattr(seed, "already_seeded", lambda sink=None: False)
    monkeypatch.setattr(seed.time, "sleep", lambda s: None)
    calls = []
    monkeypatch.setattr(seed.subprocess, "call", lambda cmd, **k: calls.append(cmd) or 3)
    assert seed.main([]) == 3 and len(calls) == 1


def test_already_seeded_parses_count_and_survives_errors():
    class S:
        def __init__(self, v): self.v = v
        def query(self, sql):
            if isinstance(self.v, Exception): raise self.v
            return self.v
    assert seed.already_seeded(S("42")) is True
    assert seed.already_seeded(S("0")) is False
    assert seed.already_seeded(S(RuntimeError("down"))) is False


def test_clickhouse_query_posts_sql_and_returns_text(monkeypatch):
    seen = {}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"7\n"

    def fake(req, timeout=0):
        seen["url"], seen["body"] = req.full_url, req.data
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    out = sinks.ClickHouseSink(url="http://ch:8123").query("SELECT 1")
    assert out == "7" and seen["body"] == b"SELECT 1" and "user=otel" in seen["url"]
