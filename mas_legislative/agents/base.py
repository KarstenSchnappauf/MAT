from abc import ABC, abstractmethod
from typing import Dict, Any
from pydantic import BaseModel, Field

class Finding(BaseModel):
    issue: str
    confidence: float = Field(..., ge=0, le=1)
    norm_refs: list[str] = []
    severity: str = "info"
    details: dict[str, Any] = {}

class BaseAgent(ABC):
    system_prompt: str
    model_name: str

    @abstractmethod
    def run(self, *args, **kwargs) -> Any:
        ...
