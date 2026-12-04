import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from tollappeal.appeal_parser.contracts import (
    AppealLaneCargoInterpretation,
    AppealLaneOverlapWarning,
    AppealLaneTermRule,
    AppealLaneTokenSpan,
)

_TOL_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")

_TOL_GREEN_HINTS = ("\u7eff\u901a", "\u9c9c\u6d3b", "\u6c34\u4ea7", "\u679c\u852c", "\u519c\u4ea7\u54c1", "\u852c\u679c")
_TOL_GENERAL_HINTS = ("\u666e\u8d27", "\u8ba1\u91cd", "\u666e\u901a", "\u4e00\u822c\u8d27\u8fd0")
_TOL_CARGO_CLASSES = ("green", "general")


def tol_rule_cargo_class(tol_rule: AppealLaneTermRule) -> str:
    """\u89e3\u6790\u89c4\u5219\u6240\u5c5e\u8d27\u7c7b\uff1a\u4f18\u5148\u89c4\u5219\u663e\u5f0f\u6807\u6ce8\uff0c\u7f3a\u5931\u65f6\u6309\u89c4\u8303\u8bcd/\u7b49\u4ef7\u7ec4\u7ebf\u7d22\u515c\u5e95\u3002"""
    tol_explicit = (tol_rule.tol_cargo_class or "").strip().lower()
    if tol_explicit in _TOL_CARGO_CLASSES:
        return tol_explicit
    tol_blob = f"{tol_rule.tol_canon_dst} {tol_rule.tol_equiv_grp}"
    if any(tol_h in tol_blob for tol_h in _TOL_GREEN_HINTS):
        return "green"
    if any(tol_h in tol_blob for tol_h in _TOL_GENERAL_HINTS):
        return "general"
    return "general"


def tol_build_cargo_interpretations(
    appeal_query: str,
    tol_class_map: Dict[str, Dict[str, AppealLaneTermRule]],
) -> List[AppealLaneCargoInterpretation]:
    """\u540c\u4e00\u4fd7\u79f0\u53ef\u80fd\u540c\u65f6\u6620\u5c04\u7eff\u901a\u4e0e\u666e\u8d27\uff1b\u6309\uff08\u4fd7\u79f0, \u8d27\u7c7b\uff09\u4fdd\u7559\u5404\u81ea\u72ec\u7acb\u91ca\u4e49\uff0c\u7edd\u4e0d\u5e76\u7ec4\u3002"""
    if not tol_class_map:
        return []
    tol_cspans, tol_norm_txt, _ = tol_project_nfkc_offsets(appeal_query)
    if not tol_norm_txt.strip():
        return []
    tol_hits: List[Tuple[str, AppealLaneTermRule]] = []
    for tol_m in _TOL_TOKEN_RE.finditer(tol_norm_txt):
        tol_ns, tol_ne = tol_m.start(), tol_m.end()
        if tol_ns >= len(tol_cspans) or tol_ne - 1 >= len(tol_cspans):
            continue
        tol_os = tol_cspans[tol_ns][0]
        tol_oe = tol_cspans[tol_ne - 1][1]
        tol_surface = appeal_query[tol_os:tol_oe]
        tol_tn = tol_m.group(0)
        tol_hit_rules: List[AppealLaneTermRule] = []
        if tol_tn in tol_class_map:
            tol_hit_rules.extend(tol_class_map[tol_tn].values())
        else:
            for tol_sk in sorted(tol_class_map, key=lambda k: (-len(k), k)):
                if tol_sk in tol_tn:
                    tol_hit_rules.extend(tol_class_map[tol_sk].values())
        for tol_rule in tol_hit_rules:
            tol_hits.append((tol_surface, tol_rule))

    tol_out: List[AppealLaneCargoInterpretation] = []
    tol_seen = set()
    for tol_surface, tol_rule in tol_hits:
        _, tol_cn, _ = tol_project_nfkc_offsets(tol_rule.tol_canon_dst)
        tol_canon = tol_cn.strip()
        tol_class = tol_rule_cargo_class(tol_rule)
        tol_key = (tol_surface, tol_class, tol_rule.tol_rule_id)
        if tol_key in tol_seen:
            continue
        tol_seen.add(tol_key)
        tol_terms: List[str] = []
        tol_term_seen = set()
        for tol_w in [*tol_canon.split(), tol_surface.lower().strip()]:
            if tol_w and tol_w not in tol_term_seen:
                tol_term_seen.add(tol_w)
                tol_terms.append(tol_w)
        tol_out.append(
            AppealLaneCargoInterpretation(
                tol_cargo_class=tol_class,
                tol_surface=tol_surface,
                tol_canonical=tol_canon,
                tol_rule_id=tol_rule.tol_rule_id,
                tol_equiv_grp=tol_rule.tol_equiv_grp,
                tol_terms=tuple(tol_terms),
            )
        )
    tol_out.sort(key=lambda ci: (ci.tol_surface, ci.tol_cargo_class, ci.tol_rule_id))
    return tol_out


