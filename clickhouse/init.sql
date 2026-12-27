CREATE DATABASE IF NOT EXISTS otel;

-- Written by the Phase 4 eval runner. trace_id links a score to its trace.
CREATE TABLE IF NOT EXISTS otel.eval_scores
(
    run_id          String,
    ts              DateTime64(3) DEFAULT now64(3),
    prompt_version  LowCardinality(String),
    task_id         String,
    trace_id        String,
    metric          LowCardinality(String),
    score           Float64,
    passed          UInt8
)
ENGINE = MergeTree
ORDER BY (ts, run_id, task_id);

-- Joining prices at query time means a price change fixes the whole board.
CREATE TABLE IF NOT EXISTS otel.model_prices
(
    model         String,
    input_per_m   Float64,
    output_per_m  Float64
)
ENGINE = ReplacingMergeTree
ORDER BY model;

INSERT INTO otel.model_prices VALUES ('fake-small', 0.15, 0.60), ('fake-large', 2.50, 10.00);
