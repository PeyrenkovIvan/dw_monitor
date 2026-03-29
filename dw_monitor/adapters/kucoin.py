# adapters/kucoin.py
import aiohttp
from typing import Dict, Optional, List
from urllib.parse import urlencode

from .base import ExchangeAdapter

# несколько баз на случай региональных нюансов
KUCOIN_BASES = [
    "https://api.kucoin.com",
    "https://openapi-v2.kucoin.com",
]

# Возможные пути (у KuCoin есть v1 и v3; покроем оба)
# - /api/v1/currencies?currency=USDT
# - /api/v3/currencies?currency=USDT
KUCOIN_PATHS = [
    "/api/v3/currencies",
    "/api/v1/currencies",
]


class KucoinAdapter(ExchangeAdapter):
    """
    Публичное получение статусов депозит/вывод по монете.
    Нормализуем в формат нашего ядра.
    """
    name = "kucoin"

    @staticmethod
    def _norm_net(name: str) -> str:
        if not name:
            return "All"
        u = name.strip().upper()
        if "TRC20" in u: return "TRC20"
        if "ERC20" in u or u == "ETH": return "ERC20"
        if "BEP20" in u or "BSC" in u: return "BEP20"
        if "POLYGON" in u or "MATIC" in u: return "Polygon"
        if "ARBITRUM" in u: return "Arbitrum"
        if "OPTIMISM" in u: return "Optimism"
        if "SOL" in u: return "Solana"
        if "TON" in u: return "TON"
        return name.strip()

    async def _public_get(self, session: aiohttp.ClientSession, base: str, path: str, params: Dict) -> Dict:
        url = f"{base}{path}"
        async with session.get(
            url,
            params=params,
            headers={"Accept": "application/json", "User-Agent": "dw-monitor/1.0"},
            timeout=aiohttp.ClientTimeout(total=12),
        ) as r:
            r.raise_for_status()
            return await r.json()

    def _parse_payload(self, data: Dict, symbol: str) -> Dict:
        """
        Поддержка разных версий ответа KuCoin.
        Ищем массив записей в data (или self.data), далее item["chains"].
        Внутри chain-элементов важны поля:
          chainName, isDepositEnabled, isWithdrawEnabled, withdrawalMinFee, withdrawalMinSize
        """
        # v1: {"code":"200000","data":[{...}]}
        # v3: {"code":"200000","data":[{...}]}
        rows = []
        if isinstance(data, dict):
            rows = data.get("data") or data.get("result") or []

        nets: List[Dict] = []
        for item in rows:
            if (item.get("currency") or item.get("ccy") or "").upper() not in ("", symbol):
                # если у записи указана валюта, сверим
                if (item.get("currency") or "").upper() != symbol:
                    continue

            for ch in item.get("chains", []) or item.get("chainList", []) or []:
                name = self._norm_net(ch.get("chainName") or ch.get("chain") or "")
                dep = bool(ch.get("isDepositEnabled")) if "isDepositEnabled" in ch else bool(ch.get("canDeposit", False))
                wd  = bool(ch.get("isWithdrawEnabled")) if "isWithdrawEnabled" in ch else bool(ch.get("canWithdraw", False))
                fee = ch.get("withdrawalMinFee") or ch.get("withdrawFee") or ch.get("fee")
                min_amt = ch.get("withdrawalMinSize") or ch.get("withdrawMin") or ch.get("minWithdraw")
                nets.append({
                    "name": name or "All",
                    "deposit": "enabled" if dep else "disabled",
                    "withdraw": "enabled" if wd else "disabled",
                    "fee": fee,
                    "min": min_amt,
                })

        deposit_enabled  = any(n["deposit"]  == "enabled" for n in nets) if nets else False
        withdraw_enabled = any(n["withdraw"] == "enabled" for n in nets) if nets else False

        return {
            "deposit": "enabled" if deposit_enabled else "disabled",
            "withdraw": "enabled" if withdraw_enabled else "disabled",
            "networks": nets,
        }

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol = asset_input.upper()
        params = {"currency": symbol}

        last_err = None
        async with aiohttp.ClientSession() as session:
            for base in KUCOIN_BASES:
                for path in KUCOIN_PATHS:
                    try:
                        data = await self._public_get(session, base, path, params)
                        # ожидаем code == "200000"
                        if not isinstance(data, dict) or str(data.get("code")) != "200000":
                            last_err = data
                            continue

                        parsed = self._parse_payload(data, symbol)
                        nets = parsed.get("networks", [])
                        if network:
                            want = network.strip().upper()
                            nets = [n for n in nets if (n.get("name") or "").upper() == want]
                            parsed["networks"] = nets

                        return {
                            **parsed,
                            "source": {"type": "api", "url": f"{base}{path}?{urlencode(params)}"},
                        }
                    except Exception as e:
                        last_err = e
                        continue

        # если ничего не вышло — вернём безопасную заглушку
        return {
            "deposit": "disabled",
            "withdraw": "disabled",
            "networks": [],
            "source": {
                "type": "api",
                "url": f"{KUCOIN_BASES[0]}{KUCOIN_PATHS[0]}?{urlencode(params)}",
                "error": str(last_err),
            },
        }
