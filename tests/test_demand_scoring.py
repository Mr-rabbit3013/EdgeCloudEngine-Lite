# -*- coding: utf-8 -*-
"""Step1 需求评分：分段表与加权公式（对齐业务文档）。"""

from __future__ import annotations

import unittest

from wechat_channel_live.config import DEFAULT_DEMAND_SCORE_BANDS, DemandScoreConfig, parse_demand_score_config
from wechat_channel_live.demand_scoring import component_score, demand_score_breakdown
from wechat_channel_live.interfaces import LiveMetricsSnapshot


class DemandScoringDocTest(unittest.TestCase):
    def test_segment_bands_match_document_defaults(self) -> None:
        cases = [
            (0.0, 100.0),
            (0.5, 100.0),
            (0.51, 80.0),
            (0.8, 80.0),
            (0.81, 60.0),
            (1.0, 60.0),
            (1.01, 40.0),
            (1.2, 40.0),
            (1.21, 20.0),
            (3.0, 20.0),
        ]
        for ratio, expected in cases:
            score, _, _ = component_score(ratio * 1.0, 1.0, DEFAULT_DEMAND_SCORE_BANDS)
            self.assertEqual(score, expected, msg=f"ratio={ratio}")

    def test_demand_score_weighted_formula(self) -> None:
        cfg = DemandScoreConfig()
        metrics = LiveMetricsSnapshot(
            room_id="r1",
            avg_online_users=22.5,  # 50% of U_avg → 100
            comments_5m=0,
            likes_5m=0,
            comment_rate=0.0,  # → 100
            like_rate=0.0,  # → 100
        )
        bd = demand_score_breakdown(metrics, cfg)
        self.assertEqual(bd["score_comment"], 100.0)
        self.assertEqual(bd["score_like"], 100.0)
        self.assertEqual(bd["score_online"], 100.0)
        self.assertEqual(bd["demand_score"], 100.0)

    def test_at_reference_values_score_60(self) -> None:
        cfg = DemandScoreConfig()
        metrics = LiveMetricsSnapshot(
            room_id="r1",
            avg_online_users=45.0,
            comment_rate=0.003,
            like_rate=0.005,
        )
        bd = demand_score_breakdown(metrics, cfg)
        self.assertEqual(bd["score_comment"], 60.0)
        self.assertEqual(bd["score_like"], 60.0)
        self.assertEqual(bd["score_online"], 60.0)
        self.assertEqual(bd["demand_score"], 60.0)

    def test_parse_demand_score_from_json_shape(self) -> None:
        cfg = parse_demand_score_config(
            {
                "weight_comment": 0.5,
                "C_avg": 0.004,
                "score_bands": [
                    {"max_ratio": 0.5, "score": 100},
                    {"max_ratio": None, "score": 20},
                ],
            }
        )
        self.assertEqual(cfg.C_avg, 0.004)
        self.assertEqual(len(cfg.score_bands), 2)
        score, _, _ = component_score(0.3, 1.0, cfg.score_bands)
        self.assertEqual(score, 100.0)


if __name__ == "__main__":
    unittest.main()
