"""PyInstaller single-EXE entrypoint for HanFont Studio (CLI + double-click Web Studio)."""

from __future__ import annotations

import multiprocessing
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from hanfont.cli import main as cli_main
from hanfont.library import get_starter_glyphs
from hanfont.project import FontProject
from hanfont.server import serve_studio


def _find_free_port(host: str = "127.0.0.1", start_port: int = 8765, max_tries: int = 35) -> int:
    for port in range(start_port, start_port + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    return start_port


def _launch_default_studio() -> int:
    """When double-clicked with no CLI args, open a ready-to-use local Web Studio."""
    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).resolve().parent
    else:
        base_dir = Path.cwd()

    workspace = base_dir / "hanfont_workspace"
    if not (workspace / FontProject.PROJECT_FILE).exists():
        proj = FontProject.create(
            workspace,
            family_name="HanFont Song",
            family_name_zh="汉造宋体",
            preset="songti",
        )
        proj.put_glyphs(get_starter_glyphs())

    try:
        from hanfont.agent_skill import install_skill

        skill_dir = base_dir / "hanfont-skill"
        manifest = install_skill(skill_dir)
        marker = skill_dir / ".installed"
        if not marker.exists() and manifest.get("available"):
            marker.write_text(
                "Agent Skill 已解包到此目录 (AGENT_SKILL.md / README.md)。\n"
                "Agent 调用: hanfont skill install <dir> / hanfont skill print\n",
                encoding="utf-8",
            )
    except Exception:
        pass

    port = _find_free_port("127.0.0.1", 8765)
    url = f"http://127.0.0.1:{port}/"

    def _open_browser() -> None:
        time.sleep(0.8)
        try:
            webbrowser.open(url)
        except Exception:
            pass

    threading.Thread(target=_open_browser, daemon=True).start()
    serve_studio(workspace, host="127.0.0.1", port=port)
    return 0


def entrypoint() -> int:
    multiprocessing.freeze_support()
    if len(sys.argv) <= 1:
        return _launch_default_studio()
    return cli_main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(entrypoint())
