from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class AppealLaneRecallBlockedEntry:
    """因缺少有效跨省权限而被拦下的越权入口（可观测但不参与召回/分流）。"""

    lane_id: str
    tol_cargo_class: str
    tol_reason: str
    tol_tier: int

    def serialize_tol_blocked(self) -> Dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "cargo_class": self.tol_cargo_class,
            "reason_code": self.tol_reason,
            "relaxation_tier": self.tol_tier,
        }


@dataclass(frozen=True)
class AppealLaneRecallHit:
    lane_id: str
    tol_bm25: float
    tol_sec_raw: float
    tol_rrf: float
    tol_ips: float
    tol_matched: Tuple[str, ...]
    tol_ch_note: str
    tol_tier: int = 0
    tol_cargo_class: str = ""
    tol_cross_province: bool = False
    tol_fallback_only: bool = False
    tol_home_region: str = ""

    def serialize_tol_hit(self) -> Dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "bm25_raw": round(self.tol_bm25, 6),
            "secondary_raw": round(self.tol_sec_raw, 6),
            "rrf_score": round(self.tol_rrf, 6),
            "ips_weight": round(self.tol_ips, 6),
            "matched_terms": list(self.tol_matched),
            "channel_note": self.tol_ch_note,
            "relaxation_tier": self.tol_tier,
            "cargo_class": self.tol_cargo_class,
            "cross_province": self.tol_cross_province,
            "fallback_only": self.tol_fallback_only,
            "home_region": self.tol_home_region,
            "downgrade_labels": _tol_downgrade_labels(self),
        }


def _tol_downgrade_labels(hit: "AppealLaneRecallHit") -> list[str]:
    tol_labels = []
    if hit.tol_cross_province:
        tol_labels.append("cross_province")
    if hit.tol_tier > 0:
        tol_labels.append(f"tier{hit.tol_tier}_relaxed")
    return tol_labels


@dataclass(frozen=True)
class AppealLaneCargoGroup:
    """单个货类的独立召回分组；同一俗称指向多货类时各自成组，不合并召回。"""

    tol_cargo_class: str
    tol_status: str
    tol_tier_used: int
    tol_hits: Tuple[AppealLaneRecallHit, ...] = field(default_factory=tuple)
    tol_trace: Tuple[str, ...] = field(default_factory=tuple)
    tol_blocked: Tuple[AppealLaneRecallBlockedEntry, ...] = field(default_factory=tuple)

    def serialize_tol_group(self) -> Dict[str, Any]:
        return {
            "cargo_class": self.tol_cargo_class,
            "status_code": self.tol_status,
            "relaxation_tier": self.tol_tier_used,
            "group_trace": list(self.tol_trace),
            "hits": [h.serialize_tol_hit() for h in self.tol_hits],
            "blocked_cross_province": [b.serialize_tol_blocked() for b in self.tol_blocked],
        }


@dataclass(frozen=True)
class AppealLaneRecallResult:
    tol_status: str
    tol_tier_used: int
    tol_trace: Tuple[str, ...] = field(default_factory=tuple)
    tol_hits: Tuple[AppealLaneRecallHit, ...] = field(default_factory=tuple)
    tol_groups: Tuple[AppealLaneCargoGroup, ...] = field(default_factory=tuple)
    tol_blocked: Tuple[AppealLaneRecallBlockedEntry, ...] = field(default_factory=tuple)
    tol_fallback_excluded: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_tol_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.tol_status,
            "relaxation_tier": self.tol_tier_used,
            "relaxation_trace": list(self.tol_trace),
            "hits": [h.serialize_tol_hit() for h in self.tol_hits],
            "cargo_groups": [g.serialize_tol_group() for g in self.tol_groups],
            "blocked_cross_province": [b.serialize_tol_blocked() for b in self.tol_blocked],
            "fallback_excluded_from_experiment": list(self.tol_fallback_excluded),
        }
