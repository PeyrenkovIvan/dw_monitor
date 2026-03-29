# adapters/bybit.py
import aiohttp
import hmac
import hashlib
from typing import Dict, Optional, List
from urllib.parse import urlencode

from .base import ExchangeAdapter

BYBIT_BASES = [
    "https://api.bybit.com",
    "https://api.bytick.com",
]

RECV_WINDOW = "60000"  # 20s окно


def _sign_v5(secret: str, ts: str, api_key: str, recv_window: str, query_str: str) -> str:
    payload = f"{ts}{api_key}{recv_window}{query_str}"
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


class BybitAdapter(ExchangeAdapter):
    name = "bybit"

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
        if "SOL" in u: return "Solana"
        if "TON" in u: return "TON"
        return name.strip()

    async def _server_ms(self, session: aiohttp.ClientSession, base: str) -> int:
        """
        Возвращает время сервера строго в миллисекундах (13 знаков).
        Bybit может отдавать timeSecond/timeNano/timeMillis — нормализуем.
        """
        try:
            async with session.get(f"{base}/v5/public/time", timeout=aiohttp.ClientTimeout(total=8)) as r:
                r.raise_for_status()
                data = await r.json()
                res = data.get("result") or {}
                if "timeMillis" in res:
                    ms = int(str(res["timeMillis"]))
                elif "timeNano" in res:
                    ms = int(int(str(res["timeNano"])) // 1_000_000)
                elif "timeSecond" in res:
                    ms = int(str(res["timeSecond"])) * 1000
                else:
                    raise ValueError("no server time fields")
                # приводим к РОВНО 13 знакам в миллисекундах
                s = str(ms)
                if len(s) > 13:
                    s = s[:13]           # отрезаем лишние нано/микро
                elif len(s) < 13:
                    s = s.ljust(13, "0") # добиваем до ms
                return int(s)
        except Exception:
            # fallback на локальные ms
            import time as _t
            return int(_t.time() * 1000)

    async def _authed_get(self, session: aiohttp.ClientSession, base: str, path: str, params: Dict) -> Dict:
        api_key = (self.secrets or {}).get("api_key")
        api_secret = (self.secrets or {}).get("api_secret")
        if not api_key or not api_secret:
            raise RuntimeError("Bybit credentials are missing in secrets.json")

        query_str = urlencode(sorted(params.items()))  # теперь тут и coin=, и recvWindow=
        ts_ms = await self._server_ms(session, base)
        ts = str(ts_ms)
        sign = _sign_v5(api_secret, ts, api_key, RECV_WINDOW, query_str)
        headers = {
            "X-BAPI-API-KEY": api_key,
            "X-BAPI-SIGN": sign,
            "X-BAPI-TIMESTAMP": ts,
            "X-BAPI-RECV-WINDOW": RECV_WINDOW,
            "X-BAPI-SIGN-TYPE": "2",
            "Accept": "application/json",
            "User-Agent": "dw-monitor/1.0 (+https://t.me/)",
        }

        url = f"{base}{path}"
        async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=12)) as r:
            r.raise_for_status()
            return await r.json()

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol = asset_input.upper()
        path = "/v5/asset/coin/query-info"
        params = {"coin": symbol, "recvWindow": RECV_WINDOW}
        last_err = None
        async with aiohttp.ClientSession() as session:
            for base in BYBIT_BASES:
                try:
                    data = await self._authed_get(session, base, path, params)
                    ret_code = data.get("retCode", data.get("ret_code", -1))
                    if ret_code != 0:
                        last_err = data
                        continue

                    result = data.get("result") or {}
                    rows = result.get("rows") or result.get("list") or []

                    nets: List[Dict] = []
                    for row in rows:
                        if (row.get("coin") or "").upper() != symbol:
                            continue
                        for ch in row.get("chains", []):
                            name = self._norm_net(ch.get("chainType") or ch.get("chain") or "")
                            dep = str(ch.get("rechargeable", "")).strip() in ("1", "true", "True")
                            wd  = str(ch.get("withdrawable", "")).strip() in ("1", "true", "True")
                            fee = ch.get("withdrawFee") or ch.get("withdraw_fee")
                            min_amt = ch.get("withdrawMin") or ch.get("withdraw_min")
                            nets.append({
                                "name": name,
                                "deposit": "enabled" if dep else "disabled",
                                "withdraw": "enabled" if wd else "disabled",
                                "fee": fee,
                                "min": min_amt,
                            })

                    if network:
                        n_up = network.strip().upper()
                        nets = [n for n in nets if (n.get("name") or "").upper() == n_up]

                    dep_any = any(n["deposit"] == "enabled" for n in nets) if nets else False
                    wd_any  = any(n["withdraw"] == "enabled" for n in nets) if nets else False

                    return {
                        "deposit": "enabled" if dep_any else "disabled",
                        "withdraw": "enabled" if wd_any else "disabled",
                        "networks": nets,
                        "source": {"type": "api", "url": f"{base}{path}?{urlencode(params)}"},
                    }
                except Exception as e:
                    last_err = e
                    continue

        return {
            "deposit": "disabled",
            "withdraw": "disabled",
            "networks": [],
            "source": {"type": "api", "url": f"{BYBIT_BASES[0]}{path}?{urlencode(params)}", "error": str(last_err)},
        }
