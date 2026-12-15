"""PDF and Webpage source capture utilities for HanFont Studio v1.1.

Provides deterministic, high-DPI PDF page rendering (pypdfium2 -> PyMuPDF -> pdf2image)
and local headless browser webpage screenshot capture (Edge/Chrome/Chromium -> Playwright)
so both Web Studio users and AI Agents can preview and crop characters directly from
PDFs and webpages without writing ad-hoc scripts.
"""

from __future__ import annotations

import base64
import io
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image


def decode_base64_payload(data_url_or_b64: str) -> bytes:
    """Decode raw base64 or a `data:<mime>;base64,...` string into bytes."""
    s = data_url_or_b64.strip()
    if "," in s and s.startswith("data:"):
        s = s.split(",", 1)[1]
    return base64.b64decode(s)


def encode_png_data_url(png_bytes: bytes) -> str:
    """Encode PNG bytes into a browser-ready data URL."""
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def _pil_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    if img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return buf.getvalue()


def _detect_pdf_backend() -> str:
    """Return the best available PDF rendering backend name."""
    try:
        import pypdfium2  # noqa: F401
        return "pypdfium2"
    except ImportError:
        pass
    try:
        import fitz  # noqa: F401
        return "pymupdf"
    except ImportError:
        pass
    try:
        import pdf2image  # noqa: F401
        return "pdf2image"
    except ImportError:
        pass
    raise RuntimeError(
        "No PDF rendering backend available. Install `pypdfium2` (recommended): pip install pypdfium2"
    )


def _read_pdf_bytes(pdf_path: Path | str | None = None, pdf_bytes: bytes | None = None) -> bytes:
    if pdf_bytes is not None:
        return pdf_bytes
    if pdf_path is not None:
        p = Path(pdf_path)
        if not p.exists():
            raise FileNotFoundError(f"PDF file not found: {p}")
        return p.read_bytes()
    raise ValueError("Provide either pdf_path or pdf_bytes")


def inspect_pdf(
    pdf_path: Path | str | None = None,
    pdf_bytes: bytes | None = None,
) -> Dict[str, Any]:
    """Inspect a PDF and return page count, page dimensions (in pt), and backend info."""
    raw = _read_pdf_bytes(pdf_path=pdf_path, pdf_bytes=pdf_bytes)
    backend = _detect_pdf_backend()
    pages: List[Dict[str, Any]] = []

    if backend == "pypdfium2":
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(raw)
        try:
            page_count = len(doc)
            for idx in range(page_count):
                w_pt, h_pt = doc.get_page_size(idx)
                pages.append(
                    {
                        "page": idx + 1,
                        "width_pt": round(float(w_pt), 1),
                        "height_pt": round(float(h_pt), 1),
                        "orientation": "portrait" if h_pt >= w_pt else "landscape",
                    }
                )
        finally:
            doc.close()
    elif backend == "pymupdf":
        import fitz

        doc = fitz.open(stream=raw, filetype="pdf")
        try:
            page_count = len(doc)
            for idx in range(page_count):
                rect = doc[idx].rect
                pages.append(
                    {
                        "page": idx + 1,
                        "width_pt": round(float(rect.width), 1),
                        "height_pt": round(float(rect.height), 1),
                        "orientation": "portrait" if rect.height >= rect.width else "landscape",
                    }
                )
        finally:
            doc.close()
    else:
        from pdf2image import pdfinfo_from_bytes

        info = pdfinfo_from_bytes(raw)
        page_count = int(info.get("Pages", 0))
        for idx in range(page_count):
            pages.append({"page": idx + 1, "width_pt": None, "height_pt": None, "orientation": "unknown"})

    return {
        "backend": backend,
        "page_count": page_count,
        "recommended_dpi": 250,
        "pages": pages,
    }


def render_pdf_page(
    pdf_path: Path | str | None = None,
    pdf_bytes: bytes | None = None,
    page: int = 1,
    dpi: int = 250,
) -> Dict[str, Any]:
    """Render a 1-indexed PDF page to crisp PNG bytes at the specified DPI.

    Returns dict with keys: `png_bytes`, `width`, `height`, `page`, `page_count`, `dpi`, `backend`.
    """
    raw = _read_pdf_bytes(pdf_path=pdf_path, pdf_bytes=pdf_bytes)
    dpi = int(max(72, min(600, dpi)))
    backend = _detect_pdf_backend()

    if backend == "pypdfium2":
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(raw)
        try:
            page_count = len(doc)
            if page < 1 or page > page_count:
                raise ValueError(f"Page {page} out of range (1..{page_count})")
            pdf_page = doc[page - 1]
            scale = dpi / 72.0
            bitmap = pdf_page.render(scale=scale)
            pil_img = bitmap.to_pil().convert("RGB")
            w, h = pil_img.size
            png_bytes = _pil_to_png_bytes(pil_img)
            pdf_page.close()
        finally:
            doc.close()
    elif backend == "pymupdf":
        import fitz

        doc = fitz.open(stream=raw, filetype="pdf")
        try:
            page_count = len(doc)
            if page < 1 or page > page_count:
                raise ValueError(f"Page {page} out of range (1..{page_count})")
            mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
            pix = doc[page - 1].get_pixmap(matrix=mat, alpha=False)
            pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            w, h = pil_img.size
            png_bytes = _pil_to_png_bytes(pil_img)
        finally:
            doc.close()
    else:
        from pdf2image import convert_from_bytes, pdfinfo_from_bytes

        info = pdfinfo_from_bytes(raw)
        page_count = int(info.get("Pages", 0))
        if page < 1 or page > page_count:
            raise ValueError(f"Page {page} out of range (1..{page_count})")
        imgs = convert_from_bytes(raw, dpi=dpi, first_page=page, last_page=page)
        if not imgs:
            raise RuntimeError(f"Failed to render PDF page {page}")
        pil_img = imgs[0].convert("RGB")
        w, h = pil_img.size
        png_bytes = _pil_to_png_bytes(pil_img)

    return {
        "png_bytes": png_bytes,
        "width": int(w),
        "height": int(h),
        "page": int(page),
        "page_count": int(page_count),
        "dpi": dpi,
        "backend": backend,
    }


