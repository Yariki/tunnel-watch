from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Observation:
    external_id: str
    name: str
    kind: str
    state: str
    data: dict
    metrics: dict = field(default_factory=dict)


class Provider(Protocol):
    async def collect(self) -> list[Observation]: ...
    async def close(self) -> None: ...
