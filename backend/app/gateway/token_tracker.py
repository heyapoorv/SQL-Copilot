from typing import Dict

class TokenTracker:
    """Tracks token usage across requests."""
    def __init__(self):
        self.total_input = 0
        self.total_output = 0

    def track(self, input_tokens: int, output_tokens: int):
        self.total_input += input_tokens
        self.total_output += output_tokens

    def get_usage(self) -> Dict[str, int]:
        return {
            "input_tokens": self.total_input,
            "output_tokens": self.total_output,
            "total_tokens": self.total_input + self.total_output
        }
