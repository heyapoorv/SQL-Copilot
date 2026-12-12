import logging
from typing import Any, AsyncGenerator, Dict
from app.core.config import settings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage

logger = logging.getLogger("copilot.gateway.provider")


class GeminiProvider:
    """Concurrency-safe interface to Gemini SDK via LangChain."""

    def __init__(self):
        self.api_key = settings.GEMINI_API_KEY
        self.model_name = settings.MODEL_NAME or "gemini-2.5-flash"
        self._llms: Dict[float, ChatGoogleGenerativeAI] = {}

    def _get_llm(self, temperature: float = 0.0) -> ChatGoogleGenerativeAI:
        temp_key = round(float(temperature), 3)
        if temp_key not in self._llms:
            self._llms[temp_key] = ChatGoogleGenerativeAI(
                model=self.model_name,
                google_api_key=self.api_key,
                temperature=temp_key,
            )
        return self._llms[temp_key]

    async def generate(self, prompt: str, temperature: float = 0.0) -> Dict[str, Any]:
        logger.debug(f"Calling Gemini with model {self.model_name}")
        llm = self._get_llm(temperature=temperature)
        response = await llm.ainvoke([HumanMessage(content=prompt)])

        usage_meta = getattr(response, "usage_metadata", None) or {}
        if not usage_meta and hasattr(response, "response_metadata"):
            usage_meta = response.response_metadata.get("token_usage", {}) or {}

        input_tokens = int(usage_meta.get("input_tokens") or usage_meta.get("prompt_token_count") or 0)
        output_tokens = int(usage_meta.get("output_tokens") or usage_meta.get("candidates_token_count") or 0)

        content = response.content
        if isinstance(content, list):
            content = "".join(
                part.get("text", str(part)) if isinstance(part, dict) else str(part)
                for part in content
            )

        return {
            "text": str(content),
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            },
            "finish_reason": (getattr(response, "response_metadata", {}) or {}).get("finish_reason", "STOP"),
        }

    async def stream(self, prompt: str, temperature: float = 0.0) -> AsyncGenerator[str, None]:
        logger.debug(f"Streaming from Gemini with model {self.model_name}")
        llm = self._get_llm(temperature=temperature)
        async for chunk in llm.astream([HumanMessage(content=prompt)]):
            if chunk.content:
                yield str(chunk.content)
