"""Query embeddings for the semantic cache.

TitanEmbedder calls Amazon Titan Text Embeddings v2 on Bedrock (normalised vectors, 256 dims by default).
HashEmbedder is a deterministic, offline stand-in for tests: bag-of-words hashed into a fixed-size vector."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    name: str
    dims: int

    def embed(self, text: str) -> np.ndarray: ...


class TitanEmbedder:
    def __init__(self, model_id: str = "amazon.titan-embed-text-v2:0", dims: int = 256,
                 region: str = "us-east-1", client=None):
        import boto3
        self.name, self.dims, self.model_id = f"titan-v2-{dims}", dims, model_id
        self._client = client or boto3.client("bedrock-runtime", region_name=region)
        self._memo: dict[str, np.ndarray] = {}
        self.calls = 0
        self.input_tokens = 0

    def embed(self, text: str) -> np.ndarray:
        if text in self._memo:
            return self._memo[text]
        body = json.dumps({"inputText": text, "dimensions": self.dims, "normalize": True})
        resp = self._client.invoke_model(modelId=self.model_id, body=body)
        payload = json.loads(resp["body"].read())
        self.calls += 1
        self.input_tokens += int(payload.get("inputTextTokenCount", 0))
        v = np.asarray(payload["embedding"], dtype=np.float32)
        self._memo[text] = v
        return v


class HashEmbedder:
    """Offline embedder for tests and dry runs. Similar word sets give similar vectors."""

    def __init__(self, dims: int = 256):
        self.name, self.dims = f"hash-{dims}", dims

    def embed(self, text: str) -> np.ndarray:
        v = np.zeros(self.dims, dtype=np.float32)
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "little")
            v[h % self.dims] += 1.0
        n = np.linalg.norm(v)
        return v / n if n else v
