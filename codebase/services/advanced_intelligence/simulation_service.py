class SimulationService:
    """
    Bounded forecasting with explicit uncertainty.
    """

    async def forecast(self, scenario: dict) -> dict:
        raise NotImplementedError
