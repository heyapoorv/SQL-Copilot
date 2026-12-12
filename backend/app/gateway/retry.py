import asyncio
import logging
from typing import Callable, Any

logger = logging.getLogger("copilot.gateway.retry")

async def with_retry(func: Callable, *args, **kwargs) -> Any:
    """Executes a function with exponential backoff on retriable errors."""
    max_retries = 3
    base_delay = 1.0

    for attempt in range(max_retries + 1):
        try:
            return await func(*args, **kwargs)
        except Exception as e:
            # Simplistic check for retriable errors
            error_str = str(e).lower()
            if "429" in error_str or "503" in error_str or "504" in error_str or "timeout" in error_str:
                if attempt == max_retries:
                    logger.error(f"Max retries reached. Failing: {e}")
                    raise
                delay = base_delay * (2 ** attempt)
                logger.warning(f"Retriable error: {e}. Retrying in {delay}s (Attempt {attempt + 1}/{max_retries})")
                await asyncio.sleep(delay)
            else:
                logger.error(f"Non-retriable error: {e}")
                raise
