"""A fake RAG app: retrieve -> rerank -> generate. No API keys, no network.

The fake LLM is deterministic given a seed, and `prompt_version` changes its
answer quality, so Phase 5's "ship a worse prompt" demo works offline.
"""
from __future__ import annotations

import os
import random
import time

from telemetry.span_builder import Tracer, record_usage

# $ per 1M tokens (input, output). Made-up numbers; keep real ones in a table.
PRICES = {"fake-small": (0.15, 0.60), "fake-large": (2.50, 10.00)}

CORPUS = {
    "refund": "Refunds are processed within 5 business days to the original payment method.",
    "limits": "The free plan allows 100 requests per day; Pro allows 10,000.",
    "security": "All data is encrypted at rest with AES-256 and in transit with TLS 1.3.",
    "support": "Support is available 24/7 via chat and email at help@example.com.",
}


def cost_usd(model: str, in_tok: int, out_tok: int) -> float:
    pin, pout = PRICES[model]
    return (in_tok * pin + out_tok * pout) / 1_000_000


def fake_llm(prompt: str, context: str, prompt_version: str, rng: random.Random,
             error_rate: float = 0.0) -> tuple[str, int, int]:
    time.sleep(rng.uniform(0.005, 0.03))  # fake latency
    if rng.random() < error_rate:
        raise TimeoutError("upstream model timeout")
    if prompt_version == "v2_bad":
        answer = "I think it depends. Please check the docs."  # vague, ignores context
    else:
        answer = context  # good prompt: grounded answer
    in_tok = max(1, len((prompt + context).split()) * 4 // 3)
    out_tok = max(1, len(answer.split()) * 4 // 3)
    return answer, in_tok, out_tok


class RagApp:
    def __init__(self, tracer: Tracer, seed: int = 7):
        self.tracer = tracer
        self.rng = random.Random(seed)

    def answer(self, question: str, *, tenant_id: str, feature: str,
               prompt_version: str = "v1", model: str = "fake-small",
               error_rate: float = 0.0) -> str:
        with self.tracer.start_span("rag.request", **{"app.tenant_id": tenant_id,
                                                      "app.feature": feature}):
            with self.tracer.start_span("rag.retrieve") as s:
                hits = [k for k in CORPUS if k in question.lower()] or ["support"]
                s.set_attr("app.retrieved_docs", len(hits))
                time.sleep(self.rng.uniform(0.002, 0.01))
            with self.tracer.start_span("rag.rerank") as s:
                best = hits[0]
                s.set_attr("app.top_doc", best)
            context = CORPUS[best]
            with self.tracer.genai_chat_span(
                provider="fake", model=model, tenant_id=tenant_id,
                feature=feature, prompt_version=prompt_version,
            ) as span:
                answer, in_tok, out_tok = fake_llm(
                    question, context, prompt_version, self.rng, error_rate)
                record_usage(span, response_model=model, input_tokens=in_tok,
                             output_tokens=out_tok, finish_reason="stop",
                             cost_usd=cost_usd(model, in_tok, out_tok))
                span.set_attr("app.answer_chars", len(answer))
                # Prompts/answers can hold user data and bloat storage, so content is opt-in.
                if os.getenv("LLM_LOG_CONTENT") == "1":
                    span.set_attr("app.answer_preview", answer[:120])
            return answer
