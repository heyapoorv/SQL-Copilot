import pytest
from typing import AsyncGenerator
from unittest.mock import AsyncMock

@pytest.fixture
def mock_gateway():
    """Mock the Gemini Model Gateway to prevent real network calls."""
    mock = AsyncMock()
    mock.generate.return_value = {
        "text": '{"intent": "analytics", "confidence": 0.99}',
        "metadata": {"latency": 0.1},
        "usage": {"input_tokens": 10, "output_tokens": 10}
    }
    return mock
