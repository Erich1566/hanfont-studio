"""Basic-stroke skeleton templates & style template persistence.

v1.0 improvements:
- Anchor-to-anchor (p0, p1) similarity transform (scale + rotate + translate) so
  applying a template to a single stroke, all matching strokes in a glyph, or
  the entire font project preserves each target stroke's exact length, angle,
  and proportions while transferring the template's calligraphic gesture.
- Project-level `style_template.json` persistence for image-extracted width
  profiles and stroke DNA.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from hanfont.project import FontProject, GlyphRecord

# ---------------------------------------------------------------------------
# Built-in basic-stroke templates (1000x1000 design grid, clean minimal nodes)
# ---------------------------------------------------------------------------

BUILTIN_TEMPLATES: List[Dict[str, Any]] = [
    {
        "key": "heng", "name_zh": "横", "desc": "标准长横：自动响应字风衬线与拱势",
        "stroke": {"type": "heng", "p0": [200, 500], "p1": [800, 500], "weight": 1.0, "serif": True},
    },
    {
        "key": "shu", "name_zh": "竖", "desc": "垂露竖：端正挺拔，自动响应字风弓背",
        "stroke": {"type": "shu", "p0": [500, 160], "p1": [500, 840], "weight": 1.0, "end": "chuilu"},
    },
    {
        "key": "pie", "name_zh": "撇", "desc": "长撇：单控点流畅弧势，尾段自然出锋",
        "stroke": {"type": "pie", "p0": [520, 240], "c1": [390, 560], "p1": [180, 840], "weight": 1.0},
    },
    {
        "key": "na", "name_zh": "捺", "desc": "斜捺：下腹弧 c1 + 独立捺脚 foot",
        "stroke": {"type": "na", "p0": [480, 300], "c1": [640, 630], "p1": [820, 820], "foot": [875, 814], "weight": 1.0},
    },
    {
        "key": "dian", "name_zh": "点", "desc": "右点：起笔入锋，收笔饱满",
        "stroke": {"type": "dian", "p0": [440, 160], "p1": [560, 280], "weight": 1.0},
    },
    {
        "key": "ti", "name_zh": "提", "desc": "上挑：起笔顿按，右上出锋",
        "stroke": {"type": "ti", "p0": [300, 640], "p1": [700, 420], "weight": 1.0},
    },
    {
        "key": "hengzhe", "name_zh": "横折", "desc": "一体单轮廓横折：自动适配外扩折肩或圆转",
        "stroke": {"type": "hengzhe", "p0": [240, 260], "p1": [760, 260], "p2": [760, 740], "weight": 1.0},
    },
    {
        "key": "shuzhe", "name_zh": "竖折", "desc": "一体单轮廓竖折：竖段转横段",
        "stroke": {"type": "shuzhe", "p0": [320, 200], "p1": [320, 720], "p2": [740, 720], "weight": 1.0},
    },
    {
        "key": "shugou", "name_zh": "竖钩", "desc": "竖身 + 左向钩锋 hook",
        "stroke": {"type": "shugou", "p0": [520, 180], "p1": [520, 840], "hook": [410, 775], "weight": 1.0},
    },
    {
        "key": "henggou", "name_zh": "横钩", "desc": "横段 + 俯钩 hook",
        "stroke": {"type": "henggou", "p0": [240, 300], "p1": [760, 300], "hook": [700, 405], "weight": 1.0},
    },
    {
        "key": "hengzhegou", "name_zh": "横折钩", "desc": "一体单轮廓横折钩 + 折肩 + 钩锋",
        "stroke": {"type": "hengzhegou", "p0": [280, 240], "p1": [720, 240], "p2": [720, 780], "hook": [615, 720], "weight": 1.0},
    },
    {
        "key": "shuwangou", "name_zh": "竖弯钩", "desc": "圆转弯 + 上挑钩",
        "stroke": {"type": "shuwangou", "p0": [420, 180], "p1": [420, 720], "p2": [800, 720], "hook": [805, 605], "weight": 1.0},
    },
    {
        "key": "xiegou", "name_zh": "斜钩", "desc": "戈钩：弧势 c1 + 上挑钩锋",
        "stroke": {"type": "xiegou", "p0": [540, 200], "c1": [560, 560], "p1": [760, 790], "hook": [775, 665], "weight": 1.0},
    },
]

_POINT_KEYS = ("p0", "c0", "c1", "c2", "p1", "p2", "hook", "foot")


# ---------------------------------------------------------------------------
# User stroke template & extracted style template persistence
# ---------------------------------------------------------------------------

def _templates_file(project: FontProject) -> Path:
    return project.root / "templates.json"


def _style_template_file(project: FontProject) -> Path:
    return project.root / "style_template.json"


def load_style_template(project: FontProject) -> Optional[Dict[str, Any]]:
    sf = _style_template_file(project)
    if not sf.exists():
        return None
    try:
        raw = json.loads(sf.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except (json.JSONDecodeError, OSError):
        return None


def save_style_template(project: FontProject, template: Dict[str, Any]) -> Dict[str, Any]:
    project.root.mkdir(parents=True, exist_ok=True)
    sf = _style_template_file(project)
    tmp = sf.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(sf)
    return template


def load_user_templates(project: FontProject) -> Dict[str, Dict[str, Any]]:
    tf = _templates_file(project)
    if not tf.exists():
        return {}
    try:
        raw = json.loads(tf.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict) and isinstance(v.get("stroke"), dict):
                out[str(k)] = v
    return out


def _write_user_templates(project: FontProject, templates: Dict[str, Dict[str, Any]]) -> None:
    project.root.mkdir(parents=True, exist_ok=True)
    tf = _templates_file(project)
    tmp = tf.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(templates, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(tf)


def _compute_polygon_anchors(
    points: List[List[float]],
    target_type: Optional[str] = None,
) -> Tuple[List[float], List[float]]:
    """Compute canonical principal-axis start/end anchors (p0, p1) for a vectorized polygon outline."""
    pts = [(float(p[0]), float(p[1])) for p in points if _is_pt(p)]
    if len(pts) < 2:
        return ([200.0, 500.0], [800.0, 500.0])

    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    sxx = sum((p[0] - cx) ** 2 for p in pts)
    syy = sum((p[1] - cy) ** 2 for p in pts)
    sxy = sum((p[0] - cx) * (p[1] - cy) for p in pts)

    # Principal eigenvector of 2x2 covariance matrix
    theta = 0.5 * math.atan2(2.0 * sxy, sxx - syy)
    vx, vy = math.cos(theta), math.sin(theta)

    # Orient principal axis consistently with Chinese stroke writing direction
    tt = (target_type or "").lower()
    if tt in ("heng", "ti", "henggou", "hengzhe", "hengzhegou"):
        if vx < 0:
            vx, vy = -vx, -vy
    elif tt in ("shu", "shugou", "shuzhe", "shuwangou"):
        if vy < 0:
            vx, vy = -vx, -vy
    elif tt == "pie":
        # Top-right to bottom-left: prefer vy > 0 (or vx < 0)
        if vy < 0 or (abs(vy) < 0.2 and vx > 0):
            vx, vy = -vx, -vy
    elif tt in ("na", "dian", "xiegou"):
        # Top-left to bottom-right: prefer vx + vy > 0
        if (vx + vy) < 0:
            vx, vy = -vx, -vy
    else:
        # Default natural direction: left-to-right if mostly horizontal, else top-to-bottom
        if abs(vx) >= abs(vy):
            if vx < 0:
                vx, vy = -vx, -vy
        elif vy < 0:
            vx, vy = -vx, -vy

    projs = [(p[0] - cx) * vx + (p[1] - cy) * vy for p in pts]
    t_min, t_max = min(projs), max(projs)
    p0 = [round(cx + vx * t_min, 1), round(cy + vy * t_min, 1)]
    p1 = [round(cx + vx * t_max, 1), round(cy + vy * t_max, 1)]
    return p0, p1


def _polygon_preview_svg(points: List[List[float]], box_size: float = 100.0, pad: float = 10.0) -> str:
    """Build a normalized mini SVG path `d` in 0..box_size for UI thumbnail previews."""
    pts = [(float(p[0]), float(p[1])) for p in points if _is_pt(p)]
    if len(pts) < 3:
        return ""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    w = max(1.0, max_x - min_x)
    h = max(1.0, max_y - min_y)
    inner = box_size - 2.0 * pad
    scale = min(inner / w, inner / h)
    ox = (box_size - w * scale) * 0.5
    oy = (box_size - h * scale) * 0.5
    mapped = [((x - min_x) * scale + ox, (y - min_y) * scale + oy) for x, y in pts]
    parts = [f"M {mapped[0][0]:.1f} {mapped[0][1]:.1f}"]
    for x, y in mapped[1:]:
        parts.append(f"L {x:.1f} {y:.1f}")
    parts.append("Z")
    return " ".join(parts)


def save_user_template(
    project: FontProject,
    key: str,
    name_zh: str,
    stroke: Dict[str, Any],
    target_type: Optional[str] = None,
    desc: Optional[str] = None,
) -> Dict[str, Any]:
    key = str(key).strip()
    if not key:
        raise ValueError("Template key must not be empty")
    if not isinstance(stroke, dict) or not stroke.get("type"):
        raise ValueError("Stroke payload must be an object with a 'type' field")

    st_copy = json.loads(json.dumps(stroke, ensure_ascii=False))
    st_type = str(st_copy.get("type", "")).lower()
    eff_target = str(target_type or st_copy.get("base_type") or st_type).strip().lower()
    preview_svg = ""
    node_count = 0

    if st_type == "polygon" and isinstance(st_copy.get("points"), list) and len(st_copy["points"]) >= 3:
        node_count = len(st_copy["points"])
        if eff_target and eff_target != "polygon":
            st_copy["base_type"] = eff_target
        if not (_is_pt(st_copy.get("p0")) and _is_pt(st_copy.get("p1"))):
            ap0, ap1 = _compute_polygon_anchors(st_copy["points"], target_type=eff_target)
            st_copy["p0"] = ap0
            st_copy["p1"] = ap1
        preview_svg = _polygon_preview_svg(st_copy["points"])
        default_desc = f"矢量化轮廓模板 · {node_count} 节点（可相似缩放套用）"
    else:
        default_desc = "用户自定义参数模板"

    entry = {
        "key": key,
        "name_zh": str(name_zh or key).strip() or key,
        "target_type": eff_target or st_type,
        "node_count": node_count,
        "preview_svg": preview_svg,
        "desc": str(desc).strip() if desc else default_desc,
        "stroke": st_copy,
    }
    templates = load_user_templates(project)
    templates[key] = entry
    _write_user_templates(project, templates)
    return entry


def delete_user_template(project: FontProject, key: str) -> bool:
    templates = load_user_templates(project)
    if key not in templates:
        return False
    del templates[key]
    _write_user_templates(project, templates)
    return True


def list_templates(project: Optional[FontProject] = None) -> Dict[str, Any]:
    builtin = [json.loads(json.dumps(t, ensure_ascii=False)) for t in BUILTIN_TEMPLATES]
    user: List[Dict[str, Any]] = []
    if project is not None:
        for k, v in load_user_templates(project).items():
            item = dict(v)
            item.setdefault("key", k)
            user.append(item)
    return {"builtin": builtin, "user": user}


def find_template(project: Optional[FontProject], key: str) -> Dict[str, Any]:
    for t in BUILTIN_TEMPLATES:
        if t["key"] == key:
            return json.loads(json.dumps(t, ensure_ascii=False))
    if project is not None:
        hit = load_user_templates(project).get(key)
        if hit is not None:
            return dict(hit)
    raise KeyError(f"Template '{key}' not found (neither builtin nor user templates)")


# ---------------------------------------------------------------------------
# Similarity-preserving template mapping (anchor-to-anchor scale + rotate)
# ---------------------------------------------------------------------------

def _is_pt(v: Any) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(c, (int, float)) for c in v)


def _similarity_map_point(
    pt: List[float],
    src_a: List[float],
    src_b: List[float],
    dst_a: List[float],
    dst_b: List[float],
) -> List[float]:
    """Map `pt` via the 2D similarity transform carrying (src_a -> dst_a, src_b -> dst_b)."""
    svx, svy = src_b[0] - src_a[0], src_b[1] - src_a[1]
    dvx, dvy = dst_b[0] - dst_a[0], dst_b[1] - dst_a[1]
    s_len2 = svx * svx + svy * svy
    if s_len2 < 1e-4:
        return [round(pt[0] + (dst_a[0] - src_a[0]), 1), round(pt[1] + (dst_a[1] - src_a[1]), 1)]
    # Express (pt - src_a) in local orthonormal basis of (svx, svy)
    px, py = pt[0] - src_a[0], pt[1] - src_a[1]
    u = (px * svx + py * svy) / s_len2
    v = (-px * svy + py * svx) / s_len2
    # Reconstruct in target basis (dvx, dvy)
    nx = dst_a[0] + u * dvx - v * dvy
    ny = dst_a[1] + u * dvy + v * dvx
    return [round(nx, 1), round(ny, 1)]


def _target_anchor_pair(stroke: Dict[str, Any], preferred_type: Optional[str] = None) -> Optional[Tuple[List[float], List[float]]]:
    """Extract canonical (p0, p1) span from either a parametric stroke or a polygon outline."""
    if _is_pt(stroke.get("p0")) and _is_pt(stroke.get("p2")):
        return ([float(c) for c in stroke["p0"]], [float(c) for c in stroke["p2"]])
    if _is_pt(stroke.get("p0")) and _is_pt(stroke.get("p1")):
        return ([float(c) for c in stroke["p0"]], [float(c) for c in stroke["p1"]])
    if str(stroke.get("type", "")).lower() == "polygon" and isinstance(stroke.get("points"), list) and len(stroke["points"]) >= 3:
        return _compute_polygon_anchors(stroke["points"], target_type=preferred_type or stroke.get("base_type"))
    return None


def _template_match_type(template_stroke: Dict[str, Any]) -> str:
    bt = str(template_stroke.get("base_type", "")).strip().lower()
    if bt and bt != "polygon":
        return bt
    return str(template_stroke.get("type", "")).strip().lower()


def _stroke_matches_type(stroke: Dict[str, Any], match_type: str) -> bool:
    st_type = str(stroke.get("type", "")).strip().lower()
    st_base = str(stroke.get("base_type", "")).strip().lower()
    return st_type == match_type or (bool(st_base) and st_base == match_type)


def _map_template_to_target(template_stroke: Dict[str, Any], target_stroke: Dict[str, Any]) -> Dict[str, Any]:
    """Transfer a template stroke's gesture/style (parametric OR vectorized polygon outline)
    onto a target stroke while preserving the target's anchor span and weight."""
    merged = json.loads(json.dumps(template_stroke, ensure_ascii=False))
    merged["weight"] = target_stroke.get("weight", template_stroke.get("weight", 1.0))
    if "serif" in target_stroke and "serif" not in template_stroke:
        merged["serif"] = target_stroke["serif"]
    if "end" in target_stroke and "end" not in template_stroke:
        merged["end"] = target_stroke["end"]

    # Polygon outline template (e.g. saved from vectorized ancient-book glyph or custom-node stroke)
    if str(template_stroke.get("type", "")).lower() == "polygon" and isinstance(template_stroke.get("points"), list):
        match_type = _template_match_type(template_stroke)
        src_pair = _target_anchor_pair(template_stroke, preferred_type=match_type)
        dst_pair = _target_anchor_pair(target_stroke, preferred_type=match_type)
        if src_pair and dst_pair:
            sp0, sp1 = src_pair
            dp0, dp1 = dst_pair
            merged["points"] = [
                _similarity_map_point([float(p[0]), float(p[1])], sp0, sp1, dp0, dp1)
                for p in template_stroke["points"]
                if _is_pt(p)
            ]
            merged["p0"] = [round(dp0[0], 1), round(dp0[1], 1)]
            merged["p1"] = [round(dp1[0], 1), round(dp1[1], 1)]
            target_bt = str(target_stroke.get("base_type") or target_stroke.get("type") or "").lower()
            if target_bt and target_bt != "polygon":
                merged["base_type"] = target_bt
            elif match_type and match_type != "polygon":
                merged["base_type"] = match_type
        return merged

    # Two-segment corner strokes (p0 -> p1 -> p2): map each segment independently!
    if _is_pt(template_stroke.get("p0")) and _is_pt(template_stroke.get("p1")) and _is_pt(template_stroke.get("p2")):
        if _is_pt(target_stroke.get("p0")) and _is_pt(target_stroke.get("p1")) and _is_pt(target_stroke.get("p2")):
            sp0, sp1, sp2 = [float(c) for c in template_stroke["p0"]], [float(c) for c in template_stroke["p1"]], [float(c) for c in template_stroke["p2"]]
            dp0, dp1, dp2 = [float(c) for c in target_stroke["p0"]], [float(c) for c in target_stroke["p1"]], [float(c) for c in target_stroke["p2"]]
            merged["p0"] = [round(dp0[0], 1), round(dp0[1], 1)]
            merged["p1"] = [round(dp1[0], 1), round(dp1[1], 1)]
            merged["p2"] = [round(dp2[0], 1), round(dp2[1], 1)]
            if _is_pt(template_stroke.get("c0")):
                merged["c0"] = _similarity_map_point([float(c) for c in template_stroke["c0"]], sp0, sp1, dp0, dp1)
            if _is_pt(template_stroke.get("c2")):
                merged["c2"] = _similarity_map_point([float(c) for c in template_stroke["c2"]], sp1, sp2, dp1, dp2)
            if _is_pt(template_stroke.get("hook")):
                merged["hook"] = _similarity_map_point([float(c) for c in template_stroke["hook"]], sp1, sp2, dp1, dp2)
            return merged

    # Standard single-span strokes (p0 -> p1)
    if _is_pt(template_stroke.get("p0")) and _is_pt(template_stroke.get("p1")) and _is_pt(target_stroke.get("p0")) and _is_pt(target_stroke.get("p1")):
        sp0 = [float(c) for c in template_stroke["p0"]]
        sp1 = [float(c) for c in template_stroke["p1"]]
        dp0 = [float(c) for c in target_stroke["p0"]]
        dp1 = [float(c) for c in target_stroke["p1"]]
        for k in _POINT_KEYS:
            if _is_pt(template_stroke.get(k)):
                merged[k] = _similarity_map_point([float(c) for c in template_stroke[k]], sp0, sp1, dp0, dp1)
        if isinstance(merged.get("outline"), list):
            for group in merged["outline"]:
                if isinstance(group, dict) and isinstance(group.get("points"), list):
                    group["points"] = [
                        _similarity_map_point([float(p[0]), float(p[1])], sp0, sp1, dp0, dp1)
                        for p in group["points"]
                        if _is_pt(p)
                    ]
        return merged

    # Fallback: simple p0 translation
    if _is_pt(template_stroke.get("p0")) and _is_pt(target_stroke.get("p0")):
        dx = float(target_stroke["p0"][0]) - float(template_stroke["p0"][0])
        dy = float(target_stroke["p0"][1]) - float(template_stroke["p0"][1])
        for k in _POINT_KEYS:
            if _is_pt(merged.get(k)):
                merged[k] = [round(float(merged[k][0]) + dx, 1), round(float(merged[k][1]) + dy, 1)]
    return merged