def tol_project_nfkc_offsets(appeal_query: str) -> Tuple[List[Tuple[int, int]], str, List[str]]:
    tol_spans: List[Tuple[int, int]] = []
    tol_chars: List[str] = []
    tol_pos = 0
    tol_len = len(appeal_query)
    while tol_pos < tol_len:
        tol_end = tol_pos + 1
        while tol_end < tol_len and unicodedata.combining(appeal_query[tol_end]):
            tol_end += 1
        tol_cluster = appeal_query[tol_pos:tol_end]
        tol_nfkc = unicodedata.normalize("NFKC", tol_cluster)
        tol_bare = "".join(ch for ch in tol_nfkc if not unicodedata.combining(ch))
        tol_low = tol_bare.lower()
        for tol_ch in tol_low:
            tol_chars.append(tol_ch)
            tol_spans.append((tol_pos, tol_end))
        tol_pos = tol_end
    return tol_spans, "".join(tol_chars), tol_chars


def tol_detect_rule_overlaps(tol_rules: Sequence[AppealLaneTermRule]) -> List[AppealLaneOverlapWarning]:
    tol_grouped: Dict[str, List[AppealLaneTermRule]] = {}
    for tol_rule in tol_rules:
        _, tol_k, _ = tol_project_nfkc_offsets(tol_rule.tol_alias_src)
        tol_grouped.setdefault(tol_k.strip(), []).append(tol_rule)
    tol_warns: List[AppealLaneOverlapWarning] = []
    for tol_src in sorted(tol_grouped):
        tol_ord = sorted(tol_grouped[tol_src], key=lambda r: (r.tol_eff_start, r.tol_eff_end, r.tol_rule_id))
        for tol_i in range(len(tol_ord)):
            tol_l = tol_ord[tol_i]
            for tol_j in range(tol_i + 1, len(tol_ord)):
                tol_r = tol_ord[tol_j]
                if tol_r.tol_eff_start < tol_l.tol_eff_end and tol_l.tol_eff_start < tol_r.tol_eff_end:
                    if tol_l.tol_canon_dst != tol_r.tol_canon_dst:
                        tol_warns.append(
                            AppealLaneOverlapWarning(
                                tol_alias_src=tol_src,
                                tol_first_rule=tol_l.tol_rule_id,
                                tol_second_rule=tol_r.tol_rule_id,
                                tol_ov_start=max(tol_l.tol_eff_start, tol_r.tol_eff_start),
                                tol_ov_end=min(tol_l.tol_eff_end, tol_r.tol_eff_end),
                            )
                        )
    return tol_warns


def tol_build_equivalence_classes(tol_rules: Sequence[AppealLaneTermRule]) -> Dict[str, Tuple[str, ...]]:
    tol_parent: Dict[str, str] = {}

    def tol_find(tol_node: str) -> str:
        while tol_parent[tol_node] != tol_node:
            tol_parent[tol_node] = tol_parent[tol_parent[tol_node]]
            tol_node = tol_parent[tol_node]
        return tol_node

    def tol_unite(tol_a: str, tol_b: str) -> None:
        tol_parent.setdefault(tol_a, tol_a)
        tol_parent.setdefault(tol_b, tol_b)
        tol_ra, tol_rb = tol_find(tol_a), tol_find(tol_b)
        if tol_ra != tol_rb:
            if tol_ra < tol_rb:
                tol_parent[tol_rb] = tol_ra
            else:
                tol_parent[tol_ra] = tol_rb

    for tol_rule in sorted(tol_rules, key=lambda r: r.tol_rule_id):
        _, tol_sn, _ = tol_project_nfkc_offsets(tol_rule.tol_alias_src)
        _, tol_cn, _ = tol_project_nfkc_offsets(tol_rule.tol_canon_dst)
        tol_sc, tol_cc = tol_sn.strip(), tol_cn.strip()
        if tol_sc and tol_cc:
            tol_unite(tol_sc, tol_cc)
            if tol_rule.tol_equiv_grp:
                tol_unite(tol_rule.tol_equiv_grp.lower(), tol_cc)

    tol_buckets: Dict[str, List[str]] = {}
    for tol_node in sorted(tol_parent):
        tol_buckets.setdefault(tol_find(tol_node), []).append(tol_node)
    tol_classes: Dict[str, Tuple[str, ...]] = {}
    for tol_members in tol_buckets.values():
        tol_sorted_m = tuple(sorted(set(tol_members)))
        tol_classes[tol_sorted_m[0]] = tol_sorted_m
    return tol_classes


