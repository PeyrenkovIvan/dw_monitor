# adapters/lbank.py
import aiohttp
from typing import Dict, Optional, List, Any

from .base import ExchangeAdapter


class LBankAdapter(ExchangeAdapter):
    """
    LBank (lbkex) — публичный эндпоинт статусов депозитов/выводов.
      URL: GET https://api.lbkex.com/v2/assetConfigs.do?assetCode=ASSET&showAll=1
      Успех: {"result": true, "data": [ {...}, ... ]}
      Пример полей в data-элементе:
        {
          "assetCode": "usdt",
          "chainName": "bep20(bsc)",
          "canDeposit": true,
          "canDraw": true,
          "canStationDraw": true,
          "hasMemo": false,
          "assetFee": [
             {"type":1,"feeCode":"usdt","scale":4,"minAmt":"10","feeAmt":"0","feeRate":"0",
              "stationFeeAmt":"0","stationScale":4,"stationMinAmt":"0.0001"}
          ],
          ...
        }
    Возвращаем стандартный формат твоего бота.
    """
    name = "lbank"

    BASE_URL = "https://api.lbkex.com"
    ENDPOINT = "/v2/assetConfigs.do"

    # ---------- helpers ----------
    @staticmethod
    def _norm_net(name: str) -> str:
        if not name:
            return "All"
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
            return s in ("1", "true", "enabled", "enable", "yes", "on", "open")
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

    # ---------- http ----------
    async def _get_json(self, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.BASE_URL}{self.ENDPOINT}"
        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(
            timeout=timeout,
            headers={
                "Accept": "application/json",
                "User-Agent": "dw-monitor/1.0",
            }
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

    # ---------- parse ----------
    def _extract_nodes(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Возвращает список узлов по монете:
          {"assetCode": "USDT", "rows": [ element_dict, ... ]}
        На практике API сразу отдаёт список elements (по сетям) для одной монеты.
        """
        nodes: List[Dict[str, Any]] = []
        if not isinstance(data, dict) or not data.get("result"):
            return nodes
        arr = data.get("data") or []
        if not isinstance(arr, list):
            return nodes
        # Группируем по assetCode (на будущее), обычно это одна монета
        by_asset: Dict[str, List[Dict[str, Any]]] = {}
        for it in arr:
            if not isinstance(it, dict): continue
            code = str(self._pick(it, "assetCode", "ccy", "currency", "asset") or "").upper()
            if not code: continue
            by_asset.setdefault(code, []).append(it)
        for ccy, rows in by_asset.items():
            nodes.append({"assetCode": ccy, "rows": rows})
        return nodes

    def _parse_network_entry(self, it: Dict[str, Any]) -> Dict[str, Any]:
        chain_name = self._pick(it, "chainName", "chain", "network", "name", "symbol") or ""
        dep = self._pick(it, "canDeposit", "depositEnable", "deposit", "openDeposit")
        wdr = self._pick(it, "canDraw", "canStationDraw", "withdrawEnable", "withdraw", "openWithdraw")
        # Комиссии/минималки лежат в assetFee[0] (если есть)
        fee_info = None
        fees = it.get("assetFee")
        if isinstance(fees, list) and fees:
            fee_info = fees[0] if isinstance(fees[0], dict) else None
        fee = self._to_float(self._pick(it, "withdrawFee", "fee", "withdraw_fee") or (fee_info or {}).get("feeAmt"))
        min_dep = self._to_float(
            self._pick(it, "minDeposit", "minDepositAmount", "min_deposit", "minAmt") or
            (fee_info or {}).get("stationMinAmt")
        )

        return {
            "name": self._norm_net(chain_name),
            "deposit": "enabled" if self._to_bool(dep) else "disabled",
            "withdraw": "enabled" if self._to_bool(wdr) else "disabled",
            "fee": fee,
            "min": min_dep,
        }

    # ---------- public ----------
    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol_up = (asset_input or "").upper().strip()

        # Обязательно showAll=1 — иначе не возвращает все сети (в тесте это чинило кейс)
        data = await self._get_json({"assetCode": symbol_up, "showAll": "1"})
        url = (data or {}).get("__url__") or f"{self.BASE_URL}{self.ENDPOINT}?assetCode={symbol_up}&showAll=1"

        if not isinstance(data, dict) or data.get("__status__") != 200 or not data.get("result"):
            return {
                "deposit": "disabled",
                "withdraw": "disabled",
                "networks": [],
                "source": {"type": "api", "url": url, "error": f"http {data.get('__status__') if isinstance(data, dict) else 'unknown'} / result!=true",
                           "debug": data.get("__raw_snippet__") if isinstance(data, dict) else None},
            }

        nodes = self._extract_nodes(data)
        pick = None
        for n in nodes:
            if (n.get("assetCode") or "").upper() == symbol_up:
                pick = n
                break

        if not pick:
            return {
                "deposit": "disabled",
                "withdraw": "disabled",
                "networks": [],
                "source": {"type": "api", "url": url, "error": "asset not found", "debug": data.get("__raw_snippet__")},
            }

        rows = pick.get("rows") or []
        nets: List[Dict[str, Any]] = [self._parse_network_entry(it) for it in rows if isinstance(it, dict)]

        # фильтр по сети, если указан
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
