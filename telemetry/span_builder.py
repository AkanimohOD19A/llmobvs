"""Hand-built OpenTelemetry-shaped spans. Stdlib only.

Goal: learn what a span IS before the OTel SDK hides it from you.
A span = ids + parent link + name + start/end (ns) + status + attributes.
A trace = all spans sharing one trace_id.

GenAI attribute names follow the OTel GenAI semantic conventions, which are
still marked "development". Names have changed before (e.g. gen_ai.system ->
gen_ai.provider.name). Pin the version you build against and re-check upstream.
"""
from __future__ import annotations

import json
import secrets
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

SEMCONV_NOTE = "OTel GenAI semconv (development), pinned Dec 2026 - verify upstream"

_current: ContextVar["Span | None"] = ContextVar("current_span", default=None)


def new_trace_id() -> str:
    return secrets.token_hex(16)  # 32 hex chars


def new_span_id() -> str:
    return secrets.token_hex(8)  # 16 hex chars


@dataclass
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    start_ns: int
    end_ns: int | None = None
    status: str = "UNSET"  # UNSET | OK | ERROR
    attributes: dict[str, Any] = field(default_factory=dict)

    def set(self, **attrs: Any) -> None:
        # kwargs can't contain dots, so "__" stands in: gen_ai__request__model
        for k, v in attrs.items():
            self.attributes[k.replace("__", ".")] = v

    def set_attr(self, key: str, value: Any) -> None:
        self.attributes[key] = value

    @property
    def duration_s(self) -> float:
        return ((self.end_ns or time.time_ns()) - self.start_ns) / 1e9

    def to_record(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "name": self.name,
            "start_time_unix_nano": self.start_ns,
            "end_time_unix_nano": self.end_ns,
            "status": self.status,
            "attributes": self.attributes,
        }


class JsonlExporter:
    """Appends one JSON record per finished span."""

    def __init__(self, path: str):
        self.path = path

    def __call__(self, span: Span) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(span.to_record()) + "\n")


class ListExporter:
    """Keeps spans in memory. Handy for tests."""

    def __init__(self) -> None:
        self.spans: list[Span] = []

    def __call__(self, span: Span) -> None:
        self.spans.append(span)


class Tracer:
    def __init__(self, exporters: list[Callable[[Span], None]] | None = None):
        self.exporters = exporters or []
        self.on_end: list[Callable[[Span], None]] = []  # e.g. metrics hooks

    @contextmanager
    def start_span(self, name: str, **attrs: Any) -> Iterator[Span]:
        parent = _current.get()
        span = Span(
            name=name,
            trace_id=parent.trace_id if parent else new_trace_id(),
            span_id=new_span_id(),
            parent_span_id=parent.span_id if parent else None,
            start_ns=time.time_ns(),
        )
        span.set(**attrs)
        token = _current.set(span)
        try:
            yield span
            if span.status == "UNSET":
                span.status = "OK"
        except Exception as exc:
            span.status = "ERROR"
            span.attributes["error.type"] = type(exc).__name__
            raise
        finally:
            span.end_ns = time.time_ns()
            _current.reset(token)
            for hook in self.on_end:
                hook(span)
            for export in self.exporters:
                export(span)

    @contextmanager
    def genai_chat_span(
        self,
        *,
        provider: str,
        model: str,
        tenant_id: str,
        feature: str,
        prompt_version: str,
    ) -> Iterator[Span]:
        """A generation span carrying the GenAI semconv attributes."""
        with self.start_span(
            f"chat {model}",
            **{
                "gen_ai__operation__name": "chat",
                "gen_ai__provider__name": provider,
                "gen_ai__request__model": model,
                "app__tenant_id": tenant_id,
                "app__feature": feature,
                "app__prompt_version": prompt_version,
            },
        ) as span:
            yield span


def record_usage(span: Span, *, response_model: str, input_tokens: int,
                 output_tokens: int, finish_reason: str, cost_usd: float) -> None:
    span.set(
        gen_ai__response__model=response_model,
        gen_ai__usage__input_tokens=input_tokens,
        gen_ai__usage__output_tokens=output_tokens,
        gen_ai__response__finish_reasons=[finish_reason],
        app__cost_usd=round(cost_usd, 8),
    )
