# adapters/htx.py
import aiohttp
from typing import Dict, Optional, List

from .base import ExchangeAdapter


class HTXAdapter(ExchangeAdapter):
    """
    HTX (ex-Huobi) — публичные reference endpoints.
    Перебираем несколько доменов/путей и запоминаем первый рабочий.
    """
    name = "htx"

    CANDIDATES = [
        # Huobi legacy
        ("https://api.huobi.pro", "/v2/reference/currencies"),
        ("https://api.huobi.pro", "/v2/reference/currency"),
        # HTX rebrand
        ("https://api.htx.com", "/v2/reference/currencies"),
        ("https://api.htx.com", "/v2/reference/currency"),
    ]

    _working: Optional[tuple] = None  # (base, path)

    @staticmethod
    def _norm_net(name: str) -> str:
        if not name:
            return "All"
        u = name.strip().upper()
        if "TRC20" in u or "TRON" in u: return "TRC20"
        if "ERC20" in u or "ETH" in u:  return "ERC20"
        if "BEP20" in u or "BSC" in u:  return "BEP20"
        if "ARBITRUM" in u:             return "Arbitrum"
        if "OPTIMISM" in u:             return "Optimism"
        if "POLYGON" in u or "MATIC" in u: return "Polygon"
        if "SOL" in u:                  return "Solana"
        if "TON" in u:                  return "TON"
        return name.strip()

    async def _get(self, session: aiohttp.ClientSession, base: str, path: str) -> Dict:
        url = f"{base}{path}"
        async with session.get(
            url,
            headers={"Accept": "application/json", "User-Agent": "dw-monitor/1.0"},
            timeout=aiohttp.ClientTimeout(total=12),
        ) as r:
            r.raise_for_status()
            return await r.json()

    @staticmethod
    def _parse_any(payload: Dict, symbol: str) -> Optional[Dict]:
        """
        Huobi/HTX возвращает:
        {
          "code": 200, "data": [
            {"currency":"usdt","chains":[
              {"chain":"omni","numOfConfirmations":...,"depositStatus":"allowed","withdrawStatus":"allowed",
               "transactFeeWithdraw":"1","minWithdrawAmt":"10"}
            ]}
          ]
        }
        Бывают варианты с code=0 / "ok" / "success".
        """
        if not isinstance(payload, dict):
            return None
        code = payload.get("code") or payload.get("status") or payload.get("success")
        if str(code) not in ("200", "0", "ok", "OK", "success", "True", "true"):
            # некоторые стеки кладут данные в "data" даже при нестандартном "code"
            if "data" not in payload:
                return None

        data = payload.get("data") or []
        if not isinstance(data, list):
            return None

        coin = next((c for c in data if (c.get("currency") or "").upper() == symbol.upper()), None)
        if not coin:
            return None

        nets: List[Dict] = []
        for ch in coin.get("chains", []):
            c_name = ch.get("chain") or ch.get("displayName") or ""
            dep_raw = ch.get("depositStatus") or ch.get("deposit-enabled") or ch.get("depositEnabled")
            wd_raw  = ch.get("withdrawStatus") or ch.get("withdraw-enabled") or ch.get("withdrawEnabled")
            # возможные значения: "allowed"/"prohibited"/bool/"true"/"1"
            dep = str(dep_raw).lower() in ("allowed", "true", "1", "enabled")
            wd  = str(wd_raw).lower()  in ("allowed", "true", "1", "enabled")
            fee = ch.get("transactFeeWithdraw") or ch.get("withdrawFee") or ch.get("fee")
            min_amt = ch.get("minWithdrawAmt") or ch.get("withdrawMin") or ch.get("min")
            nets.append({
                "name": HTXAdapter._norm_net(c_name),
                "deposit": "enabled" if dep else "disabled",
                "withdraw": "enabled" if wd else "disabled",
                "fee": fee,
                "min": min_amt,
            })

        dep_any = any(n["deposit"] == "enabled" for n in nets)
        wd_any  = any(n["withdraw"] == "enabled" for n in nets)

        return {
            "deposit": "enabled" if dep_any else "disabled",
            "withdraw": "enabled" if wd_any else "disabled",
            "networks": nets,
        }

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol = asset_input.upper()

        last_err = None
        async with aiohttp.ClientSession() as session:
            # если ранее нашли рабочий — пробуем его первым
            if self._working:
                base, path = self._working
                try:
                    data = await self._get(session, base, path)
                    parsed = self._parse_any(data, symbol)
                    if parsed:
                        nets = parsed.get("networks", [])
                        if network:
                            want = network.strip().upper()
                            nets = [n for n in nets if (n.get("name") or "").upper() == want]
                            parsed["networks"] = nets
                        return {**parsed, "source": {"type": "api", "url": f"{base}{path}"}}
                except Exception as e:
                    last_err = f"cached endpoint failed: {e}"
                    self._working = None

            # полный перебор
            for base, path in self.CANDIDATES:
                try:
                    data = await self._get(session, base, path)
                    parsed = self._parse_any(data, symbol)
                    if parsed:
                        self._working = (base, path)
                        nets = parsed.get("networks", [])
                        if network:
                            want = network.strip().upper()
                            nets = [n for n in nets if (n.get("name") or "").upper() == want]
                            parsed["networks"] = nets
                        return {**parsed, "source": {"type": "api", "url": f"{base}{path}", "note": "autodetected"}}
                except Exception as e:
                    last_err = str(e)
                    continue

        # фоллбек
        show = f"{self.CANDIDATES[0][0]}{self.CANDIDATES[0][1]}"
        return {
            "deposit": "disabled",
            "withdraw": "disabled",
            "networks": [],
            "source": {"type": "api", "url": show, "error": last_err},
        }
