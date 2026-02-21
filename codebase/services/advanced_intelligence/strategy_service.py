"""
Strategy review service (deferred).

Will coordinate cross-agent strategic alignment:
- collect recent insight outputs across all 5 native services
- compare against historical patterns (via memory_service)
- produce a strategic summary for operator review

This replaces the legacy StrategyManager which mixed orchestration, LLM prompting,
and Slack messaging in a single agent. The native version will:
- receive structured insight outputs (no direct data access)
- produce contract-shaped strategy recommendations
- not execute any actions (execution stays in policy_and_execution)
"""

from typing import Any


class StrategyService:
    """
    Native strategy review service.
    Accepts insight summaries and produces strategic alignment recommendations.
    """

    async def review(
        self,
        *,
        client: str,
        marketplace: str,
        insight_summaries: list[dict[str, Any]] | None = None,
        task_type: str = "weekly_alignment",
    ) -> dict[str, Any]:
        raise NotImplementedError(
            "StrategyService is deferred until orchestration-to-insight wiring is complete. "
            "See buckets/advanced-intelligence/CONTRACT.md."
        )
