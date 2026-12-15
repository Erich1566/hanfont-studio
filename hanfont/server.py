"""Local HTTP server and REST API backing the interactive HanFont Web Studio (v1.0)."""

from __future__ import annotations

import json
import mimetypes
import sys as _sys
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from hanfont import __version__
from hanfont.compiler import compile_project
from hanfont.derive import derive_font
from hanfont.library import get_starter_glyphs
from hanfont.preview import glyph_to_svg_path_design
from hanfont.project import FontProject, GlyphRecord
from hanfont.strokes import (
    contours_to_svg_path,
    count_contour_nodes,
    render_strokes_to_contours,
    stroke_outline_rings,
)
from hanfont.stroke_templates import (
    apply_template_to_glyph,
    apply_template_to_project,
    delete_user_template,
    find_template,
    list_templates,
    save_user_template,
)
from hanfont.styles import STYLE_PRESETS, FontStyle, get_preset
from hanfont.svg_import import svg_paths_to_design_rings
from hanfont.vision import decode_base64_image, extract_style_template_from_image, trace_glyphs_from_image


def _resolve_web_dir() -> Path:
    meipass = getattr(_sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "hanfont" / "web"
    return Path(__file__).parent / "web"


WEB_DIR = _resolve_web_dir()


class _ProjectSession:
    """Thread-safe in-memory project & SVG path cache backed by disk."""

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = Path(project_dir)
        self.lock = threading.RLock()
        self._proj: Optional[FontProject] = None
        self._svg_cache: Dict[str, str] = {}

    def get(self, force_reload: bool = False) -> FontProject:
        with self.lock:
            if self._proj is None or force_reload:
                self._proj = FontProject.load(self.project_dir)
                self._svg_cache.clear()
            return self._proj

    def invalidate_all(self) -> None:
        with self.lock:
            self._svg_cache.clear()

    def invalidate_char(self, ch: str) -> None:
        with self.lock:
            self._svg_cache.pop(ch, None)

    def svg_path_for(self, proj: FontProject, rec: GlyphRecord) -> str:
        with self.lock:
            hit = self._svg_cache.get(rec.char)
            if hit is not None:
                return hit
            d = glyph_to_svg_path_design(proj, rec)
            self._svg_cache[rec.char] = d
            return d


def create_studio_handler(project_dir: Path):
    """Build an HTTP handler class bound to a specific FontProject directory."""
    session = _ProjectSession(project_dir)

    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, payload: Dict[str, Any], status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            try:
                if path in ("/", "/index.html"):
                    html_bytes = (WEB_DIR / "index.html").read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html_bytes)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(html_bytes)
                    return

                if path == "/api/project":
                    with session.lock:
                        proj = session.get()
                        glyph_list = []
                        for rec in sorted(proj.glyphs.values(), key=lambda r: r.codepoint):
                            glyph_list.append(
                                {
                                    "char": rec.char,
                                    "codepoint": rec.codepoint,
                                    "unicode": f"U+{rec.codepoint:04X}",
                                    "mode": rec.mode,
                                    "advance_width": rec.advance_width,
                                    "stroke_count": len(rec.strokes),
                                    "svg_path": session.svg_path_for(proj, rec),
                                }
                            )
                        self._send_json(
                            {
                                "ok": True,
                                "version": __version__,
                                "metadata": proj.metadata.to_dict(),
                                "style": proj.style.to_dict(),
                                "style_template": proj.style_template,
                                "presets": STYLE_PRESETS,
                                "glyphs": glyph_list,
                            }
                        )
                    return

                if path == "/api/glyph":
                    ch = qs.get("char", [""])[0]
                    with session.lock:
                        proj = session.get()
                        rec = proj.glyphs.get(ch)
                        if rec is None:
                            self._send_json({"ok": False, "error": f"Glyph '{ch}' not found"}, status=404)
                            return
                        svg_d = session.svg_path_for(proj, rec)
                        node_stats = None
                        if rec.mode == "strokes":
                            cts = render_strokes_to_contours(
                                rec.strokes,
                                style=proj.style,
                                advance_width=rec.advance_width,
                                to_font_upm=False,
                                style_template=proj.style_template,
                            )
                            node_stats = count_contour_nodes(cts)
                        self._send_json(
                            {
                                "ok": True,
                                "glyph": rec.to_dict(),
                                "svg_path": svg_d,
                                "node_stats": node_stats,
                            }
                        )
                    return

                if path == "/api/specimen-paths":
                    text = qs.get("text", ["永明汉字造设计韵"])[0]
                    with session.lock:
                        proj = session.get()
                        items = []
                        for ch in text:
                            if ch == "\n":
                                continue
                            rec = proj.glyphs.get(ch)
                            items.append(
                                {
                                    "char": ch,
                                    "found": rec is not None,
                                    "advance_width": rec.advance_width if rec else 1000,
                                    "svg_path": session.svg_path_for(proj, rec) if rec else "",
                                }
                            )
                        self._send_json({"ok": True, "items": items})
                    return

                if path == "/api/stroke-templates":
                    with session.lock:
                        self._send_json({"ok": True, **list_templates(session.get())})
                    return

                if path.startswith("/api/dist/"):
                    fname = Path(path.replace("/api/dist/", "")).name
                    fpath = project_dir / FontProject.BUILD_DIR / fname
                    if not fpath.exists():
                        self._send_json({"ok": False, "error": "Compiled file not found"}, status=404)
                        return
                    data = fpath.read_bytes()
                    ctype = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                    if fname.endswith(".woff2"):
                        ctype = "font/woff2"
                    elif fname.endswith(".ttf"):
                        ctype = "font/ttf"
                    elif fname.endswith(".otf"):
                        ctype = "font/otf"
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return

                self._send_json({"ok": False, "error": f"Not found: {path}"}, status=404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=500)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()

                with session.lock:
                    proj = session.get()

                    if path == "/api/preview-strokes":
                        strokes = list(body.get("strokes", []))
                        adv = float(body.get("advance_width", 1000))
                        contours = render_strokes_to_contours(
                            strokes,
                            style=proj.style,
                            advance_width=adv,
                            to_font_upm=False,
                            style_template=proj.style_template,
                        )
                        self._send_json(
                            {
                                "ok": True,
                                "svg_path": contours_to_svg_path(contours),
                                "node_stats": count_contour_nodes(contours),
                            }
                        )
                        return

                    if path == "/api/stroke-outline":
                        st = body.get("stroke")
                        if not isinstance(st, dict):
                            raise ValueError("Provide 'stroke' object")
                        samples = int(body.get("samples", 20))
                        rings = stroke_outline_rings(st, style=proj.style, samples_per_ring=samples)
                        self._send_json({"ok": True, "rings": rings})
                        return

                    if path == "/api/glyph/delete":
                        ch = str(body.get("char", ""))
                        if not ch:
                            raise ValueError("Provide 'char' to delete")
                        removed = proj.delete_glyph(ch)
                        session.invalidate_char(ch)
                        self._send_json({"ok": True, "deleted": removed, "char": ch})
                        return

                    if path == "/api/glyph/convert-svg":
                        ch = str(body.get("char", ""))
                        rec = proj.glyphs.get(ch)
                        if rec is None:
                            raise ValueError(f"Glyph '{ch}' not found")
                        if rec.mode != "svg":
                            raise ValueError(f"Glyph '{ch}' is not svg mode")
                        rings = svg_paths_to_design_rings(rec.svg_paths, rec.svg_viewbox)
                        polygon_strokes = [
                            {"type": "polygon", "points": [[float(x), float(y)] for x, y in ring], "weight": 1.0}
                            for ring in rings
                        ]
                        if not polygon_strokes:
                            raise ValueError("No editable outlines found")
                        new_rec = GlyphRecord(
                            char=rec.char,
                            codepoint=rec.codepoint,
                            advance_width=rec.advance_width,
                            mode="strokes",
                            strokes=polygon_strokes,
                            svg_paths=[],
                            svg_viewbox=rec.svg_viewbox,
                            tags=list(rec.tags) + ["traced-outline"],
                        )
                        proj.put_glyph(new_rec)
                        session.invalidate_char(ch)
                        self._send_json(
                            {
                                "ok": True,
                                "glyph": new_rec.to_dict(),
                                "svg_path": session.svg_path_for(proj, new_rec),
                                "stroke_count": len(polygon_strokes),
                            }
                        )
                        return

                    if path == "/api/stroke-templates":
                        action = str(body.get("action", ""))
                        if action == "save":
                            st = body.get("stroke")
                            if not isinstance(st, dict) or not st.get("type"):
                                raise ValueError("Provide a stroke object with 'type'")
                            entry = save_user_template(
                                proj,
                                str(body.get("key", "")),
                                str(body.get("name_zh", "")),
                                st,
                            )
                            self._send_json({"ok": True, "saved": entry})
                            return
                        if action == "delete":
                            removed = delete_user_template(proj, str(body.get("key", "")))
                            self._send_json({"ok": True, "deleted": removed})
                            return
                        if action == "apply_project":
                            key = str(body.get("key", ""))
                            st = body.get("stroke")
                            tpl_stroke = st if isinstance(st, dict) and st.get("type") else find_template(proj, key)["stroke"]
                            summary = apply_template_to_project(proj, tpl_stroke)
                            session.invalidate_all()
                            self._send_json({"ok": True, "summary": summary})
                            return
                        if action == "apply":
                            tpl = find_template(proj, str(body.get("key", "")))
                            results = []
                            chars = body.get("chars")
                            targets = (
                                [str(c) for c in chars]
                                if isinstance(chars, list) and chars
                                else [str(body.get("char", ""))]
                            )
                            stroke_index = body.get("stroke_index")
                            all_type = bool(body.get("all_type", False))
                            for ch in targets:
                                rec = proj.glyphs.get(ch)
                                if rec is None:
                                    raise ValueError(f"Glyph '{ch}' not found")
                                new_strokes, n = apply_template_to_glyph(
                                    rec,
                                    tpl["stroke"],
                                    stroke_index=int(stroke_index) if stroke_index is not None else None,
                                    all_type=all_type,
                                )
                                rec.strokes = new_strokes
                                proj.put_glyph(rec)
                                session.invalidate_char(ch)
                                results.append(
                                    {
                                        "char": ch,
                                        "replaced": n,
                                        "stroke_count": len(new_strokes),
                                        "svg_path": session.svg_path_for(proj, rec),
                                    }
                                )
                            self._send_json(
                                {
                                    "ok": True,
                                    "results": results,
                                    "glyph": proj.glyphs[targets[0]].to_dict() if targets else None,
                                }
                            )
                            return
                        raise ValueError("action must be one of: save, delete, apply, apply_project")

                    if path == "/api/style":
                        if "preset" in body and len(body) == 1:
                            proj.style = get_preset(body["preset"])
                        else:
                            proj.style = proj.style.updated(**body)
                        proj.save()
                        session.invalidate_all()
                        self._send_json({"ok": True, "style": proj.style.to_dict()})
                        return

                    if path == "/api/style-template/clear":
                        proj.set_style_template(None)
                        session.invalidate_all()
                        self._send_json({"ok": True, "style_template": None})
                        return

                    if path in ("/api/master/from-image", "/api/master/extract-template"):
                        raw_b64 = str(body.get("image_base64", ""))
                        if not raw_b64:
                            raise ValueError("Missing image_base64 payload")
                        img_bytes = decode_base64_image(raw_b64)
                        expected = body.get("expected_chars")
                        analysis = extract_style_template_from_image(
                            image_bytes=img_bytes,
                            expected_chars=int(expected) if expected else None,
                        )
                        if body.get("apply", True):
                            proj.style = FontStyle.from_dict(analysis["style"])
                            proj.set_style_template(analysis.get("style_template"))
                            session.invalidate_all()
                        self._send_json(
                            {
                                "ok": True,
                                "analysis": analysis,
                                "style": proj.style.to_dict(),
                                "style_template": proj.style_template,
                            }
                        )
                        return

                    if path == "/api/glyph/from-image":
                        raw_b64 = str(body.get("image_base64", ""))
                        chars = str(body.get("chars", "")).strip()
                        if not raw_b64 or not chars:
                            raise ValueError("Provide both image_base64 and chars")
                        img_bytes = decode_base64_image(raw_b64)
                        simplify = float(body.get("simplify", 1.6))
                        smooth = float(body.get("smooth", 0.22))
                        records = trace_glyphs_from_image(
                            chars=chars, image_bytes=img_bytes, simplify=simplify, smooth=smooth
                        )
                        proj.put_glyphs(records)
                        saved = []
                        for rec in records:
                            session.invalidate_char(rec.char)
                            saved.append(
                                {
                                    "char": rec.char,
                                    "unicode": f"U+{rec.codepoint:04X}",
                                    "contour_count": len(rec.svg_paths),
                                    "svg_path": session.svg_path_for(proj, rec),
                                }
                            )
                        self._send_json({"ok": True, "added": saved})
                        return

                    if path == "/api/metadata":
                        for k in ("family_name", "family_name_zh", "style_name", "designer", "version"):
                            if k in body and body[k]:
                                setattr(proj.metadata, k, str(body[k]))
                        proj.save()
                        self._send_json({"ok": True, "metadata": proj.metadata.to_dict()})
                        return

                    if path == "/api/glyph":
                        ch = str(body.get("char", ""))
                        if len(ch) != 1:
                            raise ValueError("'char' must be a single character")
                        rec = GlyphRecord(
                            char=ch,
                            codepoint=ord(ch),
                            advance_width=int(body.get("advance_width", 1000)),
                            mode=str(body.get("mode", "strokes")),
                            strokes=list(body.get("strokes", [])),
                            svg_paths=list(body.get("svg_paths", [])),
                            svg_viewbox=list(body.get("svg_viewbox", [0.0, 0.0, 1000.0, 1000.0])),
                            tags=list(body.get("tags", [])),
                        )
                        proj.put_glyph(rec)
                        session.invalidate_char(ch)
                        self._send_json(
                            {
                                "ok": True,
                                "glyph": rec.to_dict(),
                                "svg_path": session.svg_path_for(proj, rec),
                            }
                        )
                        return

                    if path == "/api/seed":
                        to_add = [rec for rec in get_starter_glyphs() if rec.char not in proj.glyphs]
                        added = proj.put_glyphs(to_add)
                        session.invalidate_all()
                        self._send_json({"ok": True, "added": added, "glyph_count": len(proj.glyphs)})
                        return

                    if path == "/api/derive":
                        base_font = str(body.get("base_font", "")).strip()
                        if not base_font:
                            raise ValueError("Provide base_font path")
                        default_ext = Path(base_font).suffix.lower() if Path(base_font).suffix.lower() in (".ttf", ".otf", ".woff2") else ".ttf"
                        out_name = str(body.get("out_name", f"derived{default_ext}")).strip() or f"derived{default_ext}"
                        out_path = project_dir / FontProject.BUILD_DIR / Path(out_name).name
                        res = derive_font(
                            base_font_path=base_font,
                            out_path=out_path,
                            text=body.get("text") or None,
                            scale_x=float(body.get("scale_x", 1.0)),
                            scale_y=float(body.get("scale_y", 1.0)),
                            slant_deg=float(body.get("slant_deg", 0.0)),
                            offset_y=float(body.get("offset_y", 0.0)),
                            tracking=int(body.get("tracking", 0)),
                            family_name=body.get("family_name") or proj.metadata.family_name,
                            override_project=proj if body.get("merge_project", True) else None,
                        )
                        self._send_json(
                            {
                                "ok": True,
                                "derive": res,
                                "download": f"/api/dist/{out_path.name}",
                            }
                        )
                        return

                    if path == "/api/build":
                        formats = body.get("formats", ["ttf", "otf", "woff2"])
                        result = compile_project(proj, formats=formats)
                        downloads = {
                            fmt: f"/api/dist/{Path(info['path']).name}"
                            for fmt, info in result["outputs"].items()
                        }
                        self._send_json({"ok": True, "build": result, "downloads": downloads})
                        return

                    self._send_json({"ok": False, "error": f"Unknown endpoint: {path}"}, status=404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)

    return StudioHandler


def serve_studio(project_dir: Path | str, host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the local Font Design Studio HTTP server."""
    proj_path = Path(project_dir).resolve()
    FontProject.load(proj_path)
    handler = create_studio_handler(proj_path)
    server = ThreadingHTTPServer((host, port), handler)
    print(f"HanFont Studio v{__version__} running at http://{host}:{port}/  (project: {proj_path})")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
