from dataclasses import dataclass


@dataclass
class AnalyzeRequest:
    client: str
    marketplace: str
    task_type: str
    user_message: str = ""
