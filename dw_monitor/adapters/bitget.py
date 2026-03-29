# adapters/bitget.py
import aiohttp
from typing import Dict, Optional, List
from urllib.parse import urlencode

from .base import ExchangeAdapter

BITGET_BASES = [
    "https://api.bitget.com",
    "https://api.bitgetlimited.com",
]

# Публичный список валют с сетями
# Примеры ответов встречаются в двух форматах (v2/v1). Разберём оба.
PATHS = [
    "/api/v2/spot/public/currencies",  # новый v2
    "/api/v2/spot/public/coins",       # запасной v2
    "/api/spot/v1/public/currencies",  # старый v1
]

class BitgetAdapter(ExchangeAdapter):
    name = "bitget"

    @staticmethod
    def _norm_net(name: str) -> str:
        if not name:
            return "All"
        u = name.strip().upper()
        if "TRC20" in u: return "TRC20"
        if "ERC20" in u or u == "ETH": return "ERC20"
        if "BEP20" in u or "BSC" in u: return "BEP20"
        if "ARBITRUM" in u: return "Arbitrum"
        if "POLYGON" in u or "MATIC" in u: return "Polygon"
        if "OPTIMISM" in u: return "Optimism"
        if "SOL" in u: return "Solana"
        if "TON" in u: return "TON"
        return name.strip()

    async def _public_get(self, session: aiohttp.ClientSession, base: str, path: str) -> Dict:
        url = f"{base}{path}"
        async with session.get(
            url,
            headers={"Accept": "application/json", "User-Agent": "dw-monitor/1.0"},
            timeout=aiohttp.ClientTimeout(total=12),
        ) as r:
            r.raise_for_status()
            return await r.json()

    @staticmethod
    def _parse_any(data: Dict, symbol: str) -> Optional[Dict]:
        """
        Приводим ответ Bitget (v2/v1) к нашему формату.
        Ожидаемые поля в одном из вариантов:
          v2: {"code":"00000","data":[{"coin":"USDT","chains":[{"chain":"TRC20","rechargeable":True,"withdrawable":True,"withdrawFee":"1","withdrawMin":"10"}]}]}
          v1: {"code":"00000","data":[{"coin":"USDT","chains":[{"chain":"TRC20","rechargeable":"true","withdrawable":"true","withdrawFee":"1","withdrawMin":"10"}]}]}
        Иногда массив называется coins, а поле сети — chainList. Учтём это.
        """
        if not isinstance(data, dict):
            return None
        code = str(data.get("code") or data.get("status") or "")
        if code not in ("00000", "200", "0", "success"):
            return None

        rows = data.get("data") or data.get("coins") or []
        nets: List[Dict] = []
        for item in rows:
            coin = (item.get("coin") or item.get("symbol") or item.get("asset") or "").upper()
            if coin and coin != symbol:
                continue
            chains = item.get("chains") or item.get("chainList") or []
            for ch in chains:
                name = BitgetAdapter._norm_net(ch.get("chain") or ch.get("chainName") or "")
                raw_dep = ch.get("rechargeable", ch.get("depositable", ch.get("canDeposit", "")))
                raw_wd  = ch.get("withdrawable", ch.get("canWithdraw", ""))
                # в ответах может быть bool/строка/число — приведём
                dep = str(raw_dep).lower() in ("true", "1", "yes")
                wd  = str(raw_wd).lower()  in ("true", "1", "yes")
                fee = ch.get("withdrawFee") or ch.get("fee")
                min_amt = ch.get("withdrawMin") or ch.get("minWithdraw") or ch.get("min")
                nets.append({
                    "name": name or "All",
                    "deposit": "enabled" if dep else "disabled",
                    "withdraw": "enabled" if wd else "disabled",
                    "fee": fee,
                    "min": min_amt,
                })

        dep_any = any(n["deposit"] == "enabled" for n in nets) if nets else False
        wd_any  = any(n["withdraw"] == "enabled" for n in nets) if nets else False

        return {"deposit": "enabled" if dep_any else "disabled",
                "withdraw": "enabled" if wd_any else "disabled",
                "networks": nets}

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol = asset_input.upper()

        last_err = None
        async with aiohttp.ClientSession() as session:
            for base in BITGET_BASES:
                for path in PATHS:
                    try:
                        data = await self._public_get(session, base, path)
                        parsed = self._parse_any(data, symbol)
                        if not parsed:
                            last_err = data
                            continue

                        nets = parsed.get("networks", [])
                        if network:
                            n_up = network.strip().upper()
                            nets = [n for n in nets if (n.get("name") or "").upper() == n_up]
                            parsed["networks"] = nets

                        return {
                            **parsed,
                            "source": {"type": "api", "url": f"{base}{path}?{urlencode({'coin': symbol})}"},
                        }
                    except Exception as e:
                        last_err = e
                        continue

        return {
            "deposit": "disabled",
            "withdraw": "disabled",
            "networks": [],
            "source": {
                "type": "api",
                "url": f"{BITGET_BASES[0]}{PATHS[0]}",
                "error": str(last_err),
            },
        }