def apply_template_to_strokes(
    strokes: List[Dict[str, Any]],
    template_stroke: Dict[str, Any],
    stroke_index: Optional[int] = None,
    all_type: bool = False,
) -> Tuple[List[Dict[str, Any]], int]:
    """Apply a template stroke onto a stroke list with similarity-preserving alignment.

    - stroke_index given  -> replace that single stroke (span & weight preserved).
    - all_type=True       -> replace EVERY stroke of the same type (统一调整),
                             preserving each target stroke's length, angle & weight.
    - neither             -> append as a new stroke.
    """
    if not isinstance(strokes, list):
        raise ValueError("strokes must be a JSON array")
    new_list = [json.loads(json.dumps(s, ensure_ascii=False)) for s in strokes]
    match_type = _template_match_type(template_stroke)

    if stroke_index is not None:
        idx = int(stroke_index)
        if idx < 0 or idx >= len(new_list):
            raise ValueError(f"stroke_index {idx} out of range (0..{len(new_list) - 1})")
        new_list[idx] = _map_template_to_target(template_stroke, new_list[idx])
        return new_list, 1

    if all_type:
        count = 0
        for i, target in enumerate(new_list):
            if not _stroke_matches_type(target, match_type):
                continue
            new_list[i] = _map_template_to_target(template_stroke, target)
            count += 1
        if count == 0:
            raise ValueError(f"No strokes of type '{match_type}' found to replace")
        return new_list, count

    new_list.append(json.loads(json.dumps(template_stroke, ensure_ascii=False)))
    return new_list, 0


