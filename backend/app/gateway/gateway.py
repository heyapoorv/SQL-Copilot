import logging
import time
from typing import Any, AsyncGenerator, Dict
from app.gateway.rate_limiter import RateLimiter
from app.gateway.retry import with_retry
from app.gateway.cache import Cache
from app.gateway.token_tracker import TokenTracker
from app.gateway.response_parser import ResponseParser
from app.gateway.gemini_provider import GeminiProvider

logger = logging.getLogger("copilot.gateway")


class ModelGateway:
    """
    Centralized Model Gateway.
    All LangGraph agents MUST use this class. No direct LLM calls allowed.
    """

    def __init__(self):
        self.provider = GeminiProvider()
        self.rate_limiter = RateLimiter()
        self.cache = Cache()
        self.token_tracker = TokenTracker()
        self.parser = ResponseParser()

    async def generate(self, prompt: str, temperature: float = 0.0, bypass_cache: bool = False) -> Dict[str, Any]:
        start_time = time.time()

        # 1. Cache Check
        if not bypass_cache:
            cached = await self.cache.get(prompt, self.provider.model_name, temperature)
            if cached:
                parsed_cached = self.parser.parse(cached)
                parsed_cached["metadata"]["cached"] = True
                return parsed_cached

        # 2. Rate Limiting
        await self.rate_limiter.acquire()
        try:
            # 3. Execution with Retry
            raw_response = await with_retry(self.provider.generate, prompt, temperature)
        finally:
            self.rate_limiter.release()

        # 4. Parsing & Tracking
        parsed = self.parser.parse(raw_response)
        self.token_tracker.track(
            parsed["usage"]["input_tokens"],
            parsed["usage"]["output_tokens"],
        )

        # 5. Save to Cache
        if not bypass_cache:
            await self.cache.set(
                prompt,
                self.provider.model_name,
                temperature,
                {"text": parsed["text"], "usage": parsed["usage"]},
            )

        latency = time.time() - start_time
        parsed["metadata"]["latency"] = latency
        parsed["metadata"]["cached"] = False
        logger.info(f"Gateway generation complete in {latency:.4f}s")
        return parsed

    async def stream(self, prompt: str, temperature: float = 0.0) -> AsyncGenerator[str, None]:
        await self.rate_limiter.acquire()
        try:
            async for chunk in self.provider.stream(prompt, temperature):
                yield chunk
        finally:
            self.rate_limiter.release()


gateway = ModelGateway()
