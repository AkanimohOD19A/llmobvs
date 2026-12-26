"""Tiny Prometheus-style metrics, from scratch. Stdlib only.

Counter + Histogram with labels, and render() in the Prometheus text
exposition format. Later you swap this for prometheus_client; the point
now is seeing that a histogram is just cumulative bucket counters.
"""
from __future__ import annotations

import threading
from collections import defaultdict

DEFAULT_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _fmt_labels(names: tuple[str, ...], values: tuple[str, ...], extra: str = "") -> str:
    parts = [f'{n}="{v}"' for n, v in zip(names, values)]
    if extra:
        parts.append(extra)
    return "{" + ",".join(parts) + "}" if parts else ""


class Counter:
    def __init__(self, name: str, help_: str, labels: tuple[str, ...] = ()):
        self.name, self.help, self.labels = name, help_, labels
        self._v: dict[tuple[str, ...], float] = defaultdict(float)
        self._lock = threading.Lock()

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        key = tuple(str(labels[l]) for l in self.labels)
        with self._lock:
            self._v[key] += amount

    def value(self, **labels: str) -> float:
        return self._v[tuple(str(labels[l]) for l in self.labels)]

    def render(self) -> list[str]:
        out = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} counter"]
        for key, v in sorted(self._v.items()):
            out.append(f"{self.name}{_fmt_labels(self.labels, key)} {v}")
        return out


class Histogram:
    def __init__(self, name: str, help_: str, labels: tuple[str, ...] = (),
                 buckets: tuple[float, ...] = DEFAULT_BUCKETS):
        self.name, self.help, self.labels = name, help_, labels
        self.buckets = tuple(sorted(buckets))
        self._counts: dict[tuple[str, ...], list[int]] = {}
        self._sum: dict[tuple[str, ...], float] = defaultdict(float)
        self._n: dict[tuple[str, ...], int] = defaultdict(int)
        self._lock = threading.Lock()

    def observe(self, value: float, **labels: str) -> None:
        key = tuple(str(labels[l]) for l in self.labels)
        with self._lock:
            counts = self._counts.setdefault(key, [0] * len(self.buckets))
            for i, upper in enumerate(self.buckets):
                if value <= upper:
                    counts[i] += 1  # cumulative: every bucket >= value counts it
            self._sum[key] += value
            self._n[key] += 1

    def render(self) -> list[str]:
        out = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} histogram"]
        for key, counts in sorted(self._counts.items()):
            for upper, c in zip(self.buckets, counts):
                le = 'le="%s"' % upper
                out.append(f"{self.name}_bucket{_fmt_labels(self.labels, key, le)} {c}")
            inf = 'le="+Inf"'
            out.append(f"{self.name}_bucket{_fmt_labels(self.labels, key, inf)} {self._n[key]}")
            out.append(f"{self.name}_sum{_fmt_labels(self.labels, key)} {self._sum[key]}")
            out.append(f"{self.name}_count{_fmt_labels(self.labels, key)} {self._n[key]}")
        return out


class Registry:
    def __init__(self) -> None:
        self.items: list[Counter | Histogram] = []

    def register(self, m):
        self.items.append(m)
        return m

    def render(self) -> str:
        lines: list[str] = []
        for m in self.items:
            lines += m.render()
        return "\n".join(lines) + "\n"


# Labels stay LOW-cardinality: tenant + feature are fine, trace_id never is.
registry = Registry()
REQUEST_SECONDS = registry.register(Histogram(
    "llm_request_duration_seconds", "LLM request latency", ("tenant", "feature")))
TOKENS = registry.register(Counter(
    "llm_tokens_total", "Tokens used", ("tenant", "feature", "type")))
COST = registry.register(Counter(
    "llm_cost_usd_total", "Estimated spend in USD", ("tenant", "feature")))
ERRORS = registry.register(Counter(
    "llm_errors_total", "Failed LLM requests", ("tenant", "feature")))


def metrics_hook(span) -> None:
    """Attach to Tracer.on_end: turns finished generation spans into metrics."""
    a = span.attributes
    if a.get("gen_ai.operation.name") != "chat":
        return
    lbl = {"tenant": a.get("app.tenant_id", "unknown"), "feature": a.get("app.feature", "unknown")}
    REQUEST_SECONDS.observe(span.duration_s, **lbl)
    if span.status == "ERROR":
        ERRORS.inc(**lbl)
        return
    TOKENS.inc(a.get("gen_ai.usage.input_tokens", 0), type="input", **lbl)
    TOKENS.inc(a.get("gen_ai.usage.output_tokens", 0), type="output", **lbl)
    COST.inc(a.get("app.cost_usd", 0.0), **lbl)
