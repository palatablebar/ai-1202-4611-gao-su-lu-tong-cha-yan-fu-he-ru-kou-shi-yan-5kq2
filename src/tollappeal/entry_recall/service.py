from typing import Optional, Sequence

from tollappeal.appeal_parser.contracts import AppealLaneCargoInterpretation, AppealLaneParsedQuery
from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.policy_freeze_gate.contracts import AppealLaneAccessGrant, AppealLaneVisibilitySnapshot
from tollappeal.entry_recall.contracts import AppealLaneRecallResult
from tollappeal.entry_recall.lane_matcher import tol_execute_recall

_TOL_CROSS_SCOPE = "cross_province"


def tol_grant_allows_cross_province(
    tol_grant: Optional[AppealLaneAccessGrant],
    tol_at: str,
) -> bool:
    """跨省放宽仅在授权存在、未撤销且处于有效窗 [start, end) 内时成立。"""
    if tol_grant is None or tol_grant.tol_revoked:
        return False
    if not (tol_grant.tol_win_start <= tol_at < tol_grant.tol_win_end):
        return False
    tol_scopes = getattr(tol_grant, "tol_scopes", ()) or ()
    return _TOL_CROSS_SCOPE in tol_scopes


class AppealLaneRecallService:
    def retrieve_tol_candidates(
        self,
        tol_parsed: AppealLaneParsedQuery,
        lane_entries: Sequence[AppealLaneCatalogItem],
        tol_vis: AppealLaneVisibilitySnapshot,
        tol_tzone: str = "",
        tol_bscale: float = 1.0,
        tol_sscale: float = 1.0,
        tol_interpretations: Optional[Sequence[AppealLaneCargoInterpretation]] = None,
        tol_cross_authorized: bool = False,
    ) -> AppealLaneRecallResult:
        tol_vset = set(tol_vis.tol_visible_ids)
        tol_vitems = [it for it in lane_entries if it.lane_id in tol_vset]
        return tol_execute_recall(
            tol_vis_items=tol_vitems,
            tol_qterms=tol_parsed.tol_terms,
            tol_tzone=tol_tzone,
            tol_all_masked=tol_vis.tol_all_masked,
            tol_mreason=tol_vis.tol_mask_reason,
            tol_bscale=tol_bscale,
            tol_sscale=tol_sscale,
            tol_interpretations=tol_parsed.tol_interpretations if tol_interpretations is None else tol_interpretations,
            tol_cross_authorized=tol_cross_authorized,
        )
