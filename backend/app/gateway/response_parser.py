from typing import Any, Dict


class ResponseParser:
    """Normalizes raw LLM responses into a standard schema."""

    @staticmethod
    def parse(raw_response: Any) -> Dict[str, Any]:
        if isinstance(raw_response, dict):
            text = str(raw_response.get("text", ""))
            usage = raw_response.get("usage") or {}
            return {
                "text": text,
                "metadata": raw_response.get("metadata", {}),
                "usage": {
                    "input_tokens": int(usage.get("input_tokens", 0)),
                    "output_tokens": int(usage.get("output_tokens", 0)),
                },
                "finish_reason": raw_response.get("finish_reason", "STOP"),
            }

        return {
            "text": str(raw_response),
            "metadata": {},
            "usage": {"input_tokens": 0, "output_tokens": 0},
            "finish_reason": "STOP",
        }
