from abc import ABC, abstractmethod
from typing import Dict, Optional

class ExchangeAdapter(ABC):
    name: str

    def __init__(self, secrets: Optional[Dict] = None):
        self.secrets = secrets or {}

    @abstractmethod
    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        """
        Должен вернуть "сырой" снапшот (как минимум поля deposit/withdraw/networks/source),
        который затем пройдёт через normalize.normalize_snapshot.
        """
        ...

class DummyAdapter(ExchangeAdapter):
    name = "dummy"

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        nets = [{"name": network or "All", "deposit": "enabled", "withdraw": "enabled"}]
        return {"deposit": "enabled", "withdraw": "enabled", "networks": nets, "source": {"type": "dummy"}}
