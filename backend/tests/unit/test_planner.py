from unittest.mock import AsyncMock, patch
import pytest
from app.agents.planner import PlannerAgent

@pytest.mark.asyncio
async def test_planner_rule_based_analytics():
    agent = PlannerAgent()
    result = await agent.determine_intent("Show me the top 10 sales for last month")
    
    assert result["intent"] == "analytics"
    assert result["confidence"] == 0.95

@pytest.mark.asyncio
async def test_planner_rule_based_schema():
    agent = PlannerAgent()
    result = await agent.determine_intent("What tables do we have?")
    
    assert result["intent"] == "schema_lookup"

@pytest.mark.asyncio
@patch('app.agents.planner.gateway')
async def test_planner_fallback_gateway(mock_gateway):
    mock_gateway.generate = AsyncMock(return_value={
        "text": '{"intent": "optimize_sql", "confidence": 0.8}'
    })
    
    agent = PlannerAgent()
    # "fix this" isn't explicitly in the rule set keywords, it should trigger fallback
    result = await agent.determine_intent("please fix this weird thing")
    
    assert result["intent"] == "optimize_sql"
    assert result["confidence"] == 0.8
    mock_gateway.generate.assert_called_once()
