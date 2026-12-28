"""Steam game auto-detection, mod install/uninstall, and launcher helper for Word Game: Episode 0.

Supports both Windows and macOS Steam installs, and is safe for both source execution
(`python wordgame_spectator_web.py`) and PyInstaller single-file frozen bundles.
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
    elif sys.platform == "darwin":
        cand = Path.home() / "Library" / "Application Support" / "Steam"
        if cand.is_dir():
            steam_root = cand
    else:
        for cand in (
            Path.home() / ".local" / "share" / "Steam",
            Path.home() / ".steam" / "steam",
        ):
            if cand.is_dir():
                steam_root = cand
                break

    if steam_root is not None:
        libs.append(steam_root)
        vdf = steam_root / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            try:
                text = vdf.read_text(encoding="utf-8", errors="ignore")
                for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                    raw_path = m.group(1).replace("\\\\", "\\")
                    p = Path(raw_path)
                    if p not in libs:
                        libs.append(p)
            except Exception:
                pass

    if os.name == "nt":
        fallbacks: tuple[Path, ...] = (
            Path(r"C:\Program Files (x86)\Steam"),
            Path(r"C:\Program Files\Steam"),
            Path(r"D:\SteamLibrary"),
            Path(r"E:\SteamLibrary"),
            Path(r"F:\SteamLibrary"),
        )
    elif sys.platform == "darwin":
        fallbacks = (
            Path.home() / "Library" / "Application Support" / "Steam",
            Path("/Volumes/SteamLibrary"),
        )
    else:
        fallbacks = ()

    for fallback in fallbacks:
        if fallback not in libs:
            libs.append(fallback)
    return libs


def _locate_install_targets(gdir: Path, platform_name: str | None = None) -> tuple[Path | None, Path | None]:
    """Return `(launch_target, override_dir)` for Windows or macOS game directories."""
    plat = platform_name or sys.platform
    if plat == "win32":
        exe = gdir / GAME_EXE_NAME
        return (exe if exe.is_file() else None), gdir
    if plat == "darwin":
        apps = sorted(p for p in gdir.glob("*.app") if p.is_dir()) if gdir.is_dir() else []
        chosen: Path | None = None
        for app in apps:
            if "文字" in app.name or "wordgame" in app.name.lower():
                chosen = app
                break
        if chosen is None and apps:
            chosen = apps[0]
        if chosen is not None:
            res_dir = chosen / "Contents" / "Resources"
            override_dir = res_dir if res_dir.is_dir() else gdir
            return chosen, override_dir
        return None, gdir
    return None, gdir


def find_game_dir() -> Path | None:
    for lib in _steam_library_paths():
        cand = lib / "steamapps" / "common" / GAME_DIR_NAME
        if not cand.is_dir():
            continue
        launch_target, _ = _locate_install_targets(cand)
        if launch_target is not None:
            return cand
    return None


def _resolve_game_dir(game_dir: str | None = None) -> Path | None:
    if game_dir and str(game_dir).strip():
        return Path(str(game_dir).strip())
    return find_game_dir()


def mod_status(game_dir: str | None = None, platform_name: str | None = None) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        return {
            "game_dir": "",
            "exe_exists": False,
            "installed": False,
            "override_path": "",
            "bridge_target": "",
            "is_frozen": is_frozen(),
            "platform": platform_name or sys.platform,
        }
    launch_target, override_dir = _locate_install_targets(gdir, platform_name)
    exe_exists = launch_target is not None
    override_path = (override_dir or gdir) / "override.cfg"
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
        "platform": platform_name or sys.platform,
    }


def install_mod(game_dir: str | None = None, platform_name: str | None = None) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        raise FileNotFoundError("未自动检测到 Steam《文字遊戲：第零章》目录，请确认已安装游戏或手动传入路径。")
    launch_target, override_dir = _locate_install_targets(gdir, platform_name)
    if launch_target is None or override_dir is None:
        raise FileNotFoundError("未在游戏目录中找到可执行文件或 .app 包。")

    src_gd = resource_path("godot_mod/GameJackBridge.gd")
    if not src_gd.is_file():
        raise FileNotFoundError(f"缺少桥接脚本: {src_gd}")

    override_dir.mkdir(parents=True, exist_ok=True)
    if is_frozen():
        target_gd = override_dir / "GameJackBridge.gd"
        shutil.copy2(src_gd, target_gd)
    else:
        target_gd = src_gd.resolve()

    posix_target = str(target_gd).replace("\\", "/")
    override_path = override_dir / "override.cfg"
    content = f'[autoload]\n\nGameJackBridge="*{posix_target}"\n'
    override_path.write_text(content, encoding="utf-8")
    return mod_status(str(gdir), platform_name)


def uninstall_mod(game_dir: str | None = None, platform_name: str | None = None) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        return mod_status(None, platform_name)
    _, override_dir = _locate_install_targets(gdir, platform_name)
    check_dirs = [override_dir] if override_dir is not None else []
    if gdir not in check_dirs:
        check_dirs.append(gdir)
    for d in check_dirs:
        for rel in ("override.cfg", "GameJackBridge.gd"):
            p = d / rel
            if p.is_file():
                try:
                    p.unlink()
                except Exception:
                    pass
    return mod_status(str(gdir), platform_name)


def _is_game_running(launch_target: Path | None = None) -> bool:
    try:
        if os.name == "nt":
            res = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE_NAME}", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=5,
            )
            return GAME_EXE_NAME in (res.stdout or "")
        if sys.platform == "darwin":
            pattern = launch_target.name if launch_target is not None else GAME_DIR_NAME
            res = subprocess.run(
                ["pgrep", "-f", pattern],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.returncode == 0
    except Exception:
        pass
    return False


def launch_game(game_dir: str | None = None, auto_install: bool = True) -> dict[str, Any]:
    gdir = _resolve_game_dir(game_dir)
    if gdir is None:
        raise FileNotFoundError("未找到《文字遊戲：第零章》游戏目录。")
    launch_target, _ = _locate_install_targets(gdir)
    if launch_target is None:
        raise FileNotFoundError("未找到游戏主程序或 .app 包。")
    if auto_install:
        install_mod(str(gdir))
    already = _is_game_running(launch_target)
    if not already:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(launch_target)])
        else:
            subprocess.Popen([str(launch_target)], cwd=str(gdir))
    st = mod_status(str(gdir))
    st["launched"] = not already
    st["already_running"] = already
    return st
