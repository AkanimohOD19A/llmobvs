"""Cheap guards on the Phase 3 config files. These do NOT prove the stack runs; docker does."""
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
yaml = pytest.importorskip("yaml")


def test_dashboard_json_has_the_hero_panels():
    d = json.loads((ROOT / "grafana/dashboards/llm-observability.json").read_text(encoding="utf-8"))
    titles = " | ".join(p["title"].lower() for p in d["panels"])
    for word in ("latency", "error", "tokens", "cost", "eval"):
        assert word in titles
    for p in d["panels"]:
        assert p["targets"][0]["rawSql"].strip().upper().startswith("SELECT")
        assert p["datasource"]["uid"] == "clickhouse-otel"


def test_datasource_uid_matches_dashboard():
    ds = yaml.safe_load((ROOT / "grafana/provisioning/datasources/clickhouse.yml").read_text())
    assert ds["datasources"][0]["uid"] == "clickhouse-otel"


def test_collector_listens_on_otlp_http_and_exports_to_clickhouse():
    c = yaml.safe_load((ROOT / "collector/otel-collector.yaml").read_text())
    assert c["receivers"]["otlp"]["protocols"]["http"]["endpoint"].endswith(":4318")
    assert "clickhouse" in c["service"]["pipelines"]["traces"]["exporters"]


def test_compose_has_three_services_with_memory_limits():
    c = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert set(c["services"]) == {"clickhouse", "otel-collector", "grafana"}
    assert all("mem_limit" in s for s in c["services"].values())
