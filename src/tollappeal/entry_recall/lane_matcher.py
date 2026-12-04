import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.appeal_parser.contracts import AppealLaneCargoInterpretation
from tollappeal.entry_recall.contracts import (
    AppealLaneCargoGroup,
    AppealLaneRecallBlockedEntry,
    AppealLaneRecallHit,
    AppealLaneRecallResult,
)

_TOL_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z一-鿿][0-9a-zA-Z一-鿿._/-]*")
_TOL_CARGO_CLASSES = ("green", "general")
_TOL_CROSS_SCOPE = "cross_province"


def tol_item_cargo_class(lane_entry: AppealLaneCatalogItem) -> str:
    """入口货类以目录 extra_meta 显式标注为准，缺省回退到编码/标签线索。"""
    tol_cls = str(lane_entry.tol_meta.get("cargo_class", "")).strip().lower()
    if tol_cls in _TOL_CARGO_CLASSES:
        return tol_cls
    tol_blob = f"{lane_entry.appeal_code} {' '.join(lane_entry.tol_tags)} {lane_entry.appeal_title}".lower()
    if "grn" in lane_entry.appeal_code.lower() or "绿通" in tol_blob or "鲜活" in tol_blob:
        return "green"
    return "general"


def tol_is_cross_province(lane_entry: AppealLaneCatalogItem) -> bool:
    tol_flag = lane_entry.tol_meta.get("cross_province")
    if tol_flag is not None:
        return bool(tol_flag)
    return "跨省" in lane_entry.tol_tags or "跨省" in lane_entry.appeal_title


def tol_is_fallback_only(lane_entry: AppealLaneCatalogItem) -> bool:
    tol_flag = lane_entry.tol_meta.get("fallback_only")
    if tol_flag is not None:
        return bool(tol_flag)
    return "兜底" in lane_entry.tol_tags or "兜底" in lane_entry.appeal_title


def tol_has_cross_province_grant(tol_cross_authorized: bool) -> bool:
    return bool(tol_cross_authorized)


def tol_doc_tokens(lane_entry: AppealLaneCatalogItem) -> List[str]:
    tol_pass = str(lane_entry.tol_meta.get("passage", ""))
    tol_comb = f"{lane_entry.appeal_title} {lane_entry.appeal_code} {' '.join(lane_entry.tol_tags)} {tol_pass}".lower()
    tol_base = _TOL_DOC_TOK_RE.findall(tol_comb)
    tol_pcs = list(tol_base)
    for tol_tk in tol_base:
        if any("一" <= ch <= "鿿" for ch in tol_tk) and len(tol_tk) >= 2:
            for tol_bi in range(len(tol_tk) - 1):
                tol_pcs.append(tol_tk[tol_bi:tol_bi + 2])
    return tol_pcs


def tol_query_subterms(tol_terms: Sequence[str]) -> List[str]:
    tol_out: List[str] = []
    tol_seen = set()
    for tol_tm in tol_terms:
        tol_cl = tol_tm.lower().strip()
        if tol_cl and tol_cl not in tol_seen:
            tol_seen.add(tol_cl)
            tol_out.append(tol_cl)
        if any("一" <= ch <= "鿿" for ch in tol_cl) and len(tol_cl) >= 2:
            for tol_bi in range(len(tol_cl) - 1):
                tol_bg = tol_cl[tol_bi:tol_bi + 2]
                if tol_bg not in tol_seen:
                    tol_seen.add(tol_bg)
                    tol_out.append(tol_bg)
    return tol_out


