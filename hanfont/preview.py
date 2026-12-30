"""SVG and PNG specimen / 米字格 preview generator."""

from __future__ import annotations

import html
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from hanfont.compiler import compile_project
from hanfont.project import FontProject, GlyphRecord
from hanfont.strokes import contours_to_svg_path, render_strokes_to_contours
from hanfont.svg_import import svg_paths_to_contours


def glyph_to_svg_path_design(project: FontProject, rec: GlyphRecord) -> str:
    """Render glyph into top-down 1000x1000 SVG path string."""
    if rec.mode == "svg":
        contours = svg_paths_to_contours(
            rec.svg_paths,
            rec.svg_viewbox,
            style=project.style,
            advance_width=rec.advance_width,
            to_font_upm=False,
        )
    else:
        contours = render_strokes_to_contours(
            rec.strokes,
            style=project.style,
            advance_width=rec.advance_width,
            to_font_upm=False,
            style_template=project.style_template,
        )
    return contours_to_svg_path(contours)


def render_specimen_svg(
    project: FontProject,
    text: str,
    show_grid: bool = True,
    cols: int = 6,
    cell_size: int = 160,
    bg_color: str = "#F7F4EE",
    ink_color: str = "#1C1B19",
) -> str:
    """Render a multi-character Chinese specimen sheet as standalone SVG."""
    chars = [ch for ch in text if ch != "\n"]
    if not chars:
        chars = list(project.glyphs.keys())[:12]

    cols = max(1, min(cols, len(chars)))
    rows = (len(chars) + cols - 1) // cols
    pad = 36
    header_h = 68
    gap = 14
    width = pad * 2 + cols * cell_size + (cols - 1) * gap
    height = pad * 2 + header_h + rows * cell_size + (rows - 1) * gap

    parts: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        f'<rect width="{width}" height="{height}" fill="{bg_color}"/>',
        f'<text x="{pad}" y="{pad + 24}" font-family="sans-serif" font-size="20" font-weight="600" fill="{ink_color}">'
        f'{html.escape(project.metadata.family_name_zh)} · {html.escape(project.metadata.family_name)}</text>',
        f'<text x="{pad}" y="{pad + 48}" font-family="monospace" font-size="12" fill="#6E685F">'
        f'preset={html.escape(project.style.preset)} | H={project.style.h_weight:.0f} V={project.style.v_weight:.0f} '
        f'serif={project.style.serif_size:.0f} face={project.style.face_ratio:.2f} '
        f'term={html.escape(project.style.terminal_family)}</text>',
    ]

    for idx, ch in enumerate(chars):
        r = idx // cols
        c = idx % cols
        gx = pad + c * (cell_size + gap)
        gy = pad + header_h + r * (cell_size + gap)
        rec = project.glyphs.get(ch)

        parts.append(f'<g transform="translate({gx},{gy})">')
        parts.append(
            f'<rect x="0" y="0" width="{cell_size}" height="{cell_size}" '
            f'fill="#FFFFFF" stroke="#D8D0C5" stroke-width="1" rx="4"/>'
        )
        if show_grid:
            mid = cell_size / 2.0
            inset = cell_size * (1.0 - project.style.face_ratio) * 0.5
            inner = cell_size * project.style.face_ratio
            parts.append(
                f'<line x1="{mid}" y1="0" x2="{mid}" y2="{cell_size}" stroke="#E8DFD3" stroke-dasharray="4 4"/>'
                f'<line x1="0" y1="{mid}" x2="{cell_size}" y2="{mid}" stroke="#E8DFD3" stroke-dasharray="4 4"/>'
                f'<line x1="0" y1="0" x2="{cell_size}" y2="{cell_size}" stroke="#F0EAE0" stroke-dasharray="3 5"/>'
                f'<line x1="{cell_size}" y1="0" x2="0" y2="{cell_size}" stroke="#F0EAE0" stroke-dasharray="3 5"/>'
                f'<rect x="{inset:.1f}" y="{inset:.1f}" width="{inner:.1f}" height="{inner:.1f}" '
                f'fill="none" stroke="#E5B8AE" stroke-width="0.8" stroke-dasharray="3 3"/>'
            )

        if rec is not None:
            d = glyph_to_svg_path_design(project, rec)
            scale = cell_size / 1000.0
            tx = (1000.0 - rec.advance_width) * 0.5 * scale
            if d:
                parts.append(
                    f'<g transform="translate({tx:.2f},0) scale({scale:.5f})">'
                    f'<path d="{d}" fill="{ink_color}" fill-rule="nonzero"/>'
                    f"</g>"
                )
        else:
            parts.append(
                f'<text x="{cell_size/2}" y="{cell_size/2 + 6}" text-anchor="middle" '
                f'font-family="monospace" font-size="13" fill="#B83B2A">missing</text>'
            )

        parts.append(
            f'<text x="6" y="{cell_size - 6}" font-family="monospace" font-size="10" fill="#8C8378">'
            f'U+{ord(ch):04X}</text>'
        )
        parts.append("</g>")

    parts.append("</svg>")
    return "\n".join(parts)


def render_specimen_png(
    project: FontProject,
    text: str,
    out_png: Path | str,
    font_size: int = 96,
) -> Dict[str, Any]:
    """Compile temporary TTF and render specimen PNG via Pillow to verify binary output."""
    from PIL import Image, ImageDraw, ImageFont

    with tempfile.TemporaryDirectory(prefix="hanfont_prev_") as tmp:
        res = compile_project(project, formats=("ttf",), out_dir=tmp, allow_blank=True)
        import io
        ttf_path = res["outputs"]["ttf"]["path"]
        font = ImageFont.truetype(io.BytesIO(Path(ttf_path).read_bytes()), font_size)

        lines = text.splitlines() or [text]
        pad = 48
        line_h = int(font_size * 1.35)
        max_chars = max(len(ln) for ln in lines)
        img_w = max(640, pad * 2 + max_chars * int(font_size * 1.05))
        img_h = max(220, pad * 2 + 54 + len(lines) * line_h)

        img = Image.new("RGB", (img_w, img_h), "#F7F4EE")
        draw = ImageDraw.Draw(img)
        draw.text(
            (pad, pad),
            f"{project.metadata.family_name} ({project.style.preset}) | TTF Binary Render Check",
            fill="#6E685F",
        )
        y = pad + 44
        for ln in lines:
            draw.text((pad, y), ln, font=font, fill="#1C1B19")
            y += line_h

        dst = Path(out_png)
        dst.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(dst))
        return {"path": str(dst.resolve()), "width": img_w, "height": img_h}
