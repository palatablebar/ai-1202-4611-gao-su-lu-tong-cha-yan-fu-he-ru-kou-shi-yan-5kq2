"""M4 入口候选项双路召回单元测试（覆盖 TRAP-32 / TRAP-42 / TRAP-44 / TRAP-45）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tollappeal.db_store import TollAuditLedger
from tollappeal.seed_loader import load_tol_baseline_seed
from tollappeal.appeal_parser.service import AppealLaneLexiconService
from tollappeal.lane_catalog.service import AppealLaneCatalogService
from tollappeal.policy_freeze_gate.service import AppealLaneRestrictionService
from tollappeal.entry_recall.service import AppealLaneRecallService, tol_grant_allows_cross_province
from tollappeal.entry_recall.lane_matcher import tol_item_cargo_class, tol_is_cross_province, tol_is_fallback_only


class TestAppealLaneRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = TollAuditLedger(Path(self._tmp.name) / "tollappeal.sqlite3")
        load_tol_baseline_seed(self.store.connection)
        self.lex = AppealLaneLexiconService(self.store.connection)
        self.cat = AppealLaneCatalogService(self.store.connection)
        self.rest = AppealLaneRestrictionService(self.store.connection)
        self.svc = AppealLaneRecallService()
        self.at = "2026-12-02T10:00:00Z"

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _recall(self, query: str, zone: str = "", user_id: str | None = None):
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request(query, self.at)
        vis = self.rest.evaluate_tol_items(items, self.at, user_id)
        grant = self.rest.get_tol_grant(user_id)
        authorized = tol_grant_allows_cross_province(grant, self.at)
        res = self.svc.retrieve_tol_candidates(
            parsed, items, vis, zone, tol_cross_authorized=authorized
        )
        return items, parsed, vis, res

    def test_dual_channel_rrf_fusion(self) -> None:
        """TRAP-42: 词条与辅助编码双路召回经 RRF 融合产出有序候选。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线")
        self.assertGreaterEqual(len(res.tol_hits), 1)
        scores = [h.tol_rrf for h in res.tol_hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rrf_scale_invariance(self) -> None:
        """TRAP-32: 双通道原始分数放大 50 倍时，秩融合候选顺序保持一致。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        r1 = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线", 1.0, 1.0)
        r2 = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线", 50.0, 0.2)
        self.assertEqual([h.lane_id for h in r1.tol_hits], [h.lane_id for h in r2.tol_hits])

    def test_ips_debias_and_new_item_boost(self) -> None:
        """TRAP-44: 召回结果记录逆倾向加权（IPS）且全部为正权重。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "")
        self.assertTrue(all(h.tol_ips > 0.0 for h in res.tol_hits))

    def test_zero_result_or_relaxation_trace(self) -> None:
        """TRAP-45: 域外零结果查询返回明确状态码并留存放宽/过滤追踪记录。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("危化品罐车超载豁免申请", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "")
        data = res.serialize_tol_recall()
        self.assertTrue(bool(data["status_code"]))
        self.assertIsInstance(data["relaxation_trace"], list)

    def test_blocked_items_never_recalled(self) -> None:
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "")
        hit_ids = {h.lane_id for h in res.tol_hits}
        self.assertNotIn("TOL-1104", hit_ids)

    def test_target_zone_boosts_matching_candidate(self) -> None:
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线")
        self.assertGreaterEqual(len(res.tol_hits), 1)
        self.assertIsInstance(res.serialize_tol_recall()["hits"][0]["matched_terms"], list)

    def test_same_surface_splits_green_and_general_groups(self) -> None:
        """俗称同时指向绿通与普货时，两类货各自匹配成独立分组，不合并召回。"""
        _, parsed, _, res = self._recall("活鱼水车申诉 水产", "华东主线")
        classes = {ci.tol_cargo_class for ci in parsed.tol_interpretations}
        self.assertEqual(classes, {"green", "general"})
        group_classes = {g.tol_cargo_class for g in res.tol_groups}
        self.assertEqual(group_classes, {"green", "general"})
        # 绿通组只含绿通入口，普货组只含普货入口，互不串组。
        for group in res.tol_groups:
            for hit in group.tol_hits:
                self.assertEqual(hit.tol_cargo_class, group.tol_cargo_class)
        green_ids = {h.lane_id for g in res.tol_groups if g.tol_cargo_class == "green" for h in g.tol_hits}
        general_ids = {h.lane_id for g in res.tol_groups if g.tol_cargo_class == "general" for h in g.tol_hits}
        self.assertTrue(green_ids & general_ids == set())
        self.assertIn("TOL-2201", general_ids)
        self.assertTrue(all(i.startswith("TOL-11") for i in green_ids))

    def test_cross_province_blocked_without_valid_grant(self) -> None:
        """无有效跨省权限时拦住越权结果：跨省入口仅留痕，不进入命中与分流。"""
        _, _, _, res = self._recall("活鱼水车申诉", "华北主线", user_id=None)
        self.assertEqual(res.tol_status, "TOL_CROSS_PROVINCE_UNAUTHORIZED")
        blocked_ids = {b.lane_id for b in res.tol_blocked}
        self.assertIn("TOL-1105", blocked_ids)
        self.assertNotIn("TOL-1105", {h.lane_id for h in res.tol_hits})
        block = next(b for b in res.tol_blocked if b.lane_id == "TOL-1105")
        self.assertEqual(block.tol_reason, "TOL_CROSS_PROVINCE_UNAUTHORIZED")
        self.assertEqual(block.tol_tier, 1)
        # 无跨省 scope 的本地授权同样不能放宽。
        _, _, _, res_local = self._recall("活鱼水车申诉", "华北主线", user_id="auditor-local")
        self.assertIn("TOL-1105", {b.lane_id for b in res_local.tol_blocked})
        self.assertEqual(res_local.tol_hits, ())

    def test_cross_province_relaxed_only_with_grant_and_labels(self) -> None:
        """获准放宽后才召回跨省直通入口，并注明跨省与降级层级。"""
        grant = self.rest.get_tol_grant("auditor-cross")
        self.assertTrue(tol_grant_allows_cross_province(grant, self.at))
        _, _, _, res = self._recall("活鱼水车申诉", "华北主线", user_id="auditor-cross")
        self.assertEqual(res.tol_status, "TOL_RELAXED_OK")
        self.assertEqual(res.tol_tier_used, 1)
        hit = next(h for h in res.tol_hits if h.lane_id == "TOL-1105")
        self.assertTrue(hit.tol_cross_province)
        self.assertEqual(hit.tol_tier, 1)
        self.assertEqual(hit.tol_cargo_class, "green")
        self.assertIn("cross_province", hit.serialize_tol_hit()["downgrade_labels"])
        self.assertIn("tier1_relaxed", hit.serialize_tol_hit()["downgrade_labels"])
        # 本省已有可办入口时不触发跨省放宽。
        _, _, _, res_home = self._recall("活鱼水车申诉 水产", "华东主线", user_id="auditor-cross")
        self.assertEqual(res_home.tol_tier_used, 0)
        self.assertNotIn("TOL-1105", {h.lane_id for h in res_home.tol_hits})

    def test_fallback_only_entries_excluded_from_experiment(self) -> None:
        """外省兜底入口不参加本省实验分流，即使持跨省授权也只留痕不召回。"""
        items, _, _, res = self._recall("活鱼水车申诉 普货", "华中主线", user_id="auditor-cross")
        fallback = {it.lane_id for it in items if tol_is_fallback_only(it)}
        self.assertIn("TOL-2202", fallback)
        self.assertIn("TOL-2202", res.tol_fallback_excluded)
        self.assertNotIn("TOL-2202", {h.lane_id for h in res.tol_hits})
        for group in res.tol_groups:
            self.assertNotIn("TOL-2202", {h.lane_id for h in group.tol_hits})

    def test_grant_window_and_revocation_gate_cross_relaxation(self) -> None:
        """跨省授权在窗口外或被撤销时不构成有效放宽权限。"""
        self.rest.upsert_tol_grant(
            {
                "user_id": "auditor-expired",
                "tenant": "default",
                "role": "cross_province_reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-06-01T00:00:00Z",
                "revoked": False,
                "scopes": ["cross_province"],
            },
            self.at,
        )
        grant = self.rest.get_tol_grant("auditor-expired")
        self.assertFalse(tol_grant_allows_cross_province(grant, self.at))
        self.rest.upsert_tol_grant(
            {
                "user_id": "auditor-revoked",
                "tenant": "default",
                "role": "cross_province_reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "revoked": True,
                "scopes": ["cross_province"],
            },
            self.at,
        )
        revoked = self.rest.get_tol_grant("auditor-revoked")
        self.assertFalse(tol_grant_allows_cross_province(revoked, self.at))
        # 目录元数据分类辅助函数稳定性。
        by_id = {it.lane_id: it for it in self.cat.list_tol_items()}
        self.assertEqual(tol_item_cargo_class(by_id["TOL-2201"]), "general")
        self.assertEqual(tol_item_cargo_class(by_id["TOL-1101"]), "green")
        self.assertTrue(tol_is_cross_province(by_id["TOL-1105"]))


if __name__ == "__main__":
    unittest.main()
