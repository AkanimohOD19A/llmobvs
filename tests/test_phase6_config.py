import pathlib
import re
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
yaml = pytest.importorskip("yaml")


def test_phoenix_collector_override_restates_all_exporters():
    base = yaml.safe_load((ROOT / "collector/otel-collector.yaml").read_text())
    extra = yaml.safe_load((ROOT / "collector/phoenix.yaml").read_text())
    base_exporters = base["service"]["pipelines"]["traces"]["exporters"]
    merged = extra["service"]["pipelines"]["traces"]["exporters"]
    # Lists are replaced on merge, so nothing from the base may be dropped.
    assert set(base_exporters) <= set(merged) and "otlphttp/phoenix" in merged
    assert extra["exporters"]["otlphttp/phoenix"]["endpoint"] == "http://phoenix:6006"
    assert "receivers" not in extra["service"]["pipelines"]["traces"]  # inherited, not restated


def test_phoenix_override_service_and_collector_wiring():
    o = yaml.safe_load((ROOT / "docker-compose.phoenix.yml").read_text())
    assert o["services"]["phoenix"]["mem_limit"]
    ports = o["services"]["phoenix"]["ports"]
    assert ports == ["127.0.0.1:6006:6006"]            # no host clash with the Collector's 4317
    assert "--config=/etc/otelcol/phoenix.yaml" in o["services"]["otel-collector"]["command"]


def test_override_composes_with_base_file():
    r = subprocess.run(["docker", "compose", "-f", str(ROOT / "docker-compose.yml"),
                        "-f", str(ROOT / "docker-compose.phoenix.yml"), "config", "-q"],
                       capture_output=True, text=True)
    if r.returncode != 0 and "not found" in (r.stderr + str(r.returncode)).lower():
        pytest.skip("docker CLI not available")
    assert r.returncode == 0, r.stderr


def test_tradeoff_doc_has_sources_and_no_fake_measurements():
    t = (ROOT / "docs/tradeoffs.md").read_text(encoding="utf-8")
    assert "arize.com/docs/phoenix" in t and "langfuse.com/docs" in t
    # the measured table must still be honest placeholders, not invented numbers
    measured = t.split("## Measured in this project")[1].split("## Decision")[0]
    assert "TODO" in measured and not re.search(r"\d+\s?(MB|GB|ms)", measured)
