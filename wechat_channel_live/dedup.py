# -*- coding: utf-8 -*-
"""同直播间话术冷却、多账号近期禁发相同文案（进程内；多机请接 Redis）。"""

from __future__ import annotations

import random
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import DefaultDict, Dict, List, Tuple


@dataclass
class PhraseCooldownBook:
    same_phrase_room_cooldown_sec: float = 120.0
    cross_account_block_sec: float = 180.0
    _room_phrase_until: DefaultDict[str, Dict[str, float]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    _global_text_until: Dict[str, float] = field(default_factory=dict)

    def is_blocked(self, room_id: str, text: str, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        until_room = self._room_phrase_until[room_id].get(text)
        if until_room is not None and t < until_room:
            return True
        until_g = self._global_text_until.get(text)
        if until_g is not None and t < until_g:
            return True
        return False

    def mark_used(self, room_id: str, text: str, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        self._room_phrase_until[room_id][text] = t + self.same_phrase_room_cooldown_sec
        self._global_text_until[text] = t + self.cross_account_block_sec

    def pick_first_available(
        self,
        room_id: str,
        candidates: List[str],
        rng: random.Random | None = None,
    ) -> Tuple[str | None, List[str]]:
        usable = [c for c in candidates if not self.is_blocked(room_id, c)]
        if not usable:
            return None, candidates
        r = rng or random
        return r.choice(usable), usable
