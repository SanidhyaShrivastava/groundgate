"""Thin Bedrock Converse wrapper: deterministic decoding, retries on throttling, token + latency accounting.

Costs are ESTIMATES from a user-editable price table (USD per 1M tokens). Verify the numbers on the AWS Bedrock
pricing page for your region before quoting them; token counts are exact (from Bedrock's usage field)."""
from __future__ import annotations

import json
import os
import random
import time
from dataclasses import dataclass

import boto3
from botocore.config import Config
from botocore.exceptions import (ClientError, ConnectionClosedError, ConnectTimeoutError,
                                 EndpointConnectionError, ReadTimeoutError)

NETWORK_ERRORS = (ReadTimeoutError, ConnectTimeoutError, EndpointConnectionError, ConnectionClosedError)

PRICES_FILE = os.environ.get("GROUNDGATE_PRICES", "eval/prices.json")
RETRYABLE = {"ThrottlingException", "ServiceUnavailableException", "ModelNotReadyException",
             "InternalServerException", "TooManyRequestsException"}


@dataclass
class LLMResult:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    model: str
    retries: int = 0


def load_prices(path: str = PRICES_FILE) -> dict[str, dict[str, float]]:
    try:
        return json.load(open(path))["models"]
    except (OSError, KeyError, ValueError):
        return {}


def est_cost(model: str, input_tokens: int, output_tokens: int, prices: dict | None = None) -> float | None:
    p = (prices if prices is not None else load_prices()).get(model)
    if not p:
        return None
    return input_tokens / 1e6 * p["input_per_m"] + output_tokens / 1e6 * p["output_per_m"]


class BedrockLLM:
    def __init__(self, model_id: str, region: str = "us-east-1", max_retries: int = 8):
        self.model_id, self.max_retries = model_id, max_retries
        self._client = boto3.client("bedrock-runtime", region_name=region,
                                    config=Config(retries={"max_attempts": 1}, read_timeout=120))

    def complete(self, user: str, system: str | None = None, max_tokens: int = 256, temperature: float = 0.0) -> LLMResult:
        kwargs = {"modelId": self.model_id, "messages": [{"role": "user", "content": [{"text": user}]}],
                  "inferenceConfig": {"maxTokens": max_tokens, "temperature": temperature}}
        if system:
            kwargs["system"] = [{"text": system}]
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                r = self._client.converse(**kwargs)
            except NETWORK_ERRORS:          # e.g. laptop sleep / Wi-Fi drop mid-run: back off and retry
                if attempt < self.max_retries:
                    time.sleep(min(30.0, (2 ** attempt) * 0.5) * (0.5 + random.random()))
                    continue
                raise
            except ClientError as e:
                code = e.response.get("Error", {}).get("Code", "")
                if code in RETRYABLE and attempt < self.max_retries:
                    time.sleep(min(30.0, (2 ** attempt) * 0.5) * (0.5 + random.random()))   # backoff with jitter
                    continue
                raise
            parts = r["output"]["message"].get("content", [])
            text = "".join(p.get("text", "") for p in parts).strip()
            u = r.get("usage", {})
            return LLMResult(text, int(u.get("inputTokens", 0)), int(u.get("outputTokens", 0)),
                             float(r.get("metrics", {}).get("latencyMs", (time.perf_counter() - t0) * 1000)),
                             self.model_id, attempt)
        raise RuntimeError("unreachable")