def _find_chromium_binary() -> Optional[str]:
    """Locate an installed Chrome / Edge / Chromium binary across Windows, macOS, Linux."""
    candidates: List[str] = []
    if sys.platform == "win32":
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates.extend(
            [
                os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(local_app, "Microsoft", "Edge", "Application", "msedge.exe"),
            ]
        )
    elif sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
            ]
        )
    else:
        for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _validate_url(url: str) -> str:
    clean = url.strip()
    if not clean:
        raise ValueError("URL cannot be empty")
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme not in ("http", "https", "file"):
        if not parsed.scheme:
            clean = "https://" + clean
            parsed = urllib.parse.urlparse(clean)
        else:
            raise ValueError(f"Unsupported URL scheme: {parsed.scheme} (use http:// or https://)")
    if parsed.scheme in ("http", "https") and not parsed.netloc:
        raise ValueError(f"Invalid URL: {url}")
    return clean


def capture_webpage_screenshot(
    url: str,
    width: int = 1440,
    height: int = 1080,
    full_page: bool = False,
    wait_ms: int = 1500,
    timeout_sec: int = 25,
) -> Dict[str, Any]:
    """Capture a crisp PNG screenshot of a webpage using local Playwright or headless Edge/Chrome.

    Returns dict: `png_bytes`, `width`, `height`, `url`, `engine`.
    """
    target_url = _validate_url(url)
    width = int(max(360, min(3840, width)))
    height = int(max(360, min(6000, height)))
    wait_ms = int(max(0, min(10000, wait_ms)))

    # Tier 1: Playwright (supports full_page reliably and clean font waiting)
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=2)
                page.goto(target_url, wait_until="networkidle", timeout=timeout_sec * 1000)
                if wait_ms > 0:
                    page.wait_for_timeout(wait_ms)
                png_bytes = page.screenshot(full_page=full_page, type="png")
            finally:
                browser.close()
        with Image.open(io.BytesIO(png_bytes)) as im:
            iw, ih = im.size
        return {
            "png_bytes": png_bytes,
            "width": int(iw),
            "height": int(ih),
            "url": target_url,
            "engine": "playwright",
        }
    except ImportError:
        pass
    except Exception:
        # Fall through to system Chromium/Edge if playwright browser binary isn't installed
        pass

    # Tier 2: Local Chrome / Edge / Chromium CLI (built-in on Windows/macOS/Linux)
    chrome_bin = _find_chromium_binary()
    if chrome_bin:
        effective_h = max(height, 2400) if full_page else height
        with tempfile.TemporaryDirectory(prefix="hanfont_web_") as tmp:
            out_png = Path(tmp) / "capture.png"
            cmd = [
                chrome_bin,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--hide-scrollbars",
                "--force-device-scale-factor=2",
                f"--window-size={width},{effective_h}",
                f"--virtual-time-budget={max(1500, wait_ms + 1500)}",
                f"--screenshot={out_png}",
                target_url,
            ]
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_sec,
            )
            if out_png.exists() and out_png.stat().st_size > 0:
                png_bytes = out_png.read_bytes()
                with Image.open(io.BytesIO(png_bytes)) as im:
                    iw, ih = im.size
                return {
                    "png_bytes": png_bytes,
                    "width": int(iw),
                    "height": int(ih),
                    "url": target_url,
                    "engine": Path(chrome_bin).name,
                }
            stderr_msg = proc.stderr.decode("utf-8", errors="ignore").strip()[:240]
            raise RuntimeError(f"Headless browser screenshot failed: {stderr_msg or 'empty output'}")

    raise RuntimeError(
        "No headless browser (Chrome / Edge / Chromium / Playwright) found on this machine. "
        "In Web Studio, you can still use「屏幕/窗口取帧」or paste a screenshot (Ctrl+V)."
    )
