# adapters/mexc.py
import aiohttp
from typing import Dict, Optional, List
from .base import ExchangeAdapter
import asyncio


class MEXCAdapter(ExchangeAdapter):
    name = "mexc"

    # Кандидаты на URL — все известные варианты MEXC API
    CANDIDATES = [
        "https://api.mexc.com/api/v3/capital/config/getall",   # старый Binance-style
        "https://www.mexc.com/open/api/v2/market/coin/list",   # старый v2
        "https://api.mexc.com/api/v4/public/coin/list",         # новый v4
        "https://api.mexc.com/api/v3/currency/list",            # v3 list
        "https://www.mexc.com/open/api/v2/market/coin/listAll", # запасной
    ]

    _valid_url: Optional[str] = None

    @staticmethod
    def _norm_net(name: str) -> str:
        if not name:
            return "All"
        u = name.strip().upper()
        if "TRC20" in u: return "TRC20"
        if "ERC20" in u or "ETH" in u: return "ERC20"
        if "BEP20" in u or "BSC" in u: return "BEP20"
        if "ARBITRUM" in u: return "Arbitrum"
        if "POLYGON" in u or "MATIC" in u: return "Polygon"
        if "SOL" in u: return "Solana"
        if "OPTIMISM" in u: return "Optimism"
        if "TON" in u: return "TON"
        return u

    async def _try_url(self, session: aiohttp.ClientSession, url: str, symbol: str) -> Optional[Dict]:
        """Попробовать один URL"""
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status != 200:
                    return None
                data = await r.json()
        except Exception:
            return None

        # ищем по разным форматам, потому что MEXC иногда меняет структуру
        if isinstance(data, dict):
            items = None
            if "data" in data:
                items = data["data"]
            elif "currencies" in data:
                items = data["currencies"]
            elif isinstance(data.get("result"), list):
                items = data["result"]
            else:
                items = data if isinstance(data, list) else None

            if not items:
                return None

            for item in items:
                coin = item.get("currency") or item.get("coin") or item.get("symbol") or item.get("name")
                if str(coin).upper() == symbol.upper():
                    # соберем сети
                    chains = item.get("networkList") or item.get("chains") or item.get("network") or []
                    nets = []
                    for ch in chains:
                        nname = ch.get("network") or ch.get("chain") or ch.get("chainName") or ""
                        nets.append({
                            "name": self._norm_net(nname),
                            "deposit": "enabled" if ch.get("depositEnable") or ch.get("canDeposit") else "disabled",
                            "withdraw": "enabled" if ch.get("withdrawEnable") or ch.get("canWithdraw") else "disabled",
                            "fee": ch.get("withdrawFee"),
                            "min": ch.get("withdrawMin"),
                        })
                    dep_any = any(n["deposit"] == "enabled" for n in nets)
                    wd_any = any(n["withdraw"] == "enabled" for n in nets)

                    return {
                        "deposit": "enabled" if dep_any else "disabled",
                        "withdraw": "enabled" if wd_any else "disabled",
                        "networks": nets,
                        "source": {"type": "api", "url": url}
                    }
        return None

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol = asset_input.upper()

        async with aiohttp.ClientSession() as session:
            # если уже найден валидный URL — используем только его
            urls = [self._valid_url] if self._valid_url else self.CANDIDATES
            for base in urls:
                result = await self._try_url(session, base, symbol)
                if result:
                    self._valid_url = base
                    # фильтр по сети, если нужно
                    if network:
                        want = network.strip().upper()
                        nets = [n for n in result["networks"] if (n.get("name") or "").upper() == want]
                        result["networks"] = nets
                    return result

        # если ничего не нашлось
        return {
            "deposit": "disabled",
            "withdraw": "disabled",
            "networks": [],
            "source": {"type": "api", "url": "none", "error": "no valid endpoint"}
        }
