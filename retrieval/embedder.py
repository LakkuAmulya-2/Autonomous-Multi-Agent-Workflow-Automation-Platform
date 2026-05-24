"""OpenAI embedding generation with batching and retry."""
from __future__ import annotations

import asyncio
import structlog
from openai import AsyncOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from configs.settings import get_settings
from configs.model_router import get_embedding_model

logger = structlog.get_logger(__name__)

_BATCH_SIZE = 100  # OpenAI allows up to 2048 inputs per request


class Embedder:
    def __init__(self) -> None:
        settings = get_settings()
        self._client = AsyncOpenAI(api_key=settings.openai_api_key)
        self._model = get_embedding_model()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=10))
    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        response = await self._client.embeddings.create(
            input=texts,
            model=self._model,
        )
        vectors = [item.embedding for item in response.data]
        logger.debug("embedder.batch", count=len(texts), model=self._model)
        return vectors

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of texts, batching to respect API limits."""
        all_embeddings: list[list[float]] = []
        for i in range(0, len(texts), _BATCH_SIZE):
            batch = texts[i: i + _BATCH_SIZE]
            embeddings = await self.embed_batch(batch)
            all_embeddings.extend(embeddings)
            if i + _BATCH_SIZE < len(texts):
                await asyncio.sleep(0.1)  # slight back-off between batches
        return all_embeddings

    async def embed_query(self, query: str) -> list[float]:
        result = await self.embed_batch([query])
        return result[0]


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        _embedder = Embedder()
    return _embedder