def tol_bm25_scores(
    lane_entries: Sequence[AppealLaneCatalogItem],
    tol_qterms: Sequence[str],
    tol_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    tol_ndocs = len(lane_entries)
    if tol_ndocs == 0:
        return {}, {}
    tol_exp_q = tol_query_subterms(tol_qterms)
    tol_tok_map = {it.lane_id: tol_doc_tokens(it) for it in lane_entries}
    tol_avg = sum(len(t) for t in tol_tok_map.values()) / float(tol_ndocs)
    if tol_avg <= 0.0:
        return {}, {}
    tol_df: Dict[str, int] = {}
    for tol_tlist in tol_tok_map.values():
        for tol_ut in set(tol_tlist):
            tol_df[tol_ut] = tol_df.get(tol_ut, 0) + 1

    tol_scores: Dict[str, float] = {}
    tol_m_map: Dict[str, Tuple[str, ...]] = {}
    for lane_entry in lane_entries:
        tol_dtoks = tol_tok_map[lane_entry.lane_id]
        tol_dlen = len(tol_dtoks)
        tol_tf: Dict[str, int] = {}
        for tol_t in tol_dtoks:
            tol_tf[tol_t] = tol_tf.get(tol_t, 0) + 1
        tol_tot = 0.0
        tol_matched: List[str] = []
        tol_blob = f"{lane_entry.appeal_title} {lane_entry.appeal_code} {' '.join(lane_entry.tol_tags)} {lane_entry.tol_meta.get('passage', '')}".lower()
        for tol_qt in tol_exp_q:
            tol_fr = tol_tf.get(tol_qt, 0)
            if tol_fr == 0 and tol_qt in tol_blob:
                tol_fr = 1
            if tol_fr > 0:
                tol_matched.append(tol_qt)
                tol_dfv = tol_df.get(tol_qt, 1)
                tol_idf = math.log(1.0 + (tol_ndocs - tol_dfv + 0.5) / (tol_dfv + 0.5))
                tol_den = tol_fr + 1.5 * (0.25 + 0.75 * (tol_dlen / tol_avg))
                tol_tot += tol_idf * (tol_fr * 2.5) / tol_den
        if tol_tot > 0.0:
            tol_scores[lane_entry.lane_id] = tol_tot * tol_bscale
            tol_m_map[lane_entry.lane_id] = tuple(sorted(set(tol_matched)))
    return tol_scores, tol_m_map


def tol_secondary_channel_score(
    lane_entry: AppealLaneCatalogItem,
    tol_qterms: Sequence[str],
    tol_tzone: str,
    tol_sscale: float = 1.0,
) -> Tuple[float, str]:
    tol_cl = lane_entry.appeal_code.lower()
    tol_tt = " ".join(lane_entry.tol_tags).lower()
    tol_ph = 0.50 if any(t and (t in tol_cl or tol_cl.startswith(t)) for t in tol_qterms) else 0.0
    tol_th = sum(1 for t in tol_qterms if t and t in tol_tt)
    tol_co = tol_th / float(max(1, len(tol_qterms)))
    tol_zb = 0.35 if (tol_tzone and lane_entry.plaza_region == tol_tzone) else 0.0
    return (tol_ph + 0.5 * tol_co + tol_zb) * tol_sscale, "tol_experiment_channel"


def tol_ips_weight(tol_exp_pos: int) -> float:
    tol_p = max(1, int(tol_exp_pos))
    tol_prop = 1.0 / math.log2(tol_p + 1.0)
    return min(2.0, 1.0 / tol_prop)


def _tol_annotate_hits(
    tol_hits: List[AppealLaneRecallHit],
    tol_imap: Dict[str, AppealLaneCatalogItem],
    tol_tier: int,
    tol_home_region: str,
) -> List[AppealLaneRecallHit]:
    tol_out: List[AppealLaneRecallHit] = []
    for tol_hit in tol_hits:
        lane_entry = tol_imap[tol_hit.lane_id]
        tol_out.append(
            AppealLaneRecallHit(
                lane_id=tol_hit.lane_id,
                tol_bm25=tol_hit.tol_bm25,
                tol_sec_raw=tol_hit.tol_sec_raw,
                tol_rrf=tol_hit.tol_rrf,
                tol_ips=tol_hit.tol_ips,
                tol_matched=tol_hit.tol_matched,
                tol_ch_note=tol_hit.tol_ch_note,
                tol_tier=tol_tier,
                tol_cargo_class=tol_item_cargo_class(lane_entry),
                tol_cross_province=tol_is_cross_province(lane_entry),
                tol_fallback_only=tol_is_fallback_only(lane_entry),
                tol_home_region=tol_home_region,
            )
        )
    return tol_out


def _tol_dual_pass(
    tol_vis_items: Sequence[AppealLaneCatalogItem],
    tol_qterms: Sequence[str],
    tol_tzone: str,
    tol_bscale: float,
    tol_sscale: float,
    tol_tier: int,
    tol_home_region: str = "",
    tol_include_cross: bool = True,
) -> List[AppealLaneRecallHit]:
    if tol_tzone:
        if tol_include_cross:
            tol_pool = [it for it in tol_vis_items if it.plaza_region == tol_tzone or tol_is_cross_province(it)]
        else:
            tol_pool = [it for it in tol_vis_items if it.plaza_region == tol_tzone]
    else:
        tol_pool = list(tol_vis_items)
    if not tol_pool:
        return []
    tol_bmap, tol_mmap = tol_bm25_scores(tol_pool, tol_qterms, tol_bscale=tol_bscale)
    if not tol_bmap:
        return []
    tol_smap: Dict[str, float] = {}
    tol_nmap: Dict[str, str] = {}
    for lane_entry in tol_pool:
        if lane_entry.lane_id in tol_bmap:
            tol_sv, tol_nt = tol_secondary_channel_score(lane_entry, tol_qterms, tol_tzone, tol_sscale=tol_sscale)
            tol_smap[lane_entry.lane_id] = tol_sv
            tol_nmap[lane_entry.lane_id] = tol_nt

    tol_bord = sorted(tol_bmap, key=lambda iid: (-tol_bmap[iid], iid))
    tol_sord = sorted(tol_smap, key=lambda iid: (-tol_smap[iid], iid))
    tol_brk = {iid: idx + 1 for idx, iid in enumerate(tol_bord)}
    tol_srk = {iid: idx + 1 for idx, iid in enumerate(tol_sord)}
    tol_imap = {it.lane_id: it for it in tol_pool}

    tol_out: List[AppealLaneRecallHit] = []
    for tol_iid in tol_bord:
        tol_ra = tol_brk[tol_iid]
        tol_rb = tol_srk.get(tol_iid, len(tol_sord) + 1)
        tol_rrf = (1.0 / (60.0 + tol_ra)) + (1.0 / (60.0 + tol_rb))
        tol_iw = tol_ips_weight(tol_imap[tol_iid].appeal_exp_pos)
        tol_out.append(
            AppealLaneRecallHit(
                lane_id=tol_iid,
                tol_bm25=tol_bmap[tol_iid],
                tol_sec_raw=tol_smap.get(tol_iid, 0.0),
                tol_rrf=tol_rrf * (0.85 + 0.15 * tol_iw),
                tol_ips=tol_iw,
                tol_matched=tol_mmap.get(tol_iid, ()),
                tol_ch_note=tol_nmap.get(tol_iid, "tol_rrf"),
                tol_tier=tol_tier,
                tol_cargo_class=tol_item_cargo_class(tol_imap[tol_iid]),
                tol_cross_province=tol_is_cross_province(tol_imap[tol_iid]),
                tol_fallback_only=tol_is_fallback_only(tol_imap[tol_iid]),
                tol_home_region=tol_home_region,
            )
        )
    tol_out.sort(key=lambda h: (-h.tol_rrf, h.lane_id))
    return tol_out


def _tol_collect_blocked_cross(
    tol_cross_candidates: Sequence[AppealLaneCatalogItem],
    tol_qterms: Sequence[str],
    tol_cargo_class: str,
    tol_bscale: float,
) -> List[AppealLaneRecallBlockedEntry]:
    tol_bmap, _ = tol_bm25_scores(list(tol_cross_candidates), tol_qterms, tol_bscale=tol_bscale)
    tol_blocked: List[AppealLaneRecallBlockedEntry] = []
    for tol_iid in sorted(tol_bmap):
        tol_blocked.append(
            AppealLaneRecallBlockedEntry(
                lane_id=tol_iid,
                tol_cargo_class=tol_cargo_class,
                tol_reason="TOL_CROSS_PROVINCE_UNAUTHORIZED",
                tol_tier=1,
            )
        )
    return tol_blocked


def _tol_run_cargo_group(
    tol_cargo_class: str,
    tol_qterms: Sequence[str],
    tol_class_items: Sequence[AppealLaneCatalogItem],
    tol_tzone: str,
    tol_bscale: float,
    tol_sscale: float,
    tol_cross_authorized: bool,
) -> AppealLaneCargoGroup:
    """单个货类独立召回：先本省严格，零命中且获授权才放宽至跨省直通；兜底入口永不入组。"""
    tol_trace: List[str] = [f"tol:group:{tol_cargo_class}:tier0_strict_home_recall"]

    # 外省兜底入口不参加本省实验分流，避免样本分布漂移。
    tol_fallback_ids = tuple(
        sorted(it.lane_id for it in tol_class_items if tol_is_fallback_only(it))
    )
    tol_live_items = [it for it in tol_class_items if not tol_is_fallback_only(it)]

    tol_home = [it for it in tol_live_items if not tol_is_cross_province(it)]
    tol_cross = [it for it in tol_live_items if tol_is_cross_province(it)]

    if tol_tzone:
        tol_home_scoped = [it for it in tol_home if it.plaza_region == tol_tzone]
    else:
        tol_home_scoped = tol_home

    tol_hits = _tol_dual_pass(
        tol_home_scoped,
        tol_qterms,
        tol_tzone,
        tol_bscale,
        tol_sscale,
        tol_tier=0,
        tol_home_region=tol_tzone,
        tol_include_cross=False,
    )
    tol_blocked: List[AppealLaneRecallBlockedEntry] = []
    tol_tier_used = 0

    if not tol_hits and tol_tzone and tol_cross:
        # 本省只剩含糊匹配（零命中）才允许放宽召回至跨省直通入口。
        if tol_cross_authorized:
            tol_trace.append(f"tol:group:{tol_cargo_class}:tier1_relax_cross_province")
            tol_relaxed = _tol_dual_pass(
                tol_cross,
                tol_qterms,
                tol_tzone,
                tol_bscale,
                tol_sscale,
                tol_tier=1,
                tol_home_region=tol_tzone,
                tol_include_cross=True,
            )
            tol_hits = [h for h in tol_relaxed if h.tol_cross_province]
            tol_tier_used = 1 if tol_hits else 0
        else:
            # 无有效跨省权限：拦住越权结果，仅留痕不放行。
            tol_trace.append(f"tol:group:{tol_cargo_class}:cross_province_blocked_no_grant")
            tol_blocked = _tol_collect_blocked_cross(tol_cross, tol_qterms, tol_cargo_class, tol_bscale)

    if not tol_hits and not tol_tzone:
        tol_trace.append(f"tol:group:{tol_cargo_class}:zone_agnostic_home_recall")

    if tol_hits:
        tol_status = "TOL_RELAXED_OK" if tol_tier_used > 0 else "TOL_OK"
    elif tol_blocked:
        tol_status = "TOL_CROSS_PROVINCE_UNAUTHORIZED"
    else:
        tol_status = "TOL_ZERO_RELEVANT_HITS"
        tol_trace.append(f"tol:group:{tol_cargo_class}:zero_relevant_hits")

    if tol_fallback_ids:
        tol_trace.append(f"tol:group:{tol_cargo_class}:fallback_excluded_from_experiment")

    return AppealLaneCargoGroup(
        tol_cargo_class=tol_cargo_class,
        tol_status=tol_status,
        tol_tier_used=tol_tier_used,
        tol_hits=tuple(tol_hits),
        tol_trace=tuple(tol_trace),
        tol_blocked=tuple(tol_blocked),
    )


def tol_execute_recall(
    tol_vis_items: Sequence[AppealLaneCatalogItem],
    tol_qterms: Sequence[str],
    tol_tzone: str = "",
    tol_all_masked: bool = False,
    tol_mreason: str = "",
    tol_bscale: float = 1.0,
    tol_sscale: float = 1.0,
    tol_interpretations: Optional[Sequence[AppealLaneCargoInterpretation]] = None,
    tol_cross_authorized: bool = False,
) -> AppealLaneRecallResult:
    if tol_all_masked:
        return AppealLaneRecallResult(
            tol_status=tol_mreason or "TOL_ALL_MASKED",
            tol_tier_used=0,
            tol_trace=("tol:all_candidates_masked",),
        )
    if not tol_vis_items:
        return AppealLaneRecallResult(
            tol_status="TOL_CORPUS_EMPTY",
            tol_tier_used=0,
            tol_trace=("tol:visible_corpus_empty",),
        )

    tol_imap = {it.lane_id: it for it in tol_vis_items}
    tol_fallback_excluded = tuple(
        sorted(it.lane_id for it in tol_vis_items if tol_is_fallback_only(it))
    )

    # 无货类释义（如域外零结果查询）：退化为单组通用召回，保持既有零结果轨迹语义。
    if not tol_interpretations:
        tol_trace: List[str] = ["tol:tier0_strict_visible_recall"]
        tol_live = [it for it in tol_vis_items if not tol_is_fallback_only(it)]
        tol_rhits = _tol_dual_pass(
            tol_live, tol_qterms, tol_tzone, tol_bscale, tol_sscale,
            tol_tier=0, tol_home_region=tol_tzone,
            tol_include_cross=bool(tol_cross_authorized),
        )
        if not tol_rhits and tol_tzone:
            tol_trace.append("tol:home_zone_zero_retry_visible_scope")
            tol_rhits = _tol_dual_pass(
                [it for it in tol_live if not tol_is_cross_province(it)],
                tol_qterms, "", tol_bscale, tol_sscale,
                tol_tier=0, tol_home_region=tol_tzone, tol_include_cross=False,
            )
        if not tol_rhits:
            tol_trace.append("tol:zero_relevant_hits")
            return AppealLaneRecallResult(
                tol_status="TOL_ZERO_RELEVANT_HITS",
                tol_tier_used=0,
                tol_trace=tuple(tol_trace),
                tol_fallback_excluded=tol_fallback_excluded,
            )
        tol_group = AppealLaneCargoGroup(
            tol_cargo_class="unclassified",
            tol_status="TOL_OK",
            tol_tier_used=0,
            tol_hits=tuple(tol_rhits),
            tol_trace=tuple(tol_trace),
        )
        return AppealLaneRecallResult(
            tol_status="TOL_OK",
            tol_tier_used=0,
            tol_trace=tuple(tol_trace),
            tol_hits=tuple(tol_rhits),
            tol_groups=(tol_group,),
            tol_fallback_excluded=tol_fallback_excluded,
        )

    # 同一俗称同时指向普货和绿通时，两类货各自匹配，不合成一组召回。
    tol_class_terms: Dict[str, List[str]] = {}
    for tol_interp in tol_interpretations:
        tol_cls = tol_interp.tol_cargo_class if tol_interp.tol_cargo_class in _TOL_CARGO_CLASSES else "general"
        tol_bucket = tol_class_terms.setdefault(tol_cls, [])
        for tol_term in (*tol_interp.tol_terms, *tol_qterms):
            if tol_term and tol_term not in tol_bucket:
                tol_bucket.append(tol_term)

    tol_groups: List[AppealLaneCargoGroup] = []
    for tol_cls in _TOL_CARGO_CLASSES:
        if tol_cls not in tol_class_terms:
            continue
        tol_class_items = [it for it in tol_vis_items if tol_item_cargo_class(it) == tol_cls]
        if not tol_class_items:
            tol_groups.append(
                AppealLaneCargoGroup(
                    tol_cargo_class=tol_cls,
                    tol_status="TOL_CORPUS_EMPTY",
                    tol_tier_used=0,
                    tol_trace=(f"tol:group:{tol_cls}:visible_corpus_empty",),
                )
            )
            continue
        tol_groups.append(
            _tol_run_cargo_group(
                tol_cls,
                tol_class_terms[tol_cls],
                tol_class_items,
                tol_tzone,
                tol_bscale,
                tol_sscale,
                tol_cross_authorized,
            )
        )

    tol_all_hits: List[AppealLaneRecallHit] = []
    tol_seen_ids = set()
    for tol_group in tol_groups:
        for tol_hit in tol_group.tol_hits:
            if tol_hit.lane_id not in tol_seen_ids:
                tol_seen_ids.add(tol_hit.lane_id)
                tol_all_hits.append(tol_hit)
    tol_all_hits.sort(key=lambda h: (-h.tol_rrf, h.lane_id))

    tol_blocked_all: List[AppealLaneRecallBlockedEntry] = []
    for tol_group in tol_groups:
        tol_blocked_all.extend(tol_group.tol_blocked)

    tol_merged_trace: List[str] = []
    for tol_group in tol_groups:
        tol_merged_trace.extend(tol_group.tol_trace)

    tol_max_tier = max((g.tol_tier_used for g in tol_groups), default=0)
    if tol_all_hits:
        tol_status = "TOL_RELAXED_OK" if tol_max_tier > 0 else "TOL_OK"
    elif tol_blocked_all:
        tol_status = "TOL_CROSS_PROVINCE_UNAUTHORIZED"
    else:
        tol_status = "TOL_ZERO_RELEVANT_HITS"

    return AppealLaneRecallResult(
        tol_status=tol_status,
        tol_tier_used=tol_max_tier,
        tol_trace=tuple(tol_merged_trace),
        tol_hits=tuple(tol_all_hits),
        tol_groups=tuple(tol_groups),
        tol_blocked=tuple(tol_blocked_all),
        tol_fallback_excluded=tol_fallback_excluded,
    )
