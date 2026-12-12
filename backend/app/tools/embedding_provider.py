import asyncio
import hashlib
import logging
import math
from typing import List
from app.core.config import settings

logger = logging.getLogger("copilot.tools.embeddings")


class EmbeddingProvider:
    """Wrapper for Gemini Embeddings via google-genai SDK with deterministic local fallback."""

    def __init__(self):
        self.dimension = getattr(settings, "EMBEDDING_DIMENSION", 1024)
        self.model = getattr(settings, "EMBEDDING_MODEL", "gemini-embedding-001")
        self._client = None

    def _get_client(self):
        if self._client is None and settings.GEMINI_API_KEY:
            try:
                from google import genai

                self._client = genai.Client(api_key=settings.GEMINI_API_KEY)
            except Exception as e:
                logger.warning(f"Failed to initialize google.genai client: {e}")
        return self._client

    def _fallback_embed(self, text: str) -> List[float]:
        """Deterministic n-gram hashed embedding for offline/test environments."""
        vec = [0.0] * self.dimension
        normalized = text.lower().strip()
        if not normalized:
            return vec
        tokens = normalized.split()
        shingles = tokens + [normalized[i : i + 3] for i in range(max(1, len(normalized) - 2))]
        for token in shingles:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if (digest[4] % 2 == 0) else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def _embed_sync(self, texts: List[str]) -> List[List[float]]:
        client = self._get_client()
        if client is None:
            if settings.is_production:
                raise RuntimeError("GEMINI_API_KEY is required for embeddings in production.")
            return [self._fallback_embed(t) for t in texts]
        try:
            from google.genai import types

            response = client.models.embed_content(
                model=self.model,
                contents=texts if len(texts) > 1 else texts[0],
                config=types.EmbedContentConfig(output_dimensionality=self.dimension),
            )
            embeddings = getattr(response, "embeddings", None) or []
            vectors = [list(e.values) for e in embeddings]
            if len(vectors) == len(texts):
                return vectors
            if settings.is_production:
                raise RuntimeError("Embedding response count mismatch.")
        except Exception as e:
            if settings.is_production:
                logger.error(f"Gemini embedding call failed in production: {e}")
                raise RuntimeError(f"Embedding generation failed: {e}") from e
            logger.warning(f"Gemini embedding call failed, using local fallback: {e}")
        return [self._fallback_embed(t) for t in texts]

    async def embed_text(self, text: str) -> List[float]:
        vectors = await asyncio.to_thread(self._embed_sync, [text])
        return vectors[0]

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(self._embed_sync, texts)
