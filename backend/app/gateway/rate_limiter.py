import asyncio
import logging
import time
from collections import deque
from app.core.config import settings

logger = logging.getLogger("copilot.gateway.rate_limiter")


class RateLimiter:
    """Async sliding-window RPM limiter + concurrency semaphore."""

    def __init__(self):
        self.max_rpm = getattr(settings, "MAX_REQUESTS_PER_MINUTE", 60)
        self.max_concurrent = getattr(settings, "MAX_CONCURRENT_REQUESTS", 5)
        self.semaphore = asyncio.Semaphore(self.max_concurrent)
        self._timestamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self):
        await self.semaphore.acquire()
        try:
            async with self._lock:
                now = time.monotonic()
                while self._timestamps and now - self._timestamps[0] >= 60.0:
                    self._timestamps.popleft()

                if len(self._timestamps) >= self.max_rpm:
                    wait_for = 60.0 - (now - self._timestamps[0]) + 0.05
                    logger.warning(f"RPM limit ({self.max_rpm}) reached; waiting {wait_for:.2f}s.")
                    await asyncio.sleep(max(0.0, wait_for))
                    now = time.monotonic()
                    while self._timestamps and now - self._timestamps[0] >= 60.0:
                        self._timestamps.popleft()

                self._timestamps.append(time.monotonic())
        except Exception:
            self.semaphore.release()
            raise

    def release(self):
        self.semaphore.release()
        logger.debug("Released rate limit token.")
