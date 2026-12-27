"""Where eval rows go. ClickHouse over its HTTP interface (stdlib only), JSONL, or memory."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request


class MemorySink:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def write(self, rows: list[dict]) -> None:
        self.rows.extend(rows)


class JsonlSink:
    def __init__(self, path: str = "eval_scores.jsonl") -> None:
        self.path = path

    def write(self, rows: list[dict]) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")


class ClickHouseSink:
    def __init__(self, url: str | None = None, user: str | None = None,
                 password: str | None = None, table: str = "otel.eval_scores") -> None:
        self.url = (url or os.getenv("CLICKHOUSE_URL", "http://localhost:8123")).rstrip("/")
        self.user = user or os.getenv("CLICKHOUSE_USER", "otel")
        self.password = password or os.getenv("CLICKHOUSE_PASSWORD", "otel")
        self.table = table

    def write(self, rows: list[dict]) -> None:
        if not rows:
            return
        query = urllib.parse.urlencode({
            "user": self.user,
            "password": self.password,
            "query": f"INSERT INTO {self.table} FORMAT JSONEachRow",
        })
        body = "\n".join(json.dumps(r) for r in rows).encode("utf-8")
        req = urllib.request.Request(f"{self.url}/?{query}", data=body, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"ClickHouse insert failed ({exc.code}): {detail}") from exc

    def query(self, sql: str) -> str:
        """Run a read query over HTTP and return the raw text result."""
        qs = urllib.parse.urlencode({"user": self.user, "password": self.password})
        req = urllib.request.Request(f"{self.url}/?{qs}", data=sql.encode("utf-8"), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.read().decode("utf-8").strip()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"ClickHouse query failed ({exc.code}): {detail}") from exc
