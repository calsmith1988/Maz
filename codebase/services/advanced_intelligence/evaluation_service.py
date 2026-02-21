class EvaluationService:
    """
    Replay/backtesting harness for rule quality and regression checks.
    """

    async def run_replay(self, replay_config: dict) -> dict:
        raise NotImplementedError