def apply_template_to_glyph(
    rec: GlyphRecord,
    template_stroke: Dict[str, Any],
    stroke_index: Optional[int] = None,
    all_type: bool = False,
) -> Tuple[List[Dict[str, Any]], int]:
    if rec.mode != "strokes":
        raise ValueError(f"Glyph '{rec.char}' is svg mode; convert to editable outline first")
    return apply_template_to_strokes(rec.strokes, template_stroke, stroke_index, all_type)


def apply_template_to_project(
    project: FontProject,
    template_stroke: Dict[str, Any],
) -> Dict[str, Any]:
    """Sync a stroke template across ALL stroke-mode glyphs in the entire font project."""
    tpl_type = _template_match_type(template_stroke)
    updated_chars: List[str] = []
    total_strokes = 0
    changed_records: List[GlyphRecord] = []
    for ch, rec in project.glyphs.items():
        if rec.mode != "strokes":
            continue
        if not any(_stroke_matches_type(s, tpl_type) for s in rec.strokes):
            continue
        new_strokes, count = apply_template_to_strokes(rec.strokes, template_stroke, all_type=True)
        if count > 0:
            rec.strokes = new_strokes
            changed_records.append(rec)
            updated_chars.append(ch)
            total_strokes += count
    if changed_records:
        if hasattr(project, "put_glyphs"):
            project.put_glyphs(changed_records)
        else:
            for r in changed_records:
                project.put_glyph(r)
    return {
        "stroke_type": tpl_type,
        "updated_glyphs": len(updated_chars),
        "updated_strokes": total_strokes,
        "chars": "".join(updated_chars),
    }
