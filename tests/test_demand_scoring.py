# -*- coding: utf-8 -*-
"""Step1 需求评分：分段表与加权公式（对齐业务文档）。"""

from __future__ import annotations

import unittest

from wechat_channel_live.config import (
    DEFAULT_COMMENT_SCORE_BANDS,
    DEFAULT_LIKE_SCORE_BANDS,
    DEFAULT_ONLINE_SCORE_BANDS,
    DemandScoreConfig,
    parse_demand_score_config,
)
from wechat_channel_live.collector_auto_live_redis import metrics_payload_to_snapshot
from wechat_channel_live.demand_scoring import (
    comment_user_rate_score,
    demand_score_breakdown,
    like_user_rate_score,
    online_watch_uv_score,
)
from wechat_channel_live.interfaces import LiveMetricsSnapshot


class DemandScoringDocTest(unittest.TestCase):
    def test_demand_score_weighted_formula(self) -> None:
        cfg = DemandScoreConfig()
        metrics = LiveMetricsSnapshot(
            room_id="r1",
            avg_online_users=1.0,
            comment_user_rate=0.0,
            like_user_rate=0.0,
        )
        bd = demand_score_breakdown(metrics, cfg)
        self.assertEqual(bd["score_comment"], 100.0)
        self.assertEqual(bd["score_like"], 100.0)
        self.assertEqual(bd["score_online"], 100.0)
        self.assertEqual(bd["demand_score"], 100.0)

    def test_comment_user_rate_bands(self) -> None:
        c = 0.001
        cases = [
            (0.0, 100.0),
            (0.0003, 80.0),
            (0.0005, 80.0),
            (0.0006, 50.0),
            (0.001, 50.0),
            (0.0015, 20.0),
            (0.002, 20.0),
            (0.003, 0.0),
        ]
        for rate, expected in cases:
            score, _, _ = comment_user_rate_score(rate, c, DEFAULT_COMMENT_SCORE_BANDS)
            self.assertEqual(score, expected, msg=f"comment_user_rate={rate}")

    def test_like_user_rate_bands(self) -> None:
        l = 0.001
        cases = [
            (0.0, 100.0),
            (0.0003, 80.0),
            (0.0005, 80.0),
            (0.0006, 50.0),
            (0.001, 50.0),
            (0.0015, 20.0),
            (0.002, 20.0),
            (0.003, 0.0),
        ]
        for rate, expected in cases:
            score, _, _ = like_user_rate_score(rate, l, DEFAULT_LIKE_SCORE_BANDS)
            self.assertEqual(score, expected, msg=f"like_user_rate={rate}")

    def test_online_watch_uv_bands(self) -> None:
        u = 5.0
        cases = [
            (0.0, 100.0),
            (1.4, 100.0),
            (1.5, 70.0),
            (3.4, 70.0),
            (3.5, 35.0),
            (6.4, 35.0),
            (6.5, 10.0),
            (9.9, 10.0),
            (10.0, 0.0),
            (100.0, 0.0),
        ]
        for uv, expected in cases:
            score, _, _ = online_watch_uv_score(uv, u, DEFAULT_ONLINE_SCORE_BANDS)
            self.assertEqual(score, expected, msg=f"onlineWatchUv={uv}")

    def test_metrics_payload_reads_percentages(self) -> None:
        payload = {
            "data": {
                "metrics": {"onlineWatchUv": "3", "cumulativeCommentPv": "1"},
                "percentages": {
                    "comment_user_rate": 0.0004,
                    "like_user_rate": 0.0,
                },
            }
        }
        snap, _ = metrics_payload_to_snapshot("live1", payload)
        self.assertEqual(snap.avg_online_users, 3.0)
        self.assertAlmostEqual(snap.comment_user_rate, 0.0004)
        self.assertAlmostEqual(snap.like_user_rate, 0.0)
        bd = demand_score_breakdown(snap, DemandScoreConfig())
        self.assertEqual(bd["score_comment"], 80.0)
        self.assertEqual(bd["score_like"], 100.0)

    def test_comment_score_bands_from_config(self) -> None:
        cfg = parse_demand_score_config(
            {
                "C_avg": 0.01,
                "comment_score_bands": [
                    {"max_c_avg_ratio": 1.0, "score": 90},
                    {"max_c_avg_ratio": None, "score": 5},
                ],
            }
        )
        bd = demand_score_breakdown(
            LiveMetricsSnapshot(room_id="r1", comment_user_rate=0.005),
            cfg,
        )
        self.assertEqual(bd["score_comment"], 90.0)
        bd2 = demand_score_breakdown(
            LiveMetricsSnapshot(room_id="r1", comment_user_rate=0.02),
            cfg,
        )
        self.assertEqual(bd2["score_comment"], 5.0)


if __name__ == "__main__":
    unittest.main()
