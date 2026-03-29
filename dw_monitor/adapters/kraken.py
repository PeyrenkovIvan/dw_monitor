# adapters/kraken.py
import aiohttp
import base64
import hashlib
import hmac
import time
from typing import Dict, Optional, List
from urllib.parse import urlencode

from .base import ExchangeAdapter


class KrakenAdapter(ExchangeAdapter):
    """
    Требуются ключи в self.secrets:
      {"api_key": "...", "api_secret": "..."}
    Используем приватные методы:
      /0/private/DepositMethods
      /0/private/WithdrawMethods
    """
    name = "kraken"

    BASE = "https://api.kraken.com"
    DEP_PATH = "/0/private/DepositMethods"
    WD_PATH  = "/0/private/WithdrawMethods"

    # простая нормализация "сетей" по названию метода Kraken
    @staticmethod
    def _norm_net(name: str) -> str:
        if not name:
            return "All"
        u = name.upper()
        if "TRC" in u or "TRON" in u: return "TRC20"
        if "ERC" in u or "ETH" in u:  return "ERC20"
        if "BEP" in u or "BSC" in u:  return "BEP20"
        if "ARBITRUM" in u:           return "Arbitrum"
        if "OPTIMISM" in u:           return "Optimism"
        if "POLYGON" in u or "MATIC" in u: return "Polygon"
        if "SOL" in u:                return "Solana"
        if "OMNI" in u:               return "OMNI"
        return name.strip()

    @staticmethod
    def _kraken_asset(symbol: str) -> str:
        """
        Kraken использует свои коды (часто те же, но без сети).
        Для USDT, BTC, ETH и т.п. дополнительных маппингов обычно не нужно.
        Оставим прямой аппер-кейс (при необходимости легко расширим).
        """
        return symbol.upper()

    def _sign(self, path: str, data: Dict[str, str], api_secret_b64: str) -> str:
        """
        Kraken API-Sign:
        - secret (base64) -> bytes
        - sha256(nonce + postdata) -> digest
        - HMAC-SHA512( path + sha256_digest ) with secret
        - base64-encode
        """
        secret = base64.b64decode(api_secret_b64)
        nonce = data["nonce"]
        postdata = urlencode(data)
        # sha256(nonce + postdata)
        sha_data = (nonce + postdata).encode()
        sha_digest = hashlib.sha256(sha_data).digest()
        # hmac over path + sha_digest
        msg = (path.encode() + sha_digest)
        mac = hmac.new(secret, msg, hashlib.sha512)
        sig = base64.b64encode(mac.digest()).decode()
        return sig

    async def _private_post(self, session: aiohttp.ClientSession, path: str, payload: Dict[str, str]) -> Dict:
        api_key = (self.secrets or {}).get("api_key")
        api_secret = (self.secrets or {}).get("api_secret")
        if not api_key or not api_secret:
            raise RuntimeError("Kraken credentials are missing in secrets.json")

        url = f"{self.BASE}{path}"
        headers = {
            "API-Key": api_key,
            "API-Sign": self._sign(path, payload, api_secret),
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "dw-monitor/1.0",
        }
        async with session.post(url, data=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=12)) as r:
            r.raise_for_status()
            return await r.json()

    async def _get_methods(self, session: aiohttp.ClientSession, path: str, asset: str) -> List[Dict]:
        payload = {
            "nonce": str(int(time.time() * 1000)),
            "asset": asset,
        }
        data = await self._private_post(session, path, payload)
        # ожидаем {"error": [], "result": [ { "method": "...", "limit": "...", "fee": "...", ... } ]}
        if isinstance(data, dict) and not data.get("error"):
            res = data.get("result") or []
            if isinstance(res, list):
                return res
        return []

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        asset = self._kraken_asset(asset_input)
        url_dep = f"{self.BASE}{self.DEP_PATH}"
        url_wd  = f"{self.BASE}{self.WD_PATH}"

        last_err = None
        async with aiohttp.ClientSession() as session:
            try:
                dep_methods = await self._get_methods(session, self.DEP_PATH, asset)
            except Exception as e:
                dep_methods = []
                last_err = f"deposit: {e}"

            try:
                wd_methods = await self._get_methods(session, self.WD_PATH, asset)
            except Exception as e:
                wd_methods = []
                last_err = (last_err or "") + f" | withdraw: {e}"

        # склеиваем методы как «сети»
        nets = []
        seen = set()

        for m in dep_methods:
            name = self._norm_net(m.get("method") or "")
            seen.add(name)
            nets.append({
                "name": name,
                "deposit": "enabled",
                "withdraw": "disabled",  # обновим ниже если есть и в wd
                "fee": m.get("fee"),
                "min": m.get("limit"),  # у Kraken может быть limit вместо min, используем как подсказку
            })

        for m in wd_methods:
            name = self._norm_net(m.get("method") or "")
            # если сеть уже добавлена из deposit — пометим withdraw тоже enabled
            found = next((n for n in nets if (n.get("name") or "") == name), None)
            if found:
                found["withdraw"] = "enabled"
                if not found.get("fee"): found["fee"] = m.get("fee")
                if not found.get("min"): found["min"] = m.get("limit")
            else:
                nets.append({
                    "name": name,
                    "deposit": "disabled",
                    "withdraw": "enabled",
                    "fee": m.get("fee"),
                    "min": m.get("limit"),
                })
            seen.add(name)

        # фильтр по сети, если попросили
        if network:
            want = network.strip().upper()
            nets = [n for n in nets if (n.get("name") or "").upper() == want]

        dep_any = any(n["deposit"] == "enabled" for n in nets)
        wd_any  = any(n["withdraw"] == "enabled" for n in nets)

        # если совсем пусто — вернём причину из last_err
        if not nets and last_err:
            return {
                "deposit": "disabled",
                "withdraw": "disabled",
                "networks": [],
                "source": {"type": "api", "url": f"{url_dep} & {url_wd}", "error": last_err},
            }

        return {
            "deposit": "enabled" if dep_any else "disabled",
            "withdraw": "enabled" if wd_any else "disabled",
            "networks": nets,
            "source": {"type": "api", "url": f"{url_dep} ; {url_wd}"},
        }
