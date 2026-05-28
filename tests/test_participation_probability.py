# -*- coding: utf-8 -*-
"""Step3 调度策略：需求评分 → 目标账号数 + 参与概率 P。"""

from __future__ import annotations

import unittest

from wechat_channel_live.config import (
    SchedulingStrategyConfig,
    resolve_scheduling_strategy,
)
from wechat_channel_live.participation_probability import participation_probability_from_demand
from wechat_channel_live.triggers import roll_participate, roll_rpa_execution


class SchedulingStrategyTest(unittest.TestCase):
    M = 2

    def test_document_tiers_probability_and_target(self) -> None:
        cfg = SchedulingStrategyConfig()
        cases = [
            (100.0, 2, 0.70, "≥80"),
            (80.0, 2, 0.70, "≥80"),
            (79.0, 2, 0.55, "60–79"),
            (60.0, 2, 0.55, "60–79"),
            (59.0, 1, 0.40, "40–59"),
            (40.0, 1, 0.40, "40–59"),
            (39.0, 1, 0.15, "20–39"),
            (20.0, 1, 0.15, "20–39"),
            (19.0, 0, 0.00, "<20"),
            (0.0, 0, 0.00, "<20"),
        ]
        for demand, target, prob, band in cases:
            t, p, label = resolve_scheduling_strategy(demand, self.M, cfg)
            self.assertEqual(t, target, msg=f"demand={demand} target")
            self.assertAlmostEqual(p, prob, places=6, msg=f"demand={demand} prob")
            self.assertEqual(label, band, msg=f"demand={demand} band")

    def test_participation_helper_matches_strategy(self) -> None:
        self.assertAlmostEqual(
            participation_probability_from_demand(100.0, max_accounts_per_room=self.M),
            0.70,
        )

    def test_roll_uses_preconfigured_p(self) -> None:
        class FixedRandom:
            def random(self) -> float:
                return 0.5

        self.assertTrue(roll_participate(0.0, participation_prob=0.6, rng=FixedRandom()))
        self.assertFalse(roll_participate(0.0, participation_prob=0.4, rng=FixedRandom()))

    def test_roll_rpa_execution_uses_step3_p(self) -> None:
        class FixedRandom:
            def random(self) -> float:
                return 0.5

        hit = roll_rpa_execution(
            account_id="acc_1",
            room_id="room_1",
            participation_prob=0.8,
            rng=FixedRandom(),
        )
        self.assertTrue(hit.execute_rpa)
        self.assertAlmostEqual(hit.roll, 0.5)

        miss = roll_rpa_execution(
            account_id="acc_1",
            room_id="room_1",
            participation_prob=0.4,
            rng=FixedRandom(),
        )
        self.assertFalse(miss.execute_rpa)


if __name__ == "__main__":
    unittest.main()
