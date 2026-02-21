class MemoryService:
    """
    Holds account/thread/user context and preference memory.
    """

    async def get_active_context(self, key: str) -> dict:
        raise NotImplementedError

    async def set_active_context(self, key: str, data: dict) -> None:
        raise NotImplementedError
