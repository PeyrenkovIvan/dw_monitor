# adapters/bitmart.py  (public-only, no "All" fallback)
import aiohttp
from typing import Dict, Optional, List, Any
from .base import ExchangeAdapter


class BitmartAdapter(ExchangeAdapter):
    name = "bitmart"

    BASE = "https://api-cloud.bitmart.com"
    SPOT_ENDPOINT = "/spot/v1/currencies"       # основной (если вернет монету с supportChains)
    ACCT_ENDPOINT = "/account/v1/currencies"    # запасной (часто урезанный список)

    # ---------- helpers ----------
    @staticmethod
    def _norm_net(name: str) -> str:
        if not name: return "All"
        n = str(name).upper()
        if "TRC" in n: return "TRC20"
        if "BEP" in n or "BSC" in n: return "BEP20"
        if "ERC" in n or "ETH" in n: return "ERC20"
        if "ARBITRUM" in n: return "Arbitrum"
        if "OPTIMISM" in n: return "Optimism"
        if "POLYGON" in n or "MATIC" in n: return "Polygon"
        if "SOL" in n: return "Solana"
        if "TON" in n: return "TON"
        return n

    @staticmethod
    def _to_bool(v) -> bool:
        if isinstance(v, bool): return v
        if isinstance(v, (int, float)): return v == 1
        if isinstance(v, str):
            s = v.strip().lower()
            return s in ("1","true","enabled","enable","yes","on","open")
        return False

    @staticmethod
    def _to_float(v):
        if v in (None, ""): return None
        try: return float(v)
        except Exception: return None

    @staticmethod
    def _pick(obj: Dict[str, Any], *keys: str):
        for k in keys:
            if k in obj: return obj[k]
        return None

    @staticmethod
    def _asset_code(it: Dict[str, Any]) -> str:
        # у Bitmart код монеты бывает в currency/asset/symbol/id
        return str(BitmartAdapter._pick(it, "currency", "asset", "symbol", "id") or "")

    # ---------- http ----------
    async def _get_json(self, endpoint: str, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.BASE}{endpoint}"
        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(
            timeout=timeout,
            headers={"Accept": "application/json", "User-Agent": "dw-monitor/1.0"}
        ) as session:
            async with session.get(url, params=params) as r:
                text = await r.text()
                try:
                    js = await r.json()
                except Exception:
                    js = {"__parse_error__": True}
                js["__status__"] = r.status
                js["__url__"] = str(r.url)
                js["__raw_snippet__"] = (text[:1000] if text else None)
                return js

    # ---------- parsing (SPOT) ----------
    def _spot_find_currency(self, data: Dict[str, Any], symbol_up: str) -> Optional[Dict[str, Any]]:
        if data.get("__status__") != 200:
            return None
        ok = (str(data.get("message","")).upper() == "OK") or (data.get("code") in (0,"0",1000,"1000"))
        if not ok:
            return None
        cur = data.get("data", {}).get("currencies")
        if not isinstance(cur, list):
            return None
        for it in cur:
            if not isinstance(it, dict):
                continue
            if self._asset_code(it).upper() == symbol_up:
                return it
        return None

    def _spot_parse_networks(self, node: Dict[str, Any]) -> List[Dict[str, Any]]:
        nets: List[Dict[str, Any]] = []
        chains = node.get("supportChains") or node.get("support_chains") or []
        if not isinstance(chains, list) or not chains:
            return nets  # важно: НЕТ фолбэка "All"
        for ch in chains:
            if not isinstance(ch, dict): continue
            chain_name = self._pick(ch, "chain", "network", "name", "chainName", "symbol") or ""
            deposit_en = self._to_bool(self._pick(ch, "deposit_enabled", "depositEnable", "deposit"))
            withdraw_en = self._to_bool(self._pick(ch, "withdraw_enabled", "withdrawEnable", "withdraw"))
            fee = self._to_float(self._pick(ch, "withdraw_fee", "withdraw_fee_estimate", "withdraw_minfee", "fee"))
            min_dep = self._to_float(self._pick(ch, "min_deposit", "deposit_min_amount", "recharge_minsize", "minDeposit"))
            nets.append({
                "name": self._norm_net(chain_name),
                "deposit": "enabled" if deposit_en else "disabled",
                "withdraw": "enabled" if withdraw_en else "disabled",
                "fee": fee,
                "min": min_dep,
            })
        return nets

    # ---------- parsing (ACCOUNT fallback) ----------
    def _acct_rows(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        raw = data.get("data")
        if isinstance(raw, dict) and isinstance(raw.get("currencies"), list):
            return [x for x in raw["currencies"] if isinstance(x, dict)]
        if isinstance(raw, list):
            return [x for x in raw if isinstance(x, dict)]
        return []

    def _acct_parse_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        chain_name = self._pick(row, "network", "chain", "name", "chainName", "symbol") or ""
        deposit_en = self._to_bool(self._pick(row, "deposit_enabled", "depositEnable", "deposit"))
        withdraw_en = self._to_bool(self._pick(row, "withdraw_enabled", "withdrawEnable", "withdraw"))
        fee = self._to_float(self._pick(row, "withdraw_fee", "withdrawFee", "withdraw_minfee", "withdraw_fee_estimate", "fee"))
        min_dep = self._to_float(self._pick(row, "deposit_min_amount", "recharge_minsize", "min_deposit", "minDeposit"))
        return {
            "name": self._norm_net(chain_name),
            "deposit": "enabled" if deposit_en else "disabled",
            "withdraw": "enabled" if withdraw_en else "disabled",
            "fee": fee,
            "min": min_dep,
        }

    # ---------- public ----------
    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol_up = (asset_input or "").upper().strip()

        # 1) SPOT
        spot = await self._get_json(self.SPOT_ENDPOINT, {})
        url = (spot or {}).get("__url__") or f"{self.BASE}{self.SPOT_ENDPOINT}"

        # если SPOT нашёл монету — берём сети из supportChains (если их нет, считаем, что данных нет)
        node = None
        nets: List[Dict[str, Any]] = []
        if isinstance(spot, dict):
            node = self._spot_find_currency(spot, symbol_up)
            if node:
                nets = self._spot_parse_networks(node)

        # 2) ACCOUNT fallback: иногда он отдаёт плоские «строки-сети» для монеты
        if not nets:
            acct = await self._get_json(self.ACCT_ENDPOINT, {})
            url2 = (acct or {}).get("__url__") or f"{self.BASE}{self.ACCT_ENDPOINT}"
            rows = self._acct_rows(acct)
            rows = [r for r in rows if (str(self._asset_code(r)).upper() == symbol_up)]
            if rows:
                nets = [self._acct_parse_row(r) for r in rows]
                url = url2  # используем последний URL-источник

        # 3) если по двум публичным путям сетей нет — считаем, что монеты нет / данных нет
        if not nets:
            return {
                "deposit": "disabled",
                "withdraw": "disabled",
                "networks": [],
                "source": {
                    "type": "api",
                    "url": url,
                    "error": "asset not found",
                    "debug": {
                        "spot_url": (spot or {}).get("__url__") if isinstance(spot, dict) else None,
                        "spot_http": (spot or {}).get("__status__") if isinstance(spot, dict) else None,
                        "spot_snippet": (spot or {}).get("__raw_snippet__") if isinstance(spot, dict) else None,
                        "acct_url": (acct or {}).get("__url__") if isinstance(locals().get("acct"), dict) else None,
                        "acct_http": (acct or {}).get("__status__") if isinstance(locals().get("acct"), dict) else None,
                        "acct_snippet": (acct or {}).get("__raw_snippet__") if isinstance(locals().get("acct"), dict) else None,
                    },
                },
            }

        # фильтр по конкретной сети
        if network:
            want = network.strip().upper()
            nets = [n for n in nets if (n.get("name") or "").upper() == want]

        dep_any = any(n["deposit"] == "enabled" for n in nets)
        wd_any = any(n["withdraw"] == "enabled" for n in nets)

        return {
            "deposit": "enabled" if dep_any else "disabled",
            "withdraw": "enabled" if wd_any else "disabled",
            "networks": nets,
            "source": {"type": "api", "url": url},
        }
