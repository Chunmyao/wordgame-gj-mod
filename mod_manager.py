"""Steam game auto-detection, mod install/uninstall, and launcher helper for Word Game: Episode 0.

Safe for both source execution (`python wordgame_spectator_web.py`) and PyInstaller
single-file frozen bundles (`WordGame-AI.exe`).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

GAME_DIR_NAME = "文字遊戲：第零章"
GAME_EXE_NAME = "文字遊戲：第零章.exe"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def resource_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS")) if is_frozen() else Path(__file__).resolve().parent
    return base / rel


def _steam_library_paths() -> list[Path]:
    libs: list[Path] = []
    steam_root: Path | None = None
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                val, _ = winreg.QueryValueEx(key, "SteamPath")
                if val:
                    steam_root = Path(str(val))
        except Exception:
            pass

    if steam_root is not None:
        libs.append(steam_root)
        vdf = steam_root / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            try:
                text = vdf.read_text(encoding="utf-8", errors="ignore")
                for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                    p = Path(m.group(1).replace("\\\\", "\\"))
                    if p not in libs:
                        libs.append(p)
            except Exception:
                pass

    for fallback in (
        Path(r"C:\Program Files (x86)\Steam"),
        Path(r"C:\Program Files\Steam"),
        Path(r"D:\SteamLibrary"),
        Path(r"E:\SteamLibrary"),
        Path(r"F:\SteamLibrary"),
    ):
        if fallback not in libs:
            libs.append(fallback)
    return libs


def find_game_dir() -> Path | None:
    for lib in _steam_library_paths():
        cand = lib / "steamapps" / "common" / GAME_DIR_NAME
        if (cand / GAME_EXE_NAME).is_file():
            return cand
    return None


def _resolve_game_dir(game_dir: str | None = None) -> Path | None:
    if game_dir and str(game_dir).strip():
        return Path(str(game_dir).strip())
    return find_game_dir()


def mod_status(game_dir: str | None = None) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        return {
            "game_dir": "",
            "exe_exists": False,
            "installed": False,
            "override_path": "",
            "bridge_target": "",
            "is_frozen": is_frozen(),
        }
    exe_exists = (gdir / GAME_EXE_NAME).is_file()
    override_path = gdir / "override.cfg"
    installed = False
    bridge_target = ""
    if override_path.is_file():
        try:
            content = override_path.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'GameJackBridge\s*=\s*"\*([^"]+)"', content)
            if m:
                bridge_target = m.group(1)
                installed = Path(bridge_target).is_file()
        except Exception:
            pass
    return {
        "game_dir": str(gdir),
        "exe_exists": exe_exists,
        "installed": installed,
        "override_path": str(override_path),
        "bridge_target": bridge_target,
        "is_frozen": is_frozen(),
    }


def install_mod(game_dir: str | None = None) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None or not (gdir / GAME_EXE_NAME).is_file():
        raise FileNotFoundError("未自动检测到 Steam《文字遊戲：第零章》目录，请确认已安装游戏或手动传入路径。")

    src_gd = resource_path("godot_mod/GameJackBridge.gd")
    if not src_gd.is_file():
        raise FileNotFoundError(f"缺少桥接脚本: {src_gd}")

    if is_frozen():
        target_gd = gdir / "GameJackBridge.gd"
        shutil.copy2(src_gd, target_gd)
    else:
        target_gd = src_gd.resolve()

    posix_target = str(target_gd).replace("\\", "/")
    override_path = gdir / "override.cfg"
    content = f'[autoload]\n\nGameJackBridge="*{posix_target}"\n'
    override_path.write_text(content, encoding="utf-8")
    return mod_status(str(gdir))


def uninstall_mod(game_dir: str | None = None) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        return mod_status(None)
    for rel in ("override.cfg", "GameJackBridge.gd"):
        p = gdir / rel
        if p.is_file():
            try:
                p.unlink()
            except Exception:
                pass
    return mod_status(str(gdir))


def _is_game_running() -> bool:
    if os.name != "nt":
        return False
    try:
        res = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE_NAME}", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=5,
        )
        return GAME_EXE_NAME in (res.stdout or "")
    except Exception:
        return False


def launch_game(game_dir: str | None = None, auto_install: bool = True) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None or not (gdir / GAME_EXE_NAME).is_file():
        raise FileNotFoundError("未找到游戏主程序《文字遊戲：第零章.exe》。")
    if auto_install:
        install_mod(str(gdir))
    already = _is_game_running()
    if not already:
        subprocess.Popen([str(gdir / GAME_EXE_NAME)], cwd=str(gdir))
    st = mod_status(str(gdir))
    st["launched"] = not already
    st["already_running"] = already
    return st
