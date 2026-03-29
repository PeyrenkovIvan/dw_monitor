# adapters/gate.py
import aiohttp
from typing import Dict, Optional, List
from .base import ExchangeAdapter

API_BASE = "https://api.gateio.ws/api/v4"

class GateAdapter(ExchangeAdapter):
    name = "gate"

    async def _fetch(self, session: aiohttp.ClientSession, url: str, params: dict) -> List[dict]:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=12)) as r:
            r.raise_for_status()
            return await r.json()

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        """
        Используем публичный endpoint Gate для цепей валюты:
        GET /wallet/currency_chains?currency=USDT
        Возвращает список цепей с признаками включённости депозита/вывода.
        Поля обычно: chain, name, deposit_disabled, withdraw_disabled, withdraw_fix_on_chain_fee, withdraw_min, ...
        """
        symbol = asset_input.upper()

        async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
            chains = await self._fetch(
                session,
                f"{API_BASE}/wallet/currency_chains",
                {"currency": symbol}
            )

        if not isinstance(chains, list) or not chains:
            # попытка верифицировать существование валюты (не обязательно)
            return {
                "deposit": "disabled",
                "withdraw": "disabled",
                "networks": [],
                "source": {"type": "api", "url": f"{API_BASE}/wallet/currency_chains?currency={symbol}"},
            }

        nets = []
        for c in chains:
            # Gate может отдавать: {"chain":"ERC20","name":"Ethereum","deposit_disabled":false,"withdraw_disabled":false, ...}
            chain_code = (c.get("chain") or c.get("name") or "").strip()
            dep = not bool(c.get("deposit_disabled"))
            wd  = not bool(c.get("withdraw_disabled"))
            nets.append({
                "name": chain_code,
                "deposit": "enabled" if dep else "disabled",
                "withdraw": "enabled" if wd else "disabled",
                "fee": c.get("withdraw_fix_on_chain_fee"),
                "min": c.get("withdraw_min"),
            })

        # если пользователь просил конкретную сеть — фильтруем (остальные можно игнорить)
        if network:
            n_upper = network.strip().upper()
            nets = [n for n in nets if (n.get("name") or "").upper() == n_upper]

        # агрегируем «общий» статус по активу: enabled, если есть хоть одна включённая сеть
        deposit_enabled  = any(n["deposit"]  == "enabled" for n in nets) if nets else False
        withdraw_enabled = any(n["withdraw"] == "enabled" for n in nets) if nets else False

        return {
            "deposit": "enabled" if deposit_enabled else "disabled",
            "withdraw": "enabled" if withdraw_enabled else "disabled",
            "networks": nets,
            "source": {"type": "api", "url": f"{API_BASE}/wallet/currency_chains?currency={symbol}"}
        }
