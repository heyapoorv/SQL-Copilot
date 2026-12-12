import json
from pathlib import Path
import pytest
from app.agents.planner import PlannerAgent


@pytest.mark.asyncio
async def test_benchmark_dataset_intents():
    dataset_path = Path(__file__).parent / "benchmark_dataset.json"
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    agent = PlannerAgent()

    for case in cases:
        result = await agent.determine_intent(case["question"])
        assert result["intent"] == case["expected_intent"], f"Mismatch for: {case['question']}"
