import asyncio

from contracts.schemas.decision_output import DecisionOutput
from services.insights_and_decisions.decision_engine import DecisionEngine


def test_decision_engine_smoke():
    engine = DecisionEngine()
    output = asyncio.run(
        engine.evaluate(
            {
                "client": "Test",
                "marketplace": "US",
                "campaign": "Campaign A",
                "current_budget": 30.0,
                "spend": 30.0,
                "sales": 150.0,
                "clicks": 20,
                "acos_target": 25.0,
            }
        )
    )
    assert isinstance(output, DecisionOutput)
    assert len(output.recommendations) == 1
    assert output.recommendations[0].recommendation_id.startswith("Test:US:Campaign A")
    assert output.summary != ""
