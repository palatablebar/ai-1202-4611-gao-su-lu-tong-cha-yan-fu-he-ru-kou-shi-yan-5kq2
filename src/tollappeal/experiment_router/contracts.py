from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class AppealLaneRankedEntry:
    lane_id: str
    appeal_title: str
    plaza_region: str
    tol_score: float
    tol_prob: float
    tol_sig_val: float
    tol_sig_src: str
    tol_fb_reason: str
    tol_dec_reason: str
    tol_ood: bool = False
    tol_exp_arm: str = ""
    tol_quote: str = ""
    tol_qstart: int = -1
    tol_qend: int = -1
    tol_members: Tuple[str, ...] = field(default_factory=tuple)
    tol_cargo_class: str = ""
    tol_cross_province: bool = False
    tol_relax_tier: int = 0

    def serialize_tol_entry(self) -> Dict[str, Any]:
        tol_out: Dict[str, Any] = {
            "lane_id": self.lane_id,
            "title": self.appeal_title,
            "plaza_region": self.plaza_region,
            "final_score": round(self.tol_score, 6),
            "calibrated_prob": round(self.tol_prob, 6),
            "signal": {
                "value": round(self.tol_sig_val, 6),
                "unit": "ms",
                "source": self.tol_sig_src,
                "fallback_reason": self.tol_fb_reason,
            },
            "decision_reason": self.tol_dec_reason,
            "ood_rejected": self.tol_ood,
            "cargo_class": self.tol_cargo_class,
            "cross_province": self.tol_cross_province,
            "relaxation_tier": self.tol_relax_tier,
            "downgrade_labels": _tol_entry_labels(self),
        }
        if self.tol_exp_arm:
            tol_out["assigned_arm"] = self.tol_exp_arm
        if self.tol_quote:
            tol_out["citation"] = {
                "quote": self.tol_quote,
                "start": self.tol_qstart,
                "end": self.tol_qend,
            }
        if self.tol_members:
            tol_out["cluster_members"] = list(self.tol_members)
        return tol_out


def _tol_entry_labels(entry: "AppealLaneRankedEntry") -> list[str]:
    tol_labels = []
    if entry.tol_cross_province:
        tol_labels.append("cross_province")
    if entry.tol_relax_tier > 0:
        tol_labels.append(f"tier{entry.tol_relax_tier}_relaxed")
    return tol_labels


@dataclass(frozen=True)
class AppealLaneRankingPlan:
    tol_outcome_code: str
    tol_entries: Tuple[AppealLaneRankedEntry, ...] = field(default_factory=tuple)
    tol_quotas: Dict[str, int] = field(default_factory=dict)
    tol_exp_arm: str = ""
    tol_tripped: bool = False
    tol_trip_msg: str = ""
    tol_answer: str = ""

    def serialize_tol_plan(self) -> Dict[str, Any]:
        return {
            "outcome_code": self.tol_outcome_code,
            "routed_entries": [e.serialize_tol_entry() for e in self.tol_entries],
            "quota_allocation": dict(self.tol_quotas),
            "experiment_arm": self.tol_exp_arm,
            "breaker_tripped": self.tol_tripped,
            "breaker_reason": self.tol_trip_msg,
            "grounded_answer": self.tol_answer,
        }
