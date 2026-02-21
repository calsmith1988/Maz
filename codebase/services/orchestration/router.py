class AssistantRouter:
    """
    Intent routing only. Keep runtime execution concerns separate.
    """

    async def route(self, user_text: str, context: dict) -> dict:
        lowered = (user_text or "").lower()
        if "budget" in lowered:
            agent = "budget_monitor"
        elif "bid" in lowered or "bidding" in lowered:
            agent = "bid_optimizer"
        elif "keyword" in lowered or "search term" in lowered:
            agent = "keyword_researcher"
        elif "asin" in lowered:
            agent = "asin_researcher"
        elif "audit" in lowered or "health" in lowered:
            agent = "account_auditor"
        elif "report" in lowered:
            agent = "report_generator"
        else:
            agent = "campaign_analyst"
        return {
            "agent": agent,
            "client": context.get("client"),
            "marketplace": context.get("marketplace"),
            "task_type": "user_request",
        }