def tol_select_best_rules(tol_rules: Sequence[AppealLaneTermRule], tol_at: str) -> Dict[str, AppealLaneTermRule]:
    tol_active: Dict[str, List[AppealLaneTermRule]] = {}
    for tol_rule in tol_rules:
        if tol_rule.tol_eff_start <= tol_at < tol_rule.tol_eff_end:
            _, tol_ns, _ = tol_project_nfkc_offsets(tol_rule.tol_alias_src)
            tol_key = tol_ns.strip()
            if tol_key:
                tol_active.setdefault(tol_key, []).append(tol_rule)
    tol_chosen: Dict[str, AppealLaneTermRule] = {}
    for tol_key, tol_cands in tol_active.items():
        tol_ranked = sorted(tol_cands, key=lambda r: (-r.tol_rule_prio, r.tol_rule_id))
        tol_chosen[tol_key] = tol_ranked[0]
    return tol_chosen


def tol_select_rules_by_cargo_class(
    tol_rules: Sequence[AppealLaneTermRule],
    tol_at: str,
) -> Dict[str, Dict[str, AppealLaneTermRule]]:
    """同一俗称同时映射多个货类时，按（俗称, 货类）各保留优先级最高的一条，互不覆盖。"""
    tol_buckets: Dict[str, Dict[str, List[AppealLaneTermRule]]] = {}
    for tol_rule in tol_rules:
        if tol_rule.tol_eff_start <= tol_at < tol_rule.tol_eff_end:
            _, tol_ns, _ = tol_project_nfkc_offsets(tol_rule.tol_alias_src)
            tol_key = tol_ns.strip()
            if not tol_key:
                continue
            tol_cls = tol_rule_cargo_class(tol_rule)
            tol_buckets.setdefault(tol_key, {}).setdefault(tol_cls, []).append(tol_rule)
    return {
        tol_key: {
            tol_cls: sorted(tol_cands, key=lambda r: (-r.tol_rule_prio, r.tol_rule_id))[0]
            for tol_cls, tol_cands in tol_cls_map.items()
        }
        for tol_key, tol_cls_map in tol_buckets.items()
    }


def tol_rewrite_with_spans(
    appeal_query: str,
    tol_active_map: Dict[str, AppealLaneTermRule],
) -> Tuple[str, str, List[AppealLaneTokenSpan], List[str]]:
    tol_cspans, tol_norm_txt, _ = tol_project_nfkc_offsets(appeal_query)
    tol_tok_spans: List[AppealLaneTokenSpan] = []
    tol_parts: List[str] = []
    tol_exp: List[str] = []
    tol_seen = set()

    for tol_m in _TOL_TOKEN_RE.finditer(tol_norm_txt):
        tol_ns, tol_ne = tol_m.start(), tol_m.end()
        if tol_ns >= len(tol_cspans) or tol_ne - 1 >= len(tol_cspans):
            continue
        tol_os = tol_cspans[tol_ns][0]
        tol_oe = tol_cspans[tol_ne - 1][1]
        tol_surf = appeal_query[tol_os:tol_oe]
        tol_tn = tol_m.group(0)
        tol_hit_rule = tol_active_map.get(tol_tn)
        if tol_hit_rule is None:
            for tol_sk in sorted(tol_active_map, key=lambda k: (-len(k), k)):
                if tol_sk in tol_tn:
                    tol_hit_rule = tol_active_map[tol_sk]
                    break
        if tol_hit_rule is not None:
            _, tol_cn, _ = tol_project_nfkc_offsets(tol_hit_rule.tol_canon_dst)
            tol_rw = tol_cn.strip()
            tol_rid = tol_hit_rule.tol_rule_id
        else:
            tol_rw = tol_tn
            tol_rid = ""
        tol_tok_spans.append(
            AppealLaneTokenSpan(
                tol_surface=tol_surf,
                tol_normalized=tol_tn,
                tol_orig_start=tol_os,
                tol_orig_end=tol_oe,
                tol_rewritten=tol_rw,
                tol_rule_id=tol_rid,
            )
        )
        tol_parts.append(tol_rw)
        for tol_w in tol_rw.split():
            if tol_w and tol_w not in tol_seen:
                tol_seen.add(tol_w)
                tol_exp.append(tol_w)
        if tol_tn and tol_tn not in tol_seen:
            tol_seen.add(tol_tn)
            tol_exp.append(tol_tn)

    return tol_norm_txt, " ".join(tol_parts), tol_tok_spans, tol_exp


def tol_merge_dialog_context(tol_cur_terms: List[str], tol_history: List[str]) -> Tuple[str, ...]:
    tol_extra: List[str] = []
    for tol_hint in tol_history[:2]:
        tol_clean = tol_hint.strip()
        if tol_clean and tol_clean not in tol_cur_terms:
            tol_extra.append(tol_clean)
    return tuple(tol_extra)

