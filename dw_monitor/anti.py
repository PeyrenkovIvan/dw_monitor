import time
import hashlib
from dataclasses import dataclass
from typing import Dict, Tuple

@dataclass
class AntiConfig:
    confirm_reads: int = 2
    cooldown_sec: int = 1200  # 20 минут

class AntiSpam:
    """
    Хранит в памяти счётчики подтверждений и cooldown для каждого track_id+event_hash.
    Для простоты — in-memory. На рестарте счётчики обнулятся (это ок для MVP).
    """
    def __init__(self, cfg: AntiConfig):
        self.cfg = cfg
        self._confirm: Dict[Tuple[int, str], int] = {}
        self._cooldown_until: Dict[Tuple[int, str], float] = {}

    @staticmethod
    def _hash_event(snapshot: dict) -> str:
        # хеш по ключевым полям (сжимает структуру до сигнатуры события)
        m = hashlib.sha256()
        m.update(str(snapshot.get("deposit")).encode())
        m.update(str(snapshot.get("withdraw")).encode())
        for n in snapshot.get("networks", []):
            m.update((str(n.get("name")) + str(n.get("deposit")) + str(n.get("withdraw"))).encode())
        return m.hexdigest()[:16]

    def should_alert(self, track_id: int, new_snapshot: dict, last_snapshot: dict | None) -> bool:
        """
        Возвращает True, если:
          - прошло достаточное число подтверждений (confirm_reads), и
          - не действует cooldown по этому событию.
        """
        event_hash = self._hash_event(new_snapshot)
        key = (track_id, event_hash)
        now = time.time()

        # cooldown проверка
        cd_until = self._cooldown_until.get(key)
        if cd_until and now < cd_until:
            return False

        # если нет сравнить с last_snapshot, но confirm-логика одинаковая — считаем подтверждения
        cnt = self._confirm.get(key, 0) + 1
        self._confirm[key] = cnt

        if cnt >= self.cfg.confirm_reads:
            # сбрасываем счётчик и ставим cooldown
            self._confirm[key] = 0
            self._cooldown_until[key] = now + self.cfg.cooldown_sec
            return True
        return False

    def reset_for_track(self, track_id: int):
        # утилита: сбросить накопленные подтверждения/кулдауны для трека
        to_del = [k for k in self._confirm if k[0] == track_id]
        for k in to_del:
            self._confirm.pop(k, None)
        to_del = [k for k in self._cooldown_until if k[0] == track_id]
        for k in to_del:
            self._cooldown_until.pop(k, None)
