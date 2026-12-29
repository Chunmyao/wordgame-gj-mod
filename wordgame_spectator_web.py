"""Pure-semantic read-only Spectator & Human Directive Web UI for Word Game: Episode 0.

Connects to `GameJackBridge.gd` (default ws://127.0.0.1:8769) as a GameJack v0.3 spectator
and provides the HTTP sideband endpoints used by `gamejack-protocol/mcp_http_gateway.py`:
- GET  /                    Dashboard HTML (live 32x18 Chinese character grid + powers + events)
- GET  /events              Server-Sent Events stream (status/state/thought/directive/pause)
- GET  /directives?after=N  Human directives & pause flag polled by mcp_http_gateway.py
- POST /directive           Add one-shot or persistent human directive (or {"clear": true})
- POST /pause               Toggle human pause gate ({"paused": bool})
- POST /thought             Receive AI thought/action telemetry from mcp_http_gateway.py
- GET  /export-replay       Download collected semantic_frame history as JSON replay
- GET  /sample              Load bundled samples/stage1_frame.json for offline preview
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import hmac
import json
import os
import queue
import secrets
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import websockets

import mod_manager
from builtin_ai_driver import PROVIDER_PRESETS, BuiltinAIDriver

BASE_DIR = Path(sys.executable).resolve().parent if mod_manager.is_frozen() else Path(__file__).resolve().parent
SAMPLE_PATH = mod_manager.resource_path("samples/stage1_frame.json")
WEB_API_TOKEN = secrets.token_urlsafe(32)

HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>文字遊戲：第零章 — GameJack 旁观与人类指挥台</title>
<style>
  :root {
    --bg: #06080d;
    --panel: #0d121c;
    --panel-2: #141c2c;
    --border: rgba(148, 163, 184, 0.14);
    --border-strong: rgba(148, 163, 184, 0.24);
    --text: #eef2fa;
    --muted: #8a9bb8;
    --accent: #38bdf8;
    --violet: #a78bfa;
    --ok: #34d399;
    --warn: #fbbf24;
    --rose: #fb7185;
    --mono: "Cascadia Mono", "Consolas", "Noto Sans Mono CJK SC", "Microsoft YaHei Mono", ui-monospace, monospace;
    --sans: "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  }
  * { box-sizing: border-box; scrollbar-width: thin; scrollbar-color: #2c384f transparent; }
  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: #2c384f; border-radius: 999px; }
  ::-webkit-scrollbar-thumb:hover { background: #415170; }
  body {
    margin: 0; font-family: var(--sans); background: var(--bg); color: var(--text);
    height: 100vh; display: flex; flex-direction: column; overflow: hidden;
  }
  header {
    display: flex; flex-wrap: nowrap; align-items: center; gap: 8px;
    height: 50px; padding: 0 14px; background: rgba(13, 18, 28, 0.94);
    border-bottom: 1px solid var(--border);
    flex-shrink: 0; overflow-x: auto; overflow-y: hidden;
  }
  header > * { flex-shrink: 0; }
  .brand { display: flex; align-items: center; gap: 10px; margin-right: auto; min-width: 0; }
  .logo {
    width: 30px; height: 30px; border-radius: 8px; display: grid; place-items: center;
    background: #040507; border: 1.5px solid #e2e8f0; font-weight: 900; color: #fff;
    font-size: 14px; font-family: var(--mono); box-shadow: 0 0 12px rgba(255,255,255,.08);
  }
  .brand h1 { margin: 0; font-size: 14px; letter-spacing: .2px; white-space: nowrap; }
  .brand small { display: block; color: var(--muted); font-size: 10.5px; white-space: nowrap; }
  .badge {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 600;
    border: 1px solid var(--border); background: var(--panel-2); color: var(--muted);
    white-space: nowrap;
  }
  #connBadge::before, #pauseBadge::before {
    content: ""; width: 6px; height: 6px; border-radius: 999px; background: currentColor; flex-shrink: 0;
  }
  .badge.ok { color: var(--ok); border-color: rgba(52,211,153,.38); background: rgba(16,185,129,.12); }
  .badge.warn { color: var(--warn); border-color: rgba(251,191,36,.38); background: rgba(245,158,11,.12); }
  .badge.info { color: var(--accent); border-color: rgba(56,189,248,.38); background: rgba(14,165,233,.12); }
  .btn-group {
    display: inline-flex; align-items: center; gap: 3px;
    padding: 2px; border-radius: 9px; background: rgba(6,8,13,.65); border: 1px solid var(--border);
  }
  .btn-group .grp-lbl {
    font-size: 10px; color: var(--muted); padding: 0 6px 0 7px; font-weight: 600; letter-spacing: .3px;
  }
  button.btn {
    cursor: pointer; border: 1px solid var(--border-strong); background: var(--panel-2); color: var(--text);
    padding: 4px 10px; border-radius: 6px; font-size: 11.5px; font-weight: 600; transition: .15s;
    white-space: nowrap;
  }
  .btn-group button.btn { border-color: transparent; background: transparent; padding: 4px 8px; }
  .btn-group button.btn:hover { background: rgba(148,163,184,.12); border-color: transparent; }
  button.btn:hover { border-color: var(--accent); }
  button.btn.primary { background: #0284c7; border-color: #38bdf8; color: #fff; }
  button.btn.primary:hover { background: #0369a1; }
  button.btn.danger { background: rgba(244,63,94,.16); border-color: rgba(251,113,133,.48); color: #fecdd3; }
  button.btn.resume { background: rgba(16,185,129,.16); border-color: rgba(52,211,153,.48); color: #bbf7d0; }
  button.btn.active { background: rgba(56,189,248,.18); border-color: rgba(56,189,248,.5); color: #7dd3fc; }

  main {
    flex: 1; display: grid; grid-template-columns: 1.42fr 0.58fr;
    gap: 10px; padding: 10px; overflow: hidden; min-height: 0;
  }
  main.compare-active { grid-template-columns: 1fr 340px; }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
    display: flex; flex-direction: column; overflow: hidden; min-height: 0;
  }
  .card-hd {
    padding: 8px 14px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
    font-size: 12.5px; font-weight: 700; gap: 8px; flex-shrink: 0;
  }
  .card-hd .sub { font-weight: 400; color: var(--muted); font-size: 11px; font-family: var(--mono); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .card-body { flex: 1; overflow: hidden; padding: 10px; display: flex; flex-direction: column; gap: 8px; min-height: 0; }
  .card-body.right-body { overflow: hidden; }

  .status-strip {
    display: flex; flex-wrap: nowrap; align-items: center; gap: 10px;
    height: 34px; min-height: 34px; flex-shrink: 0; overflow: hidden;
    padding: 0 10px; border-radius: 8px; background: rgba(6,8,13,.85); border: 1px solid var(--border);
    font-size: 11.5px;
  }
  .kv { display: inline-flex; align-items: center; gap: 5px; font-family: var(--mono); font-size: 11.5px; white-space: nowrap; flex-shrink: 0; }
  .kv .k { color: var(--muted); }
  .kv .v { color: #e2e8f0; font-weight: 600; font-variant-numeric: tabular-nums; }

  .powers { display: flex; flex-wrap: nowrap; gap: 4px; margin-left: auto; flex-shrink: 0; }
  .pwr {
    padding: 2px 7px; border-radius: 5px; font-size: 11px; font-weight: 700;
    border: 1px solid rgba(148,163,184,.12); background: rgba(15,23,42,.55); color: #475569;
  }
  .pwr.on {
    border-color: rgba(52,211,153,.55); background: rgba(16,185,129,.16); color: #6ee7b7;
    box-shadow: 0 0 8px rgba(16,185,129,.22);
  }

  .board-wrap {
    position: relative; flex: 1; min-height: 0; min-width: 0;
    background: radial-gradient(circle at 50% 42%, #0c1220 0%, #040507 72%);
    border: 1px solid var(--border-strong); border-radius: 10px;
    padding: 8px; overflow: hidden;
    display: flex; align-items: center; justify-content: center;
    container-type: size;
  }
  .board-wrap.shaking {
    border-color: rgba(251,191,36,.75);
    animation: boardShake .18s linear 4;
  }
  @keyframes boardShake {
    0% { transform: translate(0, 0); }
    25% { transform: translate(-2px, 1px); }
    50% { transform: translate(2px, -1px); }
    75% { transform: translate(-1px, -1px); }
    100% { transform: translate(1px, 1px); }
  }
  .compare-stage {
    position: relative; width: 100%; height: 100%; min-width: 0; min-height: 0;
    display: flex; align-items: center; justify-content: center;
  }
  .compare-stage.mode-split {
    display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px; align-items: center;
    width: 100%; height: 100%;
  }
  .compare-stage.mode-overlay {
    width: min(100cqw, calc((100cqh - 24px) * 16 / 9));
    height: auto; max-height: 100%;
    flex-direction: column; justify-content: center;
  }
  .pane { display: flex; flex-direction: column; gap: 6px; min-width: 0; min-height: 0; max-height: 100%; align-items: center; justify-content: center; }
  .ai-pane { width: 100%; height: 100%; }
  .pane-label {
    display: none; align-items: center; justify-content: space-between; width: 100%;
    font-size: 11px; color: var(--muted); font-family: var(--mono); padding: 0 2px;
    white-space: nowrap; overflow: hidden; flex-shrink: 0;
  }
  .compare-stage.mode-split .pane-label,
  .compare-stage.mode-overlay .human-pane .pane-label { display: flex; }
  .human-pane { display: none; width: 100%; }
  .compare-stage.mode-split .human-pane,
  .compare-stage.mode-overlay .human-pane { display: flex; }
  .human-video-box {
    position: relative; width: 100%; aspect-ratio: 16 / 9;
    background: #000; border: 1px solid #1f293d; border-radius: 6px; overflow: hidden;
  }
  .human-video-box video {
    width: 100%; height: 100%; object-fit: contain; display: block; background: #000;
  }
  .grid-stage {
    position: relative; display: grid;
    width: min(100cqw, calc(100cqh * 32 / 18)); max-width: 100%; max-height: 100%;
    aspect-ratio: 32 / 18;
    user-select: text; container-type: inline-size;
    background: #040507; border-radius: 6px; overflow: hidden;
  }
  .compare-stage.mode-split .human-video-box,
  .compare-stage.mode-split .grid-stage {
    width: min(100%, calc((100cqh - 24px) * 16 / 9));
    aspect-ratio: 16 / 9;
  }
  .compare-stage.mode-split .grid-stage { border: 1px solid #1f293d; }
  .compare-stage.mode-overlay .ai-pane {
    position: absolute; left: 0; right: 0; bottom: 0; top: 22px;
    width: auto; height: auto; pointer-events: none;
  }
  .compare-stage.mode-overlay .grid-stage {
    width: 100%; height: 100%;
    background: transparent; opacity: var(--ai-opacity, 0.58);
  }
  .compare-stage.mode-overlay .cell { color: #38bdf8; text-shadow: 0 0 3px #000, 0 0 6px rgba(56,189,248,.65); }
  .compare-stage.mode-overlay .cell.empty { opacity: 0; }
  .opacity-ctrl {
    display: none; align-items: center; gap: 6px;
    font-size: 11.5px; color: var(--muted); font-family: var(--mono);
  }
  .opacity-ctrl input[type=range] { width: 84px; accent-color: var(--accent); }
  .cell {
    display: flex; align-items: center; justify-content: center;
    font-family: var(--mono); font-size: clamp(10px, 1.3vw, 20px); font-size: clamp(8px, 2.35cqw, 22px); line-height: 1;
    color: #f8fafc; position: relative; border-radius: 3px;
  }
  .cell.empty { color: rgba(148,163,184,.12); font-size: 9px; }
  .cell.player {
    background: rgba(56,189,248,.22); border: 1px solid rgba(56,189,248,.85);
    color: #7dd3fc; font-weight: 900; box-shadow: 0 0 10px rgba(56,189,248,.28);
  }
  .cell.player.pulling {
    background: rgba(251,191,36,.22); border-color: #fbbf24; color: #fde68a;
  }
  .cell.player .dir-tag {
    position: absolute; top: 1px; right: 2px; font-size: 8px; line-height: 1;
    background: rgba(2,132,199,.92); color: #fff; padding: 0 2px; border-radius: 2px;
  }
  .cell.typed { text-shadow: 0 0 6px rgba(255,255,255,.22); }
  .cell.glow {
    color: #fef08a; background: rgba(250,204,21,.18);
    box-shadow: 0 0 10px rgba(250,204,21,.65), inset 0 0 5px rgba(254,240,138,.4);
  }
  .cell.dialog-end {
    color: #fbbf24 !important; animation: blink 1s steps(2, start) 4;
  }
  @keyframes blink { 50% { opacity: .25; } }

  .hint-box {
    position: absolute; pointer-events: none;
    border: 1.5px dashed rgba(251,191,36,.85); background: rgba(251,191,36,.08);
    border-radius: 4px; box-sizing: border-box;
  }
  .legal-box {
    position: absolute; pointer-events: none;
    border: 2px solid #fde047; background: rgba(250,204,21,.22);
    box-shadow: 0 0 14px rgba(250,204,21,.55), inset 0 0 8px rgba(250,204,21,.3);
    border-radius: 5px; box-sizing: border-box;
    animation: legalPulse .7s ease-in-out 2;
  }
  @keyframes legalPulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: .72; transform: scale(1.015); }
  }

  .ui-panel {
    padding: 9px 12px; border-radius: 9px; background: #0c1220; border: 1px solid rgba(56,189,248,.35);
    display: flex; flex-direction: column; gap: 6px;
    flex-shrink: 0; max-height: 112px; overflow-y: auto;
  }
  .events-bar {
    display: flex; align-items: center; gap: 8px;
    height: 34px; min-height: 34px; flex-shrink: 0;
    padding: 0 8px 0 10px; border-radius: 8px; background: rgba(6,8,13,.85); border: 1px solid var(--border);
    overflow: hidden;
  }
  .events-bar .ev-label { font-size: 11px; color: var(--muted); font-weight: 700; white-space: nowrap; flex-shrink: 0; }
  .events-bar .ev-list {
    display: flex; align-items: center; gap: 6px; flex-wrap: nowrap;
    overflow-x: auto; overflow-y: hidden; flex: 1; min-width: 0; scrollbar-width: none;
  }
  .events-bar .ev-list::-webkit-scrollbar { display: none; }
  .events-bar .ev-empty { font-size: 11px; color: #4f5f7a; font-family: var(--mono); white-space: nowrap; }
  .section-title { font-size: 11.5px; color: var(--muted); font-weight: 700; margin-bottom: 4px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip {
    padding: 4px 9px; border-radius: 7px; font-size: 12px;
    background: var(--panel-2); border: 1px solid var(--border); color: var(--text);
  }
  .chip.sel { border-color: var(--accent); background: rgba(14,165,233,.2); color: #e0f2fe; font-weight: 700; }
  .chip.ev { font-family: var(--mono); font-size: 11px; color: #cbd5e1; white-space: nowrap; padding: 2px 8px; flex-shrink: 0; }
  .murmur {
    padding: 8px 10px; border-radius: 8px; background: #080c15; border: 1px solid var(--border);
    font-size: 12.5px; color: #cbd5e1; white-space: pre-wrap;
  }

  .json-drawer {
    display: none; flex-direction: column;
    position: absolute; left: 8px; right: 8px; bottom: 8px; height: min(46%, 240px);
    background: rgba(6, 9, 15, 0.98);
    border: 1px solid var(--border-strong); border-radius: 9px;
    box-shadow: 0 -8px 28px rgba(0, 0, 0, 0.55); z-index: 20; overflow: hidden;
  }
  .json-drawer.open { display: flex; }
  .json-drawer-hd {
    display: flex; align-items: center; gap: 8px; padding: 6px 10px;
    border-bottom: 1px solid var(--border); background: rgba(13,18,28,.9);
    font-size: 11.5px; font-family: var(--mono); color: var(--muted); flex-shrink: 0;
  }
  .json-drawer-hd span { margin-right: auto; font-weight: 600; color: #cbd5e1; }
  .json-drawer pre {
    margin: 0; padding: 10px; flex: 1; min-height: 0; overflow: auto;
    font-family: var(--mono); font-size: 11px; line-height: 1.45; color: #94a3b8;
  }

  .ctrl-box {
    padding: 10px 12px; border-bottom: 1px solid var(--border); background: rgba(6,8,13,.55);
    display: flex; flex-direction: column; gap: 8px; flex-shrink: 0;
  }
  .ctrl-row { display: flex; gap: 6px; align-items: center; flex-wrap: nowrap; }
  .ctrl-row input[type=text] {
    flex: 1; min-width: 100px; padding: 6px 10px; border-radius: 7px;
    background: rgba(6,8,13,.9); border: 1px solid var(--border-strong); color: var(--text); font-size: 12px;
    outline: none; transition: border-color .15s;
  }
  .ctrl-row input[type=text]:focus { border-color: var(--accent); }
  label.chk {
    display: inline-flex; align-items: center; gap: 4px; font-size: 11px; color: var(--muted);
    cursor: pointer; white-space: nowrap; padding: 4px 7px; border-radius: 6px;
    border: 1px solid var(--border); background: var(--panel-2);
  }
  .feed { flex: 1; overflow: auto; padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; min-height: 0; }
  .feed:empty::before {
    content: "等待 AI 思考与操作流…";
    display: block; text-align: center; color: #4f5f7a; font-size: 12px;
    padding: 36px 12px; font-family: var(--mono);
  }
  .item {
    padding: 9px 11px; border-radius: 9px; background: var(--panel-2); border: 1px solid var(--border);
    font-size: 12px; line-height: 1.5; white-space: pre-wrap; word-break: break-word;
    transition: border-color .15s;
  }
  .item:hover { border-color: var(--border-strong); }
  .item.thought { border-left: 3px solid var(--violet); }
  .item.action { border-left: 3px solid var(--accent); }
  .item.directive { border-left: 3px solid var(--warn); background: rgba(245,158,11,.08); }
  .item .meta { font-size: 10.5px; color: var(--muted); margin-bottom: 4px; font-family: var(--mono); }
  .item .exec-line { font-size: 12.5px; font-weight: 700; color: #ecfdf5; margin-bottom: 4px; }
  .item .exec-tag {
    display: inline-block; font-size: 10px; font-weight: 700; padding: 1px 5px; margin-right: 6px;
    border-radius: 4px; background: rgba(52,211,153,.2); color: #6ee7b7; border: 1px solid rgba(52,211,153,.4);
    vertical-align: 1px;
  }
  .item .intent-line { font-size: 12px; font-weight: 600; color: #e0f2fe; margin-bottom: 3px; }
  .item .intent-line.same-intent { font-size: 11px; font-weight: 400; color: var(--muted); opacity: .78; }
  .item .intent-tag {
    display: inline-block; font-size: 10px; font-weight: 700; padding: 1px 5px; margin-right: 6px;
    border-radius: 4px; background: rgba(56,189,248,.18); color: #7dd3fc; border: 1px solid rgba(56,189,248,.35);
    vertical-align: 1px;
  }
  .item .intent-line.same-intent .intent-tag {
    background: rgba(148,163,184,.12); color: var(--muted); border-color: rgba(148,163,184,.25);
  }
  .item .thought-body { font-size: 12px; color: #cbd5e1; }
  .item .thought-tag {
    display: inline-block; font-size: 10px; font-weight: 700; padding: 1px 5px; margin-right: 6px;
    border-radius: 4px; background: rgba(167,139,250,.18); color: #ddd6fe; border: 1px solid rgba(167,139,250,.35);
    vertical-align: 1px;
  }
  .item.outcome-fail { border-left: 3px solid var(--rose); background: rgba(244,63,94,.08); }
  .item.outcome-warn { border-left: 3px solid var(--warn); background: rgba(245,158,11,.06); }
  .item .result-line { font-size: 12px; margin-top: 5px; padding-top: 5px; border-top: 1px dashed rgba(148,163,184,.22); color: #d1fae5; }
  .item .result-line.warn { color: #fde68a; }
  .item .result-line.fail { color: #fecdd3; font-weight: 600; }
  .item .result-tag {
    display: inline-block; font-size: 10px; font-weight: 700; padding: 1px 5px; margin-right: 6px;
    border-radius: 4px; vertical-align: 1px;
    background: rgba(52,211,153,.18); color: #6ee7b7; border: 1px solid rgba(52,211,153,.38);
  }
  .item .result-line.warn .result-tag {
    background: rgba(251,191,36,.18); color: #fde68a; border-color: rgba(251,191,36,.4);
  }
  .item .result-line.fail .result-tag {
    background: rgba(244,63,94,.24); color: #fda4af; border-color: rgba(251,113,133,.55);
  }
  .step-pills { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; }
  .step-pill {
    font-family: var(--mono); font-size: 10.5px; padding: 2px 6px; border-radius: 5px;
    border: 1px solid rgba(52,211,153,.35); background: rgba(16,185,129,.12); color: #a7f3d0;
  }
  .step-pill.turn { border-color: rgba(251,191,36,.45); background: rgba(245,158,11,.12); color: #fde68a; }
  .step-pill.blocked, .step-pill.fail { border-color: rgba(251,113,133,.6); background: rgba(244,63,94,.2); color: #fecdd3; font-weight: 700; }
  .step-pill.skipped { border-color: rgba(148,163,184,.25); background: rgba(148,163,184,.08); color: #94a3b8; opacity: .75; }
  .replay-bar {
    display: none; flex-wrap: wrap; align-items: center; gap: 8px;
    padding: 8px 10px; border-radius: 9px; background: #0c1220; border: 1px solid rgba(251,191,36,.45);
    font-size: 12px;
  }
  .replay-bar.active { display: flex; }
  .replay-bar input[type=range] { flex: 1; min-width: 140px; accent-color: var(--warn); }
  .replay-bar select {
    background: var(--panel-2); color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 4px 6px; font-size: 11.5px; font-family: var(--mono);
  }
  .replay-note {
    width: 100%; font-size: 11.5px; color: #fde68a; background: rgba(245,158,11,.08);
    border: 1px solid rgba(251,191,36,.25); border-radius: 6px; padding: 5px 8px;
    display: none; white-space: pre-wrap;
  }

  .modal-backdrop {
    display: none; position: fixed; inset: 0; z-index: 60;
    background: rgba(3, 5, 10, 0.82);
    align-items: center; justify-content: center; padding: 16px;
  }
  .modal-backdrop.open { display: flex; }
  .modal {
    width: min(680px, 100%); max-height: calc(100vh - 32px);
    background: var(--panel); border: 1px solid var(--border-strong); border-radius: 14px;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65);
    display: flex; flex-direction: column; overflow: hidden;
  }
  .modal-hd {
    display: flex; align-items: center; gap: 10px; padding: 12px 16px;
    border-bottom: 1px solid var(--border); background: rgba(6,8,13,.65);
  }
  .modal-hd h2 { margin: 0; font-size: 14px; margin-right: auto; letter-spacing: .2px; }
  .modal-bd {
    padding: 14px 16px; display: flex; flex-direction: column; gap: 12px;
    overflow-y: auto; min-height: 0;
  }
  .modal-status { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .modal-field { display: flex; flex-direction: column; gap: 5px; }
  .modal-field label { font-size: 11px; color: var(--muted); font-weight: 700; }
  .modal-row { display: flex; align-items: center; gap: 6px; }
  .modal-row input[type=text],
  .modal-row input[type=password],
  .modal-row select {
    flex: 1; min-width: 0; padding: 6px 10px; border-radius: 7px;
    background: rgba(6,8,13,.9); border: 1px solid var(--border-strong); color: var(--text);
    font-family: var(--mono); font-size: 12px; outline: none;
  }
  .modal-row input[type=text]:focus,
  .modal-row input[type=password]:focus,
  .modal-row select:focus { border-color: var(--accent); }
  .modal-grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .direct-pane { display: none; flex-direction: column; gap: 10px; }
  .direct-pane.active { display: flex; }
  .mcp-pane { display: none; flex-direction: column; gap: 10px; }
  .mcp-pane.active { display: flex; }
  .driver-stat {
    padding: 8px 10px; border-radius: 8px; background: rgba(6,8,13,.75); border: 1px solid var(--border);
    font-family: var(--mono); font-size: 11.5px; color: #cbd5e1;
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  }
  .driver-err {
    font-size: 11.5px; color: #fda4af; background: rgba(244,63,94,.12);
    border: 1px solid rgba(251,113,133,.35); border-radius: 7px; padding: 6px 10px;
    display: none; white-space: pre-wrap; word-break: break-word;
  }
  .modal-tabs {
    display: flex; gap: 4px; padding: 3px; border-radius: 8px;
    background: rgba(6,8,13,.7); border: 1px solid var(--border);
  }
  .modal-tabs button.tab {
    flex: 1; cursor: pointer; border: none; background: transparent; color: var(--muted);
    padding: 5px 8px; border-radius: 6px; font-size: 11.5px; font-weight: 600; transition: .15s;
  }
  .modal-tabs button.tab:hover { color: var(--text); background: rgba(148,163,184,.08); }
  .modal-tabs button.tab.active { background: rgba(56,189,248,.18); color: #7dd3fc; }
  .modal-code {
    position: relative; background: #05070c; border: 1px solid var(--border-strong);
    border-radius: 9px; overflow: hidden; display: flex; flex-direction: column;
  }
  .modal-code pre {
    margin: 0; padding: 12px; font-family: var(--mono); font-size: 11.5px; line-height: 1.5;
    color: #dbeafe; overflow: auto; max-height: 250px; white-space: pre;
  }
  .modal-ft {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    font-size: 11px; color: var(--muted);
  }

  @media (max-width: 1220px) {
    main.compare-active { grid-template-columns: 1fr; overflow: auto; }
  }
  @media (max-width: 1020px) {
    main { grid-template-columns: 1fr; overflow: auto; }
    body { height: auto; min-height: 100vh; overflow: auto; }
    .compare-stage.mode-split { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<header>
  <div class="brand">
    <div class="logo">文</div>
    <div>
      <h1>文字遊戲：第零章 — GameJack 旁观与人类指挥台</h1>
      <small>Godot 3.3.2 纯语义实时网格（Information Parity · 零图像）</small>
    </div>
  </div>
  <span class="badge" id="connBadge">连接中…</span>
  <span class="badge ok" id="pauseBadge">AI 运行中</span>
  <button class="btn primary" id="btnConnectAi" onclick="openAiModal()">接入 AI</button>
  <button class="btn" id="btnToggleLang" onclick="toggleLang()" title="切换游戏内简体/繁体中文">简/繁</button>
  <div class="btn-group">
    <span class="grp-lbl">视图</span>
    <button class="btn" id="btnCapture" onclick="toggleHumanCapture()">同屏对比</button>
    <button class="btn" id="btnCompareMode" onclick="toggleCompareMode()" style="display:none">叠层</button>
    <label class="opacity-ctrl" id="opacityCtrl">透明度 <input type="range" id="aiOpacity" min="25" max="90" value="58" oninput="updateAiOpacity(this.value)"></label>
  </div>
  <div class="btn-group">
    <span class="grp-lbl">回放</span>
    <button class="btn" id="btnReplayToggle" onclick="toggleReplayMode()">时间轴</button>
    <button class="btn" onclick="document.getElementById('replayFileInput').click()">导入</button>
    <input type="file" id="replayFileInput" accept=".json,.jsonl" style="display:none" onchange="importReplayFile(this)">
    <button class="btn" onclick="location.href='/export-replay'">导出</button>
    <button class="btn" onclick="loadSample()">示例</button>
  </div>
</header>

<main>
  <section class="card">
    <div class="card-hd">
      <span>实时汉字语义画布</span>
      <span class="sub" id="frameMeta">frame - · mode -</span>
    </div>
    <div class="card-body">
      <div class="status-strip">
        <span class="kv"><span class="k">地图</span><span class="v" id="stMap">-</span></span>
        <span class="kv"><span class="k">章节</span><span class="v" id="stSec">-</span></span>
        <span class="kv"><span class="k">坐标</span><span class="v" id="stPos">-</span></span>
        <span class="kv"><span class="k">朝向</span><span class="v" id="stFace">-</span></span>
        <span class="badge info" id="stFlag" style="display:none"></span>
        <div class="powers">
          <span class="pwr" id="pDel" title="杜爾之劍 (backspace)">刪</span>
          <span class="pwr" id="pPush" title="推拉 (push/pull)">推</span>
          <span class="pwr" id="pSplit" title="拆字 (split)">拆</span>
          <span class="pwr" id="pUndo" title="安度藥水 (ctrl_z)">復</span>
        </div>
      </div>

      <div id="uiArea" class="ui-panel" style="display:none">
        <div class="section-title" id="uiTitle">菜单界面</div>
        <div class="chips" id="uiOptions"></div>
        <div id="uiMurmur" class="murmur" style="display:none"></div>
        <div id="uiHints" class="murmur" style="display:none"></div>
      </div>

      <div class="board-wrap" id="boardWrap">
        <div class="compare-stage" id="compareStage">
          <div class="pane human-pane" id="humanPane">
            <div class="pane-label"><span>人类视角 · 游戏窗口实时采集</span><span>仅浏览器本地渲染 · 零像素传给 AI</span></div>
            <div class="human-video-box"><video id="humanVideo" autoplay playsinline muted></video></div>
          </div>
          <div class="pane ai-pane" id="aiPane">
            <div class="pane-label"><span>AI 纯语义视角 · 32×18 网格</span><span id="aiPaneMeta">Information Parity</span></div>
            <div class="grid-stage" id="gridStage">
              <div style="grid-column:1/-1;display:grid;place-items:center;color:var(--muted);font-size:13px">
                等待连接 ws://127.0.0.1:8769（或点击右上角“示例”预览）
              </div>
            </div>
          </div>
        </div>
        <div class="json-drawer" id="rawJsonDrawer">
          <div class="json-drawer-hd">
            <span>semantic_frame JSON</span>
            <button class="btn" onclick="copyRawJson()" id="btnCopyJson">复制</button>
            <button class="btn" onclick="toggleRawJson(false)">关闭</button>
          </div>
          <pre id="rawJson">{}</pre>
        </div>
      </div>

      <div class="replay-bar" id="replayBar">
        <span class="badge warn" id="replayBadge">回放模式</span>
        <button class="btn" onclick="seekReplay(0)" title="首帧">⏮</button>
        <button class="btn" onclick="stepReplay(-1)" title="上一帧 (←)">◀</button>
        <button class="btn primary" id="btnReplayPlay" onclick="toggleReplayPlay()" title="播放/暂停 (Space)">▶ 播放</button>
        <button class="btn" onclick="stepReplay(1)" title="下一帧 (→)">▶</button>
        <button class="btn" onclick="seekReplay(replayFrames.length - 1)" title="末帧">⏭</button>
        <select id="replaySpeed" onchange="restartReplayTimerIfPlaying()">
          <option value="0.5">0.5x</option>
          <option value="1" selected>1x</option>
          <option value="2">2x</option>
          <option value="4">4x</option>
        </select>
        <input type="range" id="replaySlider" min="0" max="0" value="0" oninput="seekReplay(Number(this.value))">
        <span class="kv" id="replayInfo">0 / 0</span>
        <button class="btn resume" onclick="exitReplayMode()">返回实时</button>
        <div class="replay-note" id="replayNote"></div>
      </div>

      <div id="eventsArea" class="events-bar">
        <span class="ev-label">增量事件</span>
        <div class="ev-list" id="eventsList"><span class="ev-empty">本帧无增量事件</span></div>
        <button class="btn" id="btnRawJson" onclick="toggleRawJson()" style="padding:2px 8px;font-size:11px;font-family:var(--mono)">JSON</button>
      </div>
    </div>
  </section>

  <section class="card">
    <div class="card-hd">
      <span>AI 思考流 & 人类指挥</span>
      <span class="sub" id="dirMeta">持久指令 0 条</span>
    </div>
    <div class="ctrl-box">
      <div class="ctrl-row">
        <button class="btn danger" id="btnPause" onclick="togglePause()">暂停 AI</button>
        <button class="btn" onclick="clearDirectives()">清空指令</button>
      </div>
      <div class="ctrl-row">
        <input type="text" id="dirInput" placeholder="给 AI 发一句指令（例如：先调查右侧的門字）" onkeydown="if(event.key==='Enter')sendDirective()">
        <label class="chk"><input type="checkbox" id="dirPersist"> 持久</label>
        <button class="btn primary" onclick="sendDirective()">发送</button>
      </div>
    </div>
    <div class="feed" id="feed"></div>
  </section>
</main>

<div class="modal-backdrop" id="aiModal" onclick="if(event.target===this)closeAiModal()">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="aiModalTitle">
    <div class="modal-hd">
      <h2 id="aiModalTitle">接入 AI（API Key 直玩 / MCP 配置）</h2>
      <button class="btn" onclick="refreshAiConfig()">刷新状态</button>
      <button class="btn" onclick="closeAiModal()">关闭</button>
    </div>
    <div class="modal-bd">
      <div class="modal-status">
        <span class="badge" id="aiGameStatus">游戏 WS 检测中…</span>
        <span class="badge" id="aiGwStatus">MCP 网关检测中…</span>
        <span class="badge info" id="aiTokStatus">Token 读取中…</span>
        <span class="badge" id="aiModStatus">Mod 检测中…</span>
      </div>
      <div class="modal-row" style="justify-content:flex-end">
        <span id="aiGameDirHint" style="margin-right:auto;font-size:11px;color:var(--muted);font-family:var(--mono);overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span>
        <button class="btn primary" id="btnLaunchGame" onclick="modAction('/mod/launch', 'btnLaunchGame')">启动游戏</button>
        <button class="btn" id="btnInstallMod" onclick="modAction('/mod/install', 'btnInstallMod')">安装 Mod</button>
        <button class="btn" id="btnUninstallMod" onclick="modAction('/mod/uninstall', 'btnUninstallMod')">卸载 Mod</button>
      </div>
      <div class="modal-tabs">
        <button class="tab active" id="tabDirect" onclick="selectAiTab('direct')">API Key 直玩</button>
        <button class="tab" id="tabHttp" onclick="selectAiTab('http')">HTTP JSON</button>
        <button class="tab" id="tabCodex" onclick="selectAiTab('codex')">Codex TOML</button>
        <button class="tab" id="tabStdio" onclick="selectAiTab('stdio')">stdio JSON</button>
        <button class="tab" id="tabPrompt" onclick="selectAiTab('prompt')">Prompt</button>
      </div>

      <div class="direct-pane active" id="directAiPane">
        <div class="driver-stat">
          <span class="badge" id="aiDriverBadge">未启动</span>
          <span id="aiDriverStats">轮次 0 · 输入 0 tok · 输出 0 tok</span>
        </div>
        <div class="driver-err" id="aiDriverErr"></div>
        <div class="modal-grid2">
          <div class="modal-field">
            <label for="aiPreset">模型厂商预设</label>
            <div class="modal-row">
              <select id="aiPreset" onchange="onAiPresetChange()">
                <option value="deepseek">DeepSeek</option>
                <option value="openai">OpenAI</option>
                <option value="gemini">Google Gemini</option>
                <option value="anthropic">Anthropic Claude</option>
                <option value="openrouter">OpenRouter</option>
                <option value="ollama">Ollama / 本地模型</option>
                <option value="custom">自定义 OpenAI 兼容</option>
              </select>
            </div>
          </div>
          <div class="modal-field">
            <label for="aiApiType">接口协议</label>
            <div class="modal-row">
              <select id="aiApiType">
                <option value="openai">OpenAI 兼容 (/chat/completions)</option>
                <option value="anthropic">Anthropic (/v1/messages)</option>
              </select>
            </div>
          </div>
        </div>
        <div class="modal-grid2">
          <div class="modal-field">
            <label for="aiBaseUrl">Base URL</label>
            <div class="modal-row">
              <input type="text" id="aiBaseUrl" placeholder="https://api.deepseek.com/v1">
            </div>
          </div>
          <div class="modal-field">
            <label for="aiModel">模型名 (Model)</label>
            <div class="modal-row">
              <input type="text" id="aiModel" list="aiModelList" placeholder="deepseek-chat">
              <datalist id="aiModelList"></datalist>
            </div>
          </div>
        </div>
        <div class="modal-field">
          <label for="aiApiKey">API Key（仅保存在当前进程内存，不写盘、不入 Git/回放；本地 Ollama 可留空）</label>
          <div class="modal-row">
            <input type="password" id="aiApiKey" placeholder="sk-..." autocomplete="off">
            <button class="btn" id="btnToggleApiKey" onclick="toggleAiApiKey()">显示</button>
          </div>
        </div>
        <div class="modal-ft">
          <span>直连游戏 WebSocket，右侧实时显示思考流/Token，支持网页暂停与人类指令。</span>
          <div style="display:flex;gap:6px;flex-shrink:0">
            <button class="btn danger" id="btnStopBuiltinAi" onclick="stopBuiltinAi()" style="display:none">停止 AI</button>
            <button class="btn primary" id="btnStartBuiltinAi" onclick="startBuiltinAi()">启动内置 AI</button>
          </div>
        </div>
      </div>

      <div class="mcp-pane" id="mcpAiPane">
        <div class="modal-field">
          <label for="aiMcpUrl">MCP HTTP 端点（远程访问可填 Funnel / 反代域名，自动保存）</label>
          <div class="modal-row">
            <input type="text" id="aiMcpUrl" placeholder="http://127.0.0.1:8783/mcp" oninput="onAiMcpUrlInput()">
            <button class="btn" onclick="resetAiMcpUrl()">恢复默认</button>
          </div>
        </div>
        <div class="modal-field">
          <label for="aiTokenVal">Bearer Token（仅本机回环可读，请勿公开分享）</label>
          <div class="modal-row">
            <input type="text" id="aiTokenVal" readonly value="">
            <button class="btn" id="btnToggleToken" onclick="toggleAiToken()">显示</button>
            <button class="btn" id="btnCopyToken" onclick="copyAiToken()">复制 Token</button>
          </div>
        </div>
        <div class="modal-code">
          <pre id="aiConfigCode"></pre>
        </div>
        <div class="modal-ft">
          <span id="aiConfigHint">粘贴到 Claude Desktop / Cursor / Codex / 自定义 MCP 连接器后即可直接游玩。</span>
          <button class="btn primary" id="btnCopyConfig" onclick="copyAiConfig()">复制当前配置</button>
        </div>
      </div>
    </div>
  </div>
</div>

<script>
let isPaused = false;
let persistCount = 0;
let humanStream = null;
let compareMode = 'split';

function updateCompareUI() {
  const active = !!humanStream;
  const mainEl = document.querySelector('main');
  const stage = document.getElementById('compareStage');
  const btnCap = document.getElementById('btnCapture');
  const btnMode = document.getElementById('btnCompareMode');
  const opCtrl = document.getElementById('opacityCtrl');

  mainEl.classList.toggle('compare-active', active && compareMode === 'split');
  stage.classList.toggle('mode-split', active && compareMode === 'split');
  stage.classList.toggle('mode-overlay', active && compareMode === 'overlay');

  if (active) {
    btnCap.textContent = '停止人类视角';
    btnCap.className = 'btn danger';
    btnMode.style.display = 'inline-block';
    btnMode.textContent = compareMode === 'split' ? '切换：叠层对比' : '切换：左右并排';
    opCtrl.style.display = compareMode === 'overlay' ? 'inline-flex' : 'none';
  } else {
    btnCap.textContent = '同屏对比：人类视角';
    btnCap.className = 'btn primary';
    btnMode.style.display = 'none';
    opCtrl.style.display = 'none';
  }
}

function stopHumanCapture() {
  if (humanStream) {
    for (const t of humanStream.getTracks()) t.stop();
    humanStream = null;
  }
  const vid = document.getElementById('humanVideo');
  if (vid) vid.srcObject = null;
  updateCompareUI();
}

async function toggleHumanCapture() {
  if (humanStream) {
    stopHumanCapture();
    return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
    addFeed('directive', '浏览器提示', '当前浏览器不支持窗口采集（请使用 Chrome / Edge 打开 localhost 页面）。');
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getDisplayMedia({
      video: { frameRate: 30, cursor: 'never' },
      audio: false,
    });
    humanStream = stream;
    const vid = document.getElementById('humanVideo');
    vid.srcObject = stream;
    const [track] = stream.getVideoTracks();
    if (track) track.addEventListener('ended', stopHumanCapture);
    updateCompareUI();
  } catch (err) {
    if (err && err.name !== 'NotAllowedError') {
      addFeed('directive', '采集失败', String(err));
    }
  }
}

function toggleCompareMode() {
  if (!humanStream) return;
  compareMode = compareMode === 'split' ? 'overlay' : 'split';
  updateCompareUI();
}

function updateAiOpacity(val) {
  const stage = document.getElementById('compareStage');
  stage.style.setProperty('--ai-opacity', (Number(val) / 100).toFixed(2));
}

const DIR_ARROW = { up: '↑', down: '↓', left: '←', right: '→' };
const DIR_ZH = { up: '上↑', down: '下↓', left: '左←', right: '右→', '8': '上↑', '2': '下↓', '4': '左←', '6': '右→' };
let lastIntent = '';

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function formatSingleMove(tok) {
  const s = String(tok || '').trim();
  const m = s.match(/^move\((?:direction=)?([^)]+)\)$/i);
  if (m) return DIR_ZH[m[1].trim().toLowerCase()] || `移(${m[1]})`;
  const map = {
    accept: '确认/调查',
    backspace: '删字',
    pull_lock: '抓字',
    pull_unlock: '松字',
    split: '拆字',
    undo: '回溯',
    menu: '菜单',
    cancel: '取消',
    wait: '等待',
  };
  return map[s.toLowerCase()] || s;
}

function formatExecution(action, params) {
  if (!action) return '';
  const act = String(action);
  const p = (params && typeof params === 'object') ? params : {};
  if (act === 'move') {
    const dir = String(p.direction ?? p.dir ?? '').toLowerCase();
    const zh = DIR_ZH[dir];
    return zh ? `向${zh} 移动` : `移动 ${JSON.stringify(p)}`;
  }
  if (act.startsWith('batch[') && Array.isArray(p.moves)) {
    const steps = p.moves.map(formatSingleMove);
    return `连续 ${p.moves.length} 步：${steps.join(' → ')}`;
  }
  const direct = {
    accept: '调查 / 确认翻页',
    backspace: '挥剑删字 (Backspace)',
    pull_lock: '抓紧字 (拉字锁定)',
    pull_unlock: '松开字 (解除拉字)',
    split: '拆字 (Tab)',
    undo: '时光回溯 (Ctrl+Z)',
    menu: '打开菜单 (Esc)',
    cancel: '取消 / 返回',
    wait: '原地等待',
    gamejack_join: `加入游戏席位 (${p.name || 'AI'})`,
  };
  if (direct[act]) return direct[act];
  const extra = Object.keys(p).length ? ' ' + JSON.stringify(p) : '';
  return `${act}${extra}`;
}

function renderStepPills(steps) {
  if (!Array.isArray(steps) || !steps.length) return '';
  const iconMap = { ok: '✓', turn: '↻', blocked: '✕', fail: '✕', skipped: '⏭' };
  const pills = steps.map(st => {
    const k = st.kind || 'ok';
    const ic = iconMap[k] || '·';
    const moveZh = formatSingleMove(st.planned);
    const res = st.result ? ` ${st.result}` : '';
    const title = `第 ${st.step} 步：${st.planned}${st.result ? ' -> ' + st.result : ''}${st.frame_id != null ? ' (#' + st.frame_id + ')' : ''}`;
    return `<span class="step-pill ${esc(k)}" title="${esc(title)}">${ic}${esc(st.step)}.${esc(moveZh)}${esc(res)}</span>`;
  });
  return `<div class="step-pills">${pills.join('')}</div>`;
}

function addFeed(cls, meta, body, intent = '', execText = '', sameIntent = false, outcome = null) {
  const feed = document.getElementById('feed');
  const div = document.createElement('div');
  const outStatus = (outcome && outcome.status) ? outcome.status : '';
  const extraCls = outStatus === 'fail' ? ' outcome-fail' : (outStatus === 'warn' ? ' outcome-warn' : '');
  div.className = 'item ' + cls + extraCls;
  let html = `<div class="meta">${esc(meta)}</div>`;
  if (execText) {
    html += `<div class="exec-line"><span class="exec-tag">计划执行</span>${esc(execText)}</div>`;
  }
  if (intent) {
    const iCls = sameIntent ? 'intent-line same-intent' : 'intent-line';
    const iTag = sameIntent ? '同上意图' : '意图';
    html += `<div class="${iCls}"><span class="intent-tag">${iTag}</span>${esc(intent)}</div>`;
  }
  if (body) {
    const bodyPrefix = (intent || execText) ? `<span class="thought-tag">预期思考</span>` : '';
    html += `<div class="thought-body">${bodyPrefix}${esc(body)}</div>`;
  }
  if (outcome && (outcome.summary || (Array.isArray(outcome.steps) && outcome.steps.length))) {
    const rCls = outStatus === 'fail' ? 'result-line fail' : (outStatus === 'warn' ? 'result-line warn' : 'result-line');
    const rTag = outStatus === 'fail' ? '失败/空挥' : (outStatus === 'warn' ? '实际(偏差)' : '实际结果');
    html += `<div class="${rCls}"><span class="result-tag">${rTag}</span>${esc(outcome.summary || '')}${renderStepPills(outcome.steps)}</div>`;
  }
  div.innerHTML = html;
  feed.prepend(div);
  while (feed.children.length > 50) feed.removeChild(feed.lastChild);
}

async function togglePause() {
  await fetch('/pause', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({paused: !isPaused})
  });
}

async function toggleLang() {
  try {
    await fetch('/toggle-lang', { method: 'POST' });
  } catch {}
}

function renderPause(p) {
  isPaused = !!p;
  const badge = document.getElementById('pauseBadge');
  const btn = document.getElementById('btnPause');
  if (isPaused) {
    badge.textContent = '已暂停 AI';
    badge.className = 'badge warn';
    btn.textContent = '继续 AI';
    btn.className = 'btn resume';
  } else {
    badge.textContent = 'AI 运行中';
    badge.className = 'badge ok';
    btn.textContent = '暂停 AI';
    btn.className = 'btn danger';
  }
}

async function sendDirective() {
  const inp = document.getElementById('dirInput');
  const text = inp.value.trim();
  if (!text) return;
  const persistent = document.getElementById('dirPersist').checked;
  const res = await fetch('/directive', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text, persistent})
  });
  if (res.ok) inp.value = '';
}

async function clearDirectives() {
  await fetch('/directive', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({clear: true})
  });
  persistCount = 0;
  document.getElementById('dirMeta').textContent = '持久指令 0 条';
  addFeed('directive', '系统', '已清空人类指令');
}

async function loadSample() {
  try {
    const res = await fetch('/sample');
    if (!res.ok) {
      addFeed('directive', '系统', '未找到示例帧 samples/stage1_frame.json');
      return;
    }
    const frame = await res.json();
    renderFrame(frame);
    addFeed('thought', '离线预览', `已加载第一关示例帧 (${frame.world?.map_name || 'map0001'})`);
  } catch (e) {
    addFeed('directive', '错误', String(e));
  }
}

let lastRenderedFrame = null;
let lastUiOptionsHtml = '';
let lastEvListHtml = '';
let pendingFrame = null;
let renderRafId = 0;
const gridCache = {
  mode: '',
  width: 0,
  height: 0,
  cells: [],
  overlayEl: null,
  lastOverlayHtml: '',
  lastNonGridHtml: '',
};

function scheduleRenderFrame(frame) {
  pendingFrame = frame;
  if (!renderRafId) {
    renderRafId = requestAnimationFrame(() => {
      renderRafId = 0;
      if (pendingFrame) {
        const f = pendingFrame;
        pendingFrame = null;
        renderFrame(f);
      }
    });
  }
}

function renderFrame(f) {
  lastRenderedFrame = f;
  const w = f.world || {};
  const sp = (f.self || {}).public || {};
  const pw = sp.powers || {};
  const mode = w.mode || '-';

  document.getElementById('frameMeta').textContent =
    `frame ${f.frame_id ?? '-'} · mode ${mode}${w.stale ? ' (transition)' : ''} · scene ${w.scene || '-'}`;
  const rawDrawer = document.getElementById('rawJsonDrawer');
  if (rawDrawer && rawDrawer.classList.contains('open')) {
    document.getElementById('rawJson').textContent = JSON.stringify(f, null, 2);
  }

  document.getElementById('stMap').textContent = w.map_name || '-';
  document.getElementById('stSec').textContent = w.section_name || '-';
  document.getElementById('stPos').textContent = sp.position ? `(${sp.position.x}, ${sp.position.y})` : '-';
  const faceText = sp.facing ? `${sp.facing} ${DIR_ARROW[sp.facing] || ''}${sp.facing_char ? ` (${sp.facing_char})` : ''}` : '-';
  document.getElementById('stFace').textContent = faceText;

  document.getElementById('boardWrap').classList.toggle('shaking', !!w.screen_shake);

  const flagEl = document.getElementById('stFlag');
  const flags = [];
  if (w.dialogue_waiting) flags.push('▼ 等待翻页');
  if (w.sentence_legal_playing) flags.push('✨ 改句生效演出');
  if (w.esc_hint_visible) flags.push('💡 按 Esc 思考');
  if (w.ending_video_playing) flags.push('🎬 结局动画');
  if (w.eye_opening) flags.push('👁️ 睁眼演出');
  if (w.save_hint_visible) flags.push('💾 自动存档');
  if (w.screen_shake) flags.push('画面震动');
  if (sp.pulling) flags.push(sp.pulling_target && sp.pulling_target.char ? `🔒 拉字锁定 (${sp.pulling_target.char})` : '🔒 拉字锁定');
  if (w.transition_reason) flags.push(w.transition_reason);
  if (flags.length) {
    flagEl.style.display = 'inline-block';
    flagEl.textContent = flags.join(' · ');
  } else {
    flagEl.style.display = 'none';
  }

  document.getElementById('pDel').classList.toggle('on', !!pw.backspace);
  document.getElementById('pPush').classList.toggle('on', !!pw.push);
  document.getElementById('pSplit').classList.toggle('on', !!pw.split);
  document.getElementById('pUndo').classList.toggle('on', !!pw.ctrl_z);

  // UI Panel (TitleScreen / EscMenu)
  const ui = w.ui;
  const uiArea = document.getElementById('uiArea');
  if (ui) {
    uiArea.style.display = 'flex';
    document.getElementById('uiTitle').textContent = `界面菜单 (${ui.kind || mode})`;
    const opts = Array.isArray(ui.options) ? ui.options : [];
    const sel = Number(ui.selected_index ?? -1);
    const uiOptsHtml = opts.map((o, i) =>
      `<span class="chip ${i === sel ? 'sel' : ''}">${i === sel ? '▶ ' : ''}${esc(o)}</span>`
    ).join('');
    if (uiOptsHtml !== lastUiOptionsHtml) {
      document.getElementById('uiOptions').innerHTML = uiOptsHtml;
      lastUiOptionsHtml = uiOptsHtml;
    }
    const murmurEl = document.getElementById('uiMurmur');
    if (ui.murmur) {
      murmurEl.style.display = 'block';
      murmurEl.textContent = `内心独白：${ui.murmur}`;
    } else {
      murmurEl.style.display = 'none';
    }
    const hintsEl = document.getElementById('uiHints');
    const hints = Array.isArray(ui.revealed_hints) ? ui.revealed_hints : [];
    const ctrls = Array.isArray(ui.controls_hint) ? ui.controls_hint : [];
    const lines = [];
    if (hints.length) lines.push(`已解锁提示：\n${hints.join('\n')}`);
    if (ctrls.length) lines.push(`可用按键：${ctrls.join(' · ')}`);
    if (lines.length) {
      hintsEl.style.display = 'block';
      hintsEl.textContent = lines.join('\n');
    } else {
      hintsEl.style.display = 'none';
    }
  } else {
    uiArea.style.display = 'none';
  }

  // Grid rendering (incremental DOM diff)
  const rows = Array.isArray(w.grid_rows) ? w.grid_rows : [];
  const stage = document.getElementById('gridStage');
  if (rows.length) {
    const height = (w.grid_size && w.grid_size.height) || rows.length;
    const width = (w.grid_size && w.grid_size.width) || Array.from(rows[0]).length || 32;
    if (gridCache.mode !== 'grid' || gridCache.width !== width || gridCache.height !== height) {
      stage.style.gridTemplateColumns = `repeat(${width}, minmax(0, 1fr))`;
      stage.style.gridTemplateRows = `repeat(${height}, minmax(0, 1fr))`;
      stage.style.aspectRatio = `${width} / ${height}`;
      stage.textContent = '';
      const frag = document.createDocumentFragment();
      const cells = new Array(width * height);
      for (let i = 0; i < width * height; i++) {
        const el = document.createElement('div');
        el.className = 'cell empty';
        const textNode = document.createTextNode('·');
        el.appendChild(textNode);
        frag.appendChild(el);
        cells[i] = { el, textNode, dirEl: null, ch: '·', cls: 'cell empty', style: '', tip: '', arrow: '' };
      }
      const overlayEl = document.createElement('div');
      overlayEl.style.cssText = 'position:absolute;inset:0;pointer-events:none;';
      frag.appendChild(overlayEl);
      stage.appendChild(frag);
      gridCache.mode = 'grid';
      gridCache.width = width;
      gridCache.height = height;
      gridCache.cells = cells;
      gridCache.overlayEl = overlayEl;
      gridCache.lastOverlayHtml = '';
      gridCache.lastNonGridHtml = '';
    }

    const styledMap = new Map();
    if (Array.isArray(w.styled_cells)) {
      for (const sc of w.styled_cells) {
        styledMap.set(`${sc.x},${sc.y}`, sc);
      }
    }

    const vpX = (w.viewport && Number.isFinite(w.viewport.x)) ? w.viewport.x : 0;
    const vpY = (w.viewport && Number.isFinite(w.viewport.y)) ? w.viewport.y : 0;
    const px = sp.position ? sp.position.x : -999;
    const py = sp.position ? sp.position.y : -999;
    const arrow = DIR_ARROW[sp.facing] || '';
    const cells = gridCache.cells;

    let idx = 0;
    for (let y = 0; y < height; y++) {
      const chars = Array.from(rows[y] || '');
      for (let x = 0; x < width; x++, idx++) {
        const wx = vpX + x;
        const wy = vpY + y;
        const ch = chars[x] ?? '＿';
        const sc = styledMap.size ? styledMap.get(`${wx},${wy}`) : undefined;
        const hasPlayerPos = (px !== null && py !== null);
        const isPlayer = hasPlayerPos ? (wx === px && wy === py) : (ch === 'Ｍ');
        const isEmpty = !isPlayer && (ch === '＿' || ch === ' ' || ch === '');

        let cls = 'cell';
        if (isEmpty) cls += ' empty';
        if (isPlayer) {
          cls += sp.pulling ? ' player pulling' : ' player';
        }
        if (sc) {
          if (sc.typed) cls += ' typed';
          if (sc.glow) cls += ' glow';
          if (sc.dialog_end) cls += ' dialog-end';
        }

        let styleText = '';
        if (sc) {
          if (typeof sc.color === 'string' && /^#[0-9a-fA-F]{3,8}$/.test(sc.color) && sc.color.toLowerCase() !== '#ffffff' && !isPlayer) {
            styleText += `color:${sc.color};`;
          }
          if (sc.rotation) {
            styleText += `transform:rotate(${Number(sc.rotation)}deg);`;
          }
          if (typeof sc.opacity === 'number' && !isPlayer) {
            styleText += `opacity:${sc.opacity};`;
          }
        }

        const playerCh = (ch === 'Ｍ' || ch === '＿' || ch === ' ' || ch === '') ? '我' : ch;
        const tip = isPlayer
          ? `玩家 ${playerCh} (${wx},${wy}) 朝向 ${sp.facing || '-'}`
          : `(${wx},${wy}) ${ch}${sc ? ` [${sc.color}${sc.typed ? ' typed' : ''}${sc.glow ? ' glow' : ''}${typeof sc.opacity === 'number' ? ' α=' + sc.opacity : ''}]` : ''}`;
        const displayCh = isEmpty ? '·' : (isPlayer ? playerCh : ch);
        const dirArrow = (isPlayer && arrow) ? arrow : '';

        const c = cells[idx];
        if (c.cls !== cls) {
          c.el.className = cls;
          c.cls = cls;
        }
        if (c.style !== styleText) {
          c.el.style.cssText = styleText;
          c.style = styleText;
        }
        if (c.ch !== displayCh) {
          c.textNode.nodeValue = displayCh;
          c.ch = displayCh;
        }
        if (c.arrow !== dirArrow) {
          if (dirArrow) {
            if (!c.dirEl) {
              c.dirEl = document.createElement('span');
              c.dirEl.className = 'dir-tag';
              c.el.appendChild(c.dirEl);
            }
            c.dirEl.textContent = dirArrow;
          } else if (c.dirEl) {
            c.el.removeChild(c.dirEl);
            c.dirEl = null;
          }
          c.arrow = dirArrow;
        }
        if (c.tip !== tip) {
          c.el.title = tip;
          c.tip = tip;
        }
      }
    }

    const overlayParts = [];
    // Visual hints overlay (already drawn on screen)
    if (Array.isArray(w.visual_hints)) {
      for (const h of w.visual_hints) {
        const left = ((h.x - vpX) / width) * 100;
        const top = ((h.y - vpY) / height) * 100;
        const ww = (h.w / width) * 100;
        const hh = (h.h / height) * 100;
        overlayParts.push(`<div class="hint-box" style="left:${left}%;top:${top}%;width:${ww}%;height:${hh}%"></div>`);
      }
    }
    // SentenceLegal positive feedback glow box
    if (w.sentence_legal_rect && typeof w.sentence_legal_rect === 'object') {
      const lr = w.sentence_legal_rect;
      const left = ((lr.x - vpX) / width) * 100;
      const top = ((lr.y - vpY) / height) * 100;
      const ww = (lr.w / width) * 100;
      const hh = (lr.h / height) * 100;
      overlayParts.push(`<div class="legal-box" style="left:${left}%;top:${top}%;width:${ww}%;height:${hh}%" title="改句/解谜生效"></div>`);
    }
    // Story text highlight cells
    if (Array.isArray(w.highlight_cells)) {
      for (const hc of w.highlight_cells) {
        const left = ((hc.x - vpX) / width) * 100;
        const top = ((hc.y - vpY) / height) * 100;
        const ww = (1 / width) * 100;
        const hh = (1 / height) * 100;
        overlayParts.push(`<div class="legal-box" style="left:${left}%;top:${top}%;width:${ww}%;height:${hh}%" title="画面文字高亮"></div>`);
      }
    }
    const overlayHtml = overlayParts.join('');
    if (overlayHtml !== gridCache.lastOverlayHtml) {
      gridCache.overlayEl.innerHTML = overlayHtml;
      gridCache.lastOverlayHtml = overlayHtml;
    }
  } else {
    let nonGridMode = 'empty';
    let nonGridHtml = '';
    if (ui && Array.isArray(ui.options) && ui.options.length) {
      nonGridMode = 'ui';
      const sel = Number(ui.selected_index ?? -1);
      const itemsHtml = ui.options.map((o, i) =>
        `<div style="padding:10px 24px;border-radius:8px;font-size:20px;letter-spacing:2px;${i === sel ? 'background:rgba(122,162,247,.18);color:#fff;border:1px solid rgba(122,162,247,.55);font-weight:700;' : 'color:var(--muted);'}">${i === sel ? '▶ ' : '&nbsp;&nbsp;'}${esc(o)}</div>`
      ).join('');
      nonGridHtml = `<div style="display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;width:100%;height:100%">
        <div style="font-size:12px;color:var(--muted);letter-spacing:1px">${esc(ui.kind || mode)}</div>
        ${itemsHtml}
      </div>`;
    } else if (w.ending_video_playing) {
      nonGridMode = 'ending';
      const cap = w.ending_video_caption || w.dialogue_text || '（画面播放中…）';
      nonGridHtml = `<div style="display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;width:100%;height:100%;padding:28px;text-align:center">
        <div style="font-size:13px;color:var(--warn);font-family:var(--mono)">🎬 结局动画 (${esc(w.ending_video_time ?? 0)}s)</div>
        <div style="font-size:20px;line-height:1.65;color:#f8fafc;white-space:pre-wrap;max-width:85%">${esc(cap)}</div>
      </div>`;
    } else {
      nonGridHtml = `<div style="display:grid;place-items:center;color:var(--muted);font-size:13px">当前场景 (${esc(w.scene || mode)}) 无汉字地图网格</div>`;
    }
    if (gridCache.mode !== nonGridMode || gridCache.lastNonGridHtml !== nonGridHtml) {
      stage.style.gridTemplateColumns = '1fr';
      stage.style.gridTemplateRows = '1fr';
      stage.style.aspectRatio = '32 / 18';
      stage.innerHTML = nonGridHtml;
      gridCache.mode = nonGridMode;
      gridCache.width = 0;
      gridCache.height = 0;
      gridCache.cells = [];
      gridCache.overlayEl = null;
      gridCache.lastOverlayHtml = '';
      gridCache.lastNonGridHtml = nonGridHtml;
    }
  }

  // Events (always keep bar visible to prevent bottom layout jump)
  const evs = Array.isArray(f.events) ? f.events : [];
  const evList = document.getElementById('eventsList');
  const evHtml = evs.length
    ? evs.map(e => {
        const txt = e.text ? `${e.kind}: ${e.text}` : `${e.kind}: ${JSON.stringify(e.data || {})}`;
        return `<span class="chip ev" title="${esc(txt)}">${esc(txt)}</span>`;
      }).join('')
    : '<span class="ev-empty">本帧无增量事件</span>';
  if (evHtml !== lastEvListHtml) {
    evList.innerHTML = evHtml;
    lastEvListHtml = evHtml;
  }
}

let replayMode = false;
let replayImported = false;
let replayFrames = [];
let replayThoughts = [];
let replayIdx = 0;
let replayTimer = null;
let liveLatestFrame = null;

function stopReplayTimer() {
  if (replayTimer) {
    clearInterval(replayTimer);
    replayTimer = null;
  }
  const btn = document.getElementById('btnReplayPlay');
  if (btn) btn.textContent = '▶ 播放';
}

function restartReplayTimerIfPlaying() {
  if (!replayTimer) return;
  stopReplayTimer();
  toggleReplayPlay();
}

function toggleReplayPlay() {
  if (!replayMode || !replayFrames.length) return;
  if (replayTimer) {
    stopReplayTimer();
    return;
  }
  if (replayIdx >= replayFrames.length - 1) replayIdx = 0;
  const speed = Number(document.getElementById('replaySpeed').value || 1);
  const intervalMs = Math.max(80, Math.round(450 / speed));
  document.getElementById('btnReplayPlay').textContent = '⏸ 暂停';
  replayTimer = setInterval(() => {
    if (replayIdx >= replayFrames.length - 1) {
      stopReplayTimer();
      return;
    }
    seekReplay(replayIdx + 1);
  }, intervalMs);
}

function stepReplay(delta) {
  if (!replayMode || !replayFrames.length) return;
  stopReplayTimer();
  seekReplay(replayIdx + delta);
}

function findMatchingThought(frameId) {
  if (frameId == null || !replayThoughts.length) return null;
  let best = null;
  for (const item of replayThoughts) {
    const d = item.data || item;
    if (!d || d.frame_id == null) continue;
    if (Number(d.frame_id) <= Number(frameId)) best = d;
  }
  return best;
}

function seekReplay(idx) {
  if (!replayFrames.length) return;
  replayIdx = Math.max(0, Math.min(replayFrames.length - 1, idx));
  const slider = document.getElementById('replaySlider');
  slider.max = String(Math.max(0, replayFrames.length - 1));
  slider.value = String(replayIdx);
  const f = replayFrames[replayIdx];
  renderFrame(f);
  const mapName = (f.world && f.world.map_name) || (f.world && f.world.scene) || '-';
  document.getElementById('replayInfo').textContent = `${replayIdx + 1} / ${replayFrames.length} · #${f.frame_id ?? '-'} · ${mapName}`;
  const noteEl = document.getElementById('replayNote');
  const matched = findMatchingThought(f.frame_id);
  if (matched) {
    const ex = formatExecution(matched.action || matched.tool, matched.params);
    const parts = [];
    if (ex) parts.push(`计划：${ex}`);
    if (matched.intent) parts.push(`意图：${matched.intent}`);
    if (matched.outcome && matched.outcome.summary) parts.push(`实际：${matched.outcome.summary}`);
    if (matched.thought) parts.push(`思考：${matched.thought}`);
    noteEl.textContent = parts.join(' ｜ ') || matched.reason || '';
    noteEl.style.display = noteEl.textContent ? 'block' : 'none';
  } else {
    noteEl.style.display = 'none';
  }
}

async function enterReplayMode(frames, thoughts, isImported) {
  stopReplayTimer();
  replayMode = true;
  replayImported = !!isImported;
  replayFrames = Array.isArray(frames) ? frames : [];
  replayThoughts = Array.isArray(thoughts) ? thoughts : [];
  document.getElementById('replayBar').classList.add('active');
  document.getElementById('replayBadge').textContent = isImported ? '离线回放' : '回放模式';
  document.getElementById('btnReplayToggle').className = 'btn danger';
  document.getElementById('btnReplayToggle').textContent = '退出回放';
  if (replayFrames.length) {
    seekReplay(isImported ? 0 : replayFrames.length - 1);
  } else {
    document.getElementById('replayInfo').textContent = '0 / 0（暂无录制帧）';
    document.getElementById('replayNote').style.display = 'none';
  }
}

function exitReplayMode() {
  stopReplayTimer();
  replayMode = false;
  replayImported = false;
  document.getElementById('replayBar').classList.remove('active');
  document.getElementById('btnReplayToggle').className = 'btn';
  document.getElementById('btnReplayToggle').textContent = '回放时间轴';
  if (liveLatestFrame) renderFrame(liveLatestFrame);
}

async function toggleReplayMode() {
  if (replayMode) {
    exitReplayMode();
    return;
  }
  try {
    const res = await fetch('/replay-data');
    if (!res.ok) throw new Error('无法拉取回放数据');
    const data = await res.json();
    enterReplayMode(data.frames || [], data.thoughts || [], false);
  } catch (err) {
    addFeed('directive', '回放失败', String(err));
  }
}

function importReplayFile(input) {
  const file = input.files && input.files[0];
  input.value = '';
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      const text = String(reader.result || '').trim();
      let frames = [];
      let thoughts = [];
      if (file.name.toLowerCase().endsWith('.jsonl')) {
        for (const line of text.split(/\r?\n/)) {
          const s = line.trim();
          if (!s) continue;
          const rec = JSON.parse(s);
          const ev = rec && rec.event ? rec.event : rec;
          if (!ev || typeof ev !== 'object') continue;
          if (ev.type === 'state' && ev.frame) frames.push(ev.frame);
          else if (ev.type === 'thought' || ev.type === 'directive') thoughts.push(ev);
          else if (ev.type === 'semantic_frame') frames.push(ev);
        }
      } else {
        const data = JSON.parse(text || '{}');
        frames = Array.isArray(data) ? data : (Array.isArray(data.frames) ? data.frames : []);
        thoughts = Array.isArray(data.thoughts) ? data.thoughts : [];
      }
      if (!frames.length) {
        addFeed('directive', '导入失败', '回放文件中未找到 frames 数据');
        return;
      }
      enterReplayMode(frames, thoughts, true);
      addFeed('thought', '离线回放', `已导入 ${file.name}（共 ${frames.length} 帧）`);
    } catch (err) {
      addFeed('directive', '导入失败', String(err));
    }
  };
  reader.readAsText(file, 'utf-8');
}

function toggleRawJson(force) {
  const drawer = document.getElementById('rawJsonDrawer');
  const btn = document.getElementById('btnRawJson');
  const open = typeof force === 'boolean' ? force : !drawer.classList.contains('open');
  drawer.classList.toggle('open', open);
  btn.classList.toggle('active', open);
  if (open && (lastRenderedFrame || liveLatestFrame)) {
    document.getElementById('rawJson').textContent = JSON.stringify(lastRenderedFrame || liveLatestFrame, null, 2);
  }
}

function copyRawJson() {
  const src = lastRenderedFrame || liveLatestFrame;
  const txt = src ? JSON.stringify(src, null, 2) : (document.getElementById('rawJson').textContent || '{}');
  const btn = document.getElementById('btnCopyJson');
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(() => {
      btn.textContent = '已复制';
      setTimeout(() => { btn.textContent = '复制'; }, 1200);
    }).catch(() => {});
  }
}

let aiCfg = {
  ws_uri: 'ws://127.0.0.1:8769',
  mcp_url: 'http://127.0.0.1:8783/mcp',
  token: '',
  has_token: false,
  python_exe: 'python',
  bridge_py: '../gamejack-protocol/mcp_bridge.py',
  gateway_online: false,
  game_online: false
};
let aiTab = 'direct';
let aiTokenShown = false;
let aiPresets = {};
let aiStatusTimer = null;

function applyAiPresetFields(key, forceModel) {
  const p = aiPresets[key];
  if (!p) return;
  document.getElementById('aiApiType').value = p.api_type || 'openai';
  if (p.base_url !== undefined && (key !== 'custom' || forceModel)) {
    document.getElementById('aiBaseUrl').value = p.base_url || '';
  }
  const dl = document.getElementById('aiModelList');
  dl.innerHTML = (p.models || []).map(m => `<option value="${esc(m)}">`).join('');
  if (forceModel || !document.getElementById('aiModel').value.trim()) {
    document.getElementById('aiModel').value = p.model || '';
  }
  document.getElementById('aiApiKey').placeholder = p.needs_key === false ? '本地模型可留空' : 'sk-...';
}

function onAiPresetChange() {
  const key = document.getElementById('aiPreset').value;
  applyAiPresetFields(key, true);
}

function toggleAiApiKey() {
  const inp = document.getElementById('aiApiKey');
  const btn = document.getElementById('btnToggleApiKey');
  if (inp.type === 'password') {
    inp.type = 'text';
    btn.textContent = '隐藏';
  } else {
    inp.type = 'password';
    btn.textContent = '显示';
  }
}

function renderDriverStatus(st) {
  if (!st) return;
  const badge = document.getElementById('aiDriverBadge');
  badge.textContent = st.running ? `运行中 · ${st.model || st.provider}` : '未启动';
  badge.className = 'badge ' + (st.running ? 'ok' : 'warn');
  document.getElementById('aiDriverStats').textContent =
    `轮次 ${st.turns ?? 0} · 输入 ${st.in_tokens ?? 0} tok · 输出 ${st.out_tokens ?? 0} tok`;
  document.getElementById('btnStopBuiltinAi').style.display = st.running ? 'inline-block' : 'none';
  document.getElementById('btnStartBuiltinAi').textContent = st.running ? '重新启动' : '启动内置 AI';
  const errEl = document.getElementById('aiDriverErr');
  if (st.last_error) {
    errEl.style.display = 'block';
    errEl.textContent = st.last_error;
  } else {
    errEl.style.display = 'none';
  }
}

async function refreshDriverStatus() {
  try {
    const res = await fetch('/ai/status');
    if (!res.ok) return;
    const data = await res.json();
    if (data.presets && typeof data.presets === 'object') {
      const firstInit = Object.keys(aiPresets).length === 0;
      aiPresets = data.presets;
      if (firstInit) {
        applyAiPresetFields(document.getElementById('aiPreset').value || 'deepseek', true);
      }
    }
    renderDriverStatus(data.status || data);
  } catch {}
}

async function startBuiltinAi() {
  const errEl = document.getElementById('aiDriverErr');
  errEl.style.display = 'none';
  const payload = {
    provider: document.getElementById('aiPreset').value,
    api_type: document.getElementById('aiApiType').value,
    base_url: document.getElementById('aiBaseUrl').value.trim(),
    model: document.getElementById('aiModel').value.trim(),
    api_key: document.getElementById('aiApiKey').value.trim()
  };
  try {
    const res = await fetch('/ai/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok || data.ok === false) {
      errEl.style.display = 'block';
      errEl.textContent = data.error || '启动失败';
      return;
    }
    renderDriverStatus(data.status);
  } catch (err) {
    errEl.style.display = 'block';
    errEl.textContent = String(err);
  }
}

async function stopBuiltinAi() {
  try {
    const res = await fetch('/ai/stop', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    const data = await res.json();
    if (data.status) renderDriverStatus(data.status);
  } catch {}
}

function getEffectiveMcpUrl() {
  const inp = document.getElementById('aiMcpUrl');
  return (inp && inp.value.trim()) || aiCfg.mcp_url || 'http://127.0.0.1:8783/mcp';
}

function getEffectiveToken() {
  if (!aiCfg.has_token) return '<YOUR_MCP_TOKEN>';
  return aiTokenShown ? aiCfg.token : '•'.repeat(Math.min(28, aiCfg.token.length || 16));
}

function renderAiTokenField() {
  document.getElementById('aiTokenVal').value = aiCfg.has_token
    ? (aiTokenShown ? aiCfg.token : '•'.repeat(Math.min(28, aiCfg.token.length || 16)))
    : '（未找到 mcp_token.txt，请先启动 start_suite.ps1）';
  document.getElementById('btnToggleToken').textContent = aiTokenShown ? '隐藏' : '显示';
}

function renderAiSnippet() {
  const url = getEffectiveMcpUrl();
  const tok = aiCfg.has_token ? (aiTokenShown ? aiCfg.token : '<YOUR_MCP_TOKEN>') : '<YOUR_MCP_TOKEN>';
  const py = aiCfg.python_exe || 'python';
  const br = aiCfg.bridge_py || '../gamejack-protocol/mcp_bridge.py';
  let txt = '';
  if (aiTab === 'http') {
    txt = JSON.stringify({
      mcpServers: {
        gamejack_wordgame: {
          url: url,
          headers: { Authorization: `Bearer ${tok}` }
        }
      }
    }, null, 2);
    document.getElementById('aiConfigHint').textContent = aiTokenShown
      ? '已填入真实 Token，可直接复制到支持 Streamable HTTP 的 MCP 客户端。'
      : '点右上「显示」可把真实 Token 填入片段，或点击复制时自动使用真实 Token。';
  } else if (aiTab === 'codex') {
    txt = [
      '[mcp_servers.gamejack_wordgame]',
      `url = ${JSON.stringify(url)}`,
      `http_headers = { Authorization = "Bearer ${tok}" }`
    ].join('\n');
    document.getElementById('aiConfigHint').textContent = '粘贴到 ~/.codex/config.toml 中即可接入。';
  } else if (aiTab === 'stdio') {
    txt = JSON.stringify({
      mcpServers: {
        gamejack_wordgame: {
          command: py,
          args: [br, '--uri', aiCfg.ws_uri || 'ws://127.0.0.1:8769']
        }
      }
    }, null, 2);
    document.getElementById('aiConfigHint').textContent = '本地直连无需 MCP HTTP 网关与 Token，直接连游戏 WebSocket。';
  } else {
    txt = [
      '请使用 GameJack MCP 工具试玩《文字遊戲：第零章》：',
      '1. 先调用 gamejack_join（name 可自定义），再查看 semantic_frame。',
      '2. 仅依据帧内 grid_rows、dialogue_text、ui 与 available_actions 决策，不读攻略或记忆。',
      '3. 每次调用 gamejack_act / gamejack_act_batch 时尽量填写中文 intent 与 thought，连续移动优先使用 batch。',
      '4. 若收到 paused_by_human 或 aborted_by_human_directive，请停下来听取人类指示后再继续。'
    ].join('\n');
    document.getElementById('aiConfigHint').textContent = '发给 AI Agent 的开玩提示词模板。';
  }
  document.getElementById('aiConfigCode').textContent = txt;
}

function selectAiTab(tab) {
  aiTab = tab;
  const isDirect = tab === 'direct';
  document.getElementById('tabDirect').classList.toggle('active', isDirect);
  document.getElementById('tabHttp').classList.toggle('active', tab === 'http');
  document.getElementById('tabCodex').classList.toggle('active', tab === 'codex');
  document.getElementById('tabStdio').classList.toggle('active', tab === 'stdio');
  document.getElementById('tabPrompt').classList.toggle('active', tab === 'prompt');
  document.getElementById('directAiPane').classList.toggle('active', isDirect);
  document.getElementById('mcpAiPane').classList.toggle('active', !isDirect);
  if (!isDirect) renderAiSnippet();
}

function onAiMcpUrlInput() {
  try {
    const v = document.getElementById('aiMcpUrl').value.trim();
    if (v) localStorage.setItem('wg_mcp_url', v);
    else localStorage.removeItem('wg_mcp_url');
  } catch {}
  renderAiSnippet();
}

function resetAiMcpUrl() {
  try { localStorage.removeItem('wg_mcp_url'); } catch {}
  document.getElementById('aiMcpUrl').value = aiCfg.mcp_url || 'http://127.0.0.1:8783/mcp';
  renderAiSnippet();
}

function toggleAiToken() {
  aiTokenShown = !aiTokenShown;
  renderAiTokenField();
  renderAiSnippet();
}

function copyTextWithFeedback(txt, btnId, doneLabel) {
  const btn = document.getElementById(btnId);
  const orig = btn.textContent;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(() => {
      btn.textContent = doneLabel || '已复制';
      setTimeout(() => { btn.textContent = orig; }, 1300);
    }).catch(() => {});
  }
}

function copyAiToken() {
  if (!aiCfg.has_token) return;
  copyTextWithFeedback(aiCfg.token, 'btnCopyToken', '已复制');
}

function copyAiConfig() {
  const url = getEffectiveMcpUrl();
  const realTok = aiCfg.has_token ? aiCfg.token : '<YOUR_MCP_TOKEN>';
  let out = document.getElementById('aiConfigCode').textContent || '';
  if (aiTab === 'http' || aiTab === 'codex') {
    out = out.replace('<YOUR_MCP_TOKEN>', realTok);
  }
  copyTextWithFeedback(out, 'btnCopyConfig', '已复制');
}

function renderModStatus(ms) {
  if (!ms) return;
  const el = document.getElementById('aiModStatus');
  if (!ms.exe_exists) {
    el.textContent = '未检测到游戏';
    el.className = 'badge warn';
  } else if (ms.installed) {
    el.textContent = 'Mod 已安装';
    el.className = 'badge ok';
  } else {
    el.textContent = 'Mod 未安装';
    el.className = 'badge warn';
  }
  document.getElementById('aiGameDirHint').textContent = ms.game_dir || '未找到 Steam《文字遊戲：第零章》目录';
  document.getElementById('aiGameDirHint').title = ms.game_dir || '';
}

async function refreshModStatus() {
  try {
    const res = await fetch('/mod/status');
    if (res.ok) renderModStatus(await res.json());
  } catch {}
}

async function modAction(endpoint, btnId) {
  const btn = document.getElementById(btnId);
  const orig = btn.textContent;
  btn.disabled = true;
  try {
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}'
    });
    const data = await res.json();
    if (!res.ok || data.ok === false) {
      btn.textContent = data.error ? '失败' : orig;
      const errEl = document.getElementById('aiDriverErr');
      if (errEl && data.error) {
        errEl.style.display = 'block';
        errEl.textContent = data.error;
      }
      setTimeout(() => { btn.textContent = orig; }, 1600);
    } else {
      renderModStatus(data);
      btn.textContent = endpoint.includes('launch') ? (data.already_running ? '已运行' : '已启动') : '已完成';
      setTimeout(() => { btn.textContent = orig; }, 1400);
    }
  } catch (err) {
    btn.textContent = orig;
  } finally {
    btn.disabled = false;
  }
}

async function refreshAiConfig() {
  try {
    const res = await fetch('/mcp-config');
    if (res.ok) {
      aiCfg = await res.json();
    }
  } catch {}
  const gEl = document.getElementById('aiGameStatus');
  gEl.textContent = aiCfg.game_online ? `游戏已连接 (${aiCfg.ws_uri})` : `游戏未连接 (${aiCfg.ws_uri})`;
  gEl.className = 'badge ' + (aiCfg.game_online ? 'ok' : 'warn');
  const gwEl = document.getElementById('aiGwStatus');
  gwEl.textContent = aiCfg.gateway_online ? 'MCP 网关在线' : 'MCP 网关未启动';
  gwEl.className = 'badge ' + (aiCfg.gateway_online ? 'ok' : 'warn');
  const tokEl = document.getElementById('aiTokStatus');
  tokEl.textContent = aiCfg.has_token ? 'Token 已就绪' : '缺少 Token 文件';
  tokEl.className = 'badge ' + (aiCfg.has_token ? 'ok' : 'warn');
  let saved = '';
  try { saved = localStorage.getItem('wg_mcp_url') || ''; } catch {}
  document.getElementById('aiMcpUrl').value = saved || aiCfg.mcp_url || 'http://127.0.0.1:8783/mcp';
  renderAiTokenField();
  if (aiTab !== 'direct') renderAiSnippet();
  await Promise.all([refreshDriverStatus(), refreshModStatus()]);
}

function openAiModal() {
  document.getElementById('aiModal').classList.add('open');
  selectAiTab(aiTab);
  refreshAiConfig();
  if (aiStatusTimer) clearInterval(aiStatusTimer);
  aiStatusTimer = setInterval(() => { if (!document.hidden) refreshDriverStatus(); }, 5000);
}

function closeAiModal() {
  document.getElementById('aiModal').classList.remove('open');
  if (aiStatusTimer) {
    clearInterval(aiStatusTimer);
    aiStatusTimer = null;
  }
}

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    const modal = document.getElementById('aiModal');
    if (modal && modal.classList.contains('open')) {
      closeAiModal();
      return;
    }
    const drawer = document.getElementById('rawJsonDrawer');
    if (drawer && drawer.classList.contains('open')) {
      toggleRawJson(false);
      return;
    }
  }
  if (!replayMode) return;
  const tag = (e.target && e.target.tagName || '').toLowerCase();
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
  if (e.key === 'ArrowLeft') { e.preventDefault(); stepReplay(-1); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); stepReplay(1); }
  else if (e.key === ' ') { e.preventDefault(); toggleReplayPlay(); }
});

const es = new EventSource('/events');
es.onmessage = (ev) => {
  let msg;
  try { msg = JSON.parse(ev.data); } catch { return; }
  if (msg.type === 'hello') {
    document.getElementById('feed').innerHTML = '';
    lastIntent = '';
  } else if (msg.type === 'status') {
    const b = document.getElementById('connBadge');
    b.textContent = msg.text || (msg.connected ? '已连接' : '断开');
    b.className = 'badge ' + (msg.connected ? 'ok' : 'warn');
  } else if (msg.type === 'pause') {
    renderPause(msg.paused);
  } else if (msg.type === 'state' && msg.frame) {
    liveLatestFrame = msg.frame;
    if (replayMode && !replayImported) {
      replayFrames.push(msg.frame);
      if (replayFrames.length > 2000) {
        replayFrames.shift();
        if (replayIdx > 0) replayIdx--;
      }
      const slider = document.getElementById('replaySlider');
      slider.max = String(Math.max(0, replayFrames.length - 1));
      slider.value = String(replayIdx);
    } else if (!replayMode) {
      scheduleRenderFrame(msg.frame);
    }
  } else if (msg.type === 'thought' && msg.data) {
    if (replayMode && !replayImported) {
      replayThoughts.push(msg);
      if (replayThoughts.length > 2000) replayThoughts.shift();
    }
    const d = msg.data;
    const agent = d.agent || 'AI';
    const metaParts = [agent];
    if (d.before_frame_id != null && d.frame_id != null && d.before_frame_id !== d.frame_id) {
      metaParts.push(`#${d.before_frame_id}→#${d.frame_id}`);
    } else if (d.frame_id != null) {
      metaParts.push(`#${d.frame_id}`);
    }
    if (typeof d.latency_ms === 'number') metaParts.push(`${d.latency_ms}ms`);
    if (d.ts) metaParts.push(d.ts);
    const execText = formatExecution(d.action || d.tool, d.params);
    const intent = (d.intent || '').trim();
    const sameIntent = !!intent && intent === lastIntent;
    if (intent) lastIntent = intent;
    const thought = (d.thought || '').trim();
    const fallback = (!intent && !thought && !execText) ? (d.reason || d.text || JSON.stringify(d)) : '';
    const isAct = !!d.action;
    addFeed(isAct ? 'action' : 'thought', metaParts.join(' · '), thought || fallback, intent, execText, sameIntent, d.outcome || null);
  } else if (msg.type === 'directive' && msg.data) {
    const d = msg.data;
    if (typeof d.persistent_count === 'number') {
      persistCount = d.persistent_count;
      document.getElementById('dirMeta').textContent = `持久指令 ${persistCount} 条`;
    }
    addFeed('directive', `人类指令 #${d.id}${d.persistent ? '（持久）' : '（单次）'}`, d.text);
  } else if (msg.type === 'directives_cleared') {
    persistCount = 0;
    document.getElementById('dirMeta').textContent = '持久指令 0 条';
  } else if (msg.type === 'directives_meta' && typeof msg.persistent_count === 'number') {
    persistCount = msg.persistent_count;
    document.getElementById('dirMeta').textContent = `持久指令 ${persistCount} 条`;
  }
};
</script>
</body>
</html>
"""


class Hub:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.clients: list[queue.Queue[str | None]] = []
        self.history: collections.deque[dict[str, Any]] = collections.deque(maxlen=30)
        self.replay_frames: collections.deque[dict[str, Any]] = collections.deque(maxlen=2000)
        self.replay_thoughts: collections.deque[dict[str, Any]] = collections.deque(maxlen=2000)
        self.thought_history: collections.deque[dict[str, Any]] = collections.deque(maxlen=80)
        self.latest_status: dict[str, Any] = {"type": "status", "connected": False, "text": "等待连接游戏服务…"}
        self.ai_paused = False
        self.boot_id = secrets.token_hex(6)
        self.record_path: Path | None = None
        self.directive_seq = 0
        self.one_shot_directives: list[dict[str, Any]] = []
        self.persistent_directives: list[dict[str, Any]] = []

    def set_record_path(self, path: str | None) -> None:
        p = Path(path).expanduser() if path else None
        if p is not None:
            p.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.record_path = p

    def set_paused(self, paused: bool) -> bool:
        with self.lock:
            self.ai_paused = bool(paused)
            val = self.ai_paused
        self.emit({"type": "pause", "paused": val})
        return val

    def add_directive(self, text: str, persistent: bool) -> dict[str, Any]:
        with self.lock:
            self.directive_seq += 1
            entry = {
                "id": self.directive_seq,
                "text": text,
                "persistent": persistent,
                "ts": time.strftime("%H:%M:%S"),
            }
            if persistent:
                self.persistent_directives.append(entry)
                if len(self.persistent_directives) > 10:
                    self.persistent_directives = self.persistent_directives[-10:]
            else:
                self.one_shot_directives.append(entry)
                if len(self.one_shot_directives) > 200:
                    self.one_shot_directives = self.one_shot_directives[-200:]
            entry_out = dict(entry, persistent_count=len(self.persistent_directives))
        self.emit({"type": "directive", "data": entry_out})
        return entry_out

    def clear_directives(self) -> None:
        with self.lock:
            self.one_shot_directives.clear()
            self.persistent_directives.clear()
        self.emit({"type": "directives_cleared"})

    def pop_directives_since(self, after_id: int) -> dict[str, Any]:
        with self.lock:
            one_shot = [d for d in self.one_shot_directives if int(d.get("id", 0)) > after_id]
            persistent = list(self.persistent_directives)
            latest_id = self.directive_seq
            return {
                "boot_id": self.boot_id,
                "one_shot": one_shot,
                "persistent": persistent,
                "latest_id": latest_id,
                "paused": self.ai_paused,
            }

    def emit(self, event: dict[str, Any]) -> None:
        raw = json.dumps(event, ensure_ascii=False)
        with self.lock:
            etype = event.get("type")
            if etype == "state":
                self.history.append(event)
                frame = event.get("frame")
                if isinstance(frame, dict):
                    self.replay_frames.append(frame)
            elif etype in ("thought", "directive"):
                self.thought_history.append(event)
                self.replay_thoughts.append(event)
            elif etype == "status":
                self.latest_status.update(event)
            rec_path = self.record_path
            if rec_path is not None and etype in ("state", "thought", "directive"):
                try:
                    with rec_path.open("a", encoding="utf-8") as rf:
                        rf.write(json.dumps({"ts": time.time(), "event": event}, ensure_ascii=False) + "\n")
                except Exception:
                    pass
            dead: list[queue.Queue[str | None]] = []
            for q in self.clients:
                try:
                    q.put_nowait(raw)
                except queue.Full:
                    if etype == "state":
                        try:
                            q.get_nowait()
                        except queue.Empty:
                            pass
                        try:
                            q.put_nowait(raw)
                        except queue.Full:
                            dead.append(q)
                    else:
                        dead.append(q)
            for q in dead:
                if q in self.clients:
                    self.clients.remove(q)
                while not q.empty():
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        break
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass

    def subscribe(self) -> queue.Queue[str | None]:
        q: queue.Queue[str | None] = queue.Queue(maxsize=200)
        with self.lock:
            q.put_nowait(json.dumps({"type": "hello", "boot_id": self.boot_id}, ensure_ascii=False))
            q.put_nowait(json.dumps(self.latest_status, ensure_ascii=False))
            q.put_nowait(json.dumps({"type": "pause", "paused": self.ai_paused}, ensure_ascii=False))
            if self.history:
                q.put_nowait(json.dumps(self.history[-1], ensure_ascii=False))
            for item in self.thought_history:
                q.put_nowait(json.dumps(item, ensure_ascii=False))
            q.put_nowait(json.dumps({"type": "directives_meta", "persistent_count": len(self.persistent_directives)}, ensure_ascii=False))
            self.clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str | None]) -> None:
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)


HUB = Hub()
AI_DRIVER = BuiltinAIDriver(HUB)
PENDING_WS_CMDS: queue.Queue[dict[str, Any]] = queue.Queue()
DEFAULT_GJ_URI = "ws://127.0.0.1:8769"
MCP_CFG: dict[str, Any] = {
    "ws_uri": DEFAULT_GJ_URI,
    "mcp_url": "http://127.0.0.1:8783/mcp",
    "token_file": str(BASE_DIR / "mcp_token.txt"),
    "python_exe": sys.executable,
    "bridge_py": str((BASE_DIR.parent / "gamejack-protocol" / "mcp_bridge.py").resolve()),
}


def _probe_gateway_health(mcp_url: str) -> bool:
    try:
        base = mcp_url.rstrip("/")
        if base.endswith("/mcp"):
            base = base[:-4]
        with urllib.request.urlopen(f"{base}/health", timeout=0.4) as r:
            return r.status == 200
    except Exception:
        return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, payload: dict[str, Any] | bytes, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length < 0 or length > 2 * 1024 * 1024:
            raise ValueError("Invalid Content-Length")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        payload = json.loads(raw.decode("utf-8", "replace"))
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")
        return payload

    def _validate_host_and_origin(self) -> tuple[bool, str]:
        allowed_hosts = {"127.0.0.1", "localhost", "::1"}
        host_hdr = (self.headers.get("Host") or "").strip()
        if host_hdr:
            ph = urllib.parse.urlparse(f"http://{host_hdr}")
            if (ph.hostname or "").lower() not in allowed_hosts:
                return False, "invalid_host"
        origin_hdr = (self.headers.get("Origin") or "").strip()
        if origin_hdr:
            po = urllib.parse.urlparse(origin_hdr)
            srv_port = int(self.server.server_address[1])
            if po.scheme != "http" or (po.hostname or "").lower() not in allowed_hosts or po.port != srv_port:
                return False, "invalid_origin"
        return True, ""

    def _check_web_token(self) -> bool:
        provided = (self.headers.get("X-GJ-Token") or "").strip()
        return bool(provided) and hmac.compare_digest(provided, WEB_API_TOKEN)

    def do_GET(self) -> None:
        ok_ho, err_ho = self._validate_host_and_origin()
        if not ok_ho:
            self._send_json({"ok": False, "error": err_ho}, HTTPStatus.FORBIDDEN)
            return
        if self.path == "/" or self.path.startswith("/?"):
            inject = (
                f'<meta name="gj-web-token" content="{WEB_API_TOKEN}" />'
                '<script>(function(){const t=document.querySelector(\'meta[name="gj-web-token"]\')?.content||"";'
                'const _f=window.fetch.bind(window);window.fetch=function(u,o){o=Object.assign({},o||{});'
                'const h=new Headers(o.headers||{});if(t&&!h.has("X-GJ-Token"))h.set("X-GJ-Token",t);'
                'o.headers=h;return _f(u,o);};})();</script>'
            )
            page = HTML_PAGE.replace("</head>", f"{inject}\n</head>", 1) if "</head>" in HTML_PAGE else inject + HTML_PAGE
            body = page.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/sample":
            if SAMPLE_PATH.exists():
                self._send_json(SAMPLE_PATH.read_bytes())
            else:
                self._send_json({"ok": False, "error": "sample_not_found"}, HTTPStatus.NOT_FOUND)
            return

        if self.path == "/mod/status":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            self._send_json({"ok": True, **mod_manager.mod_status()})
            return

        if self.path == "/ai/status":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            self._send_json({"ok": True, "status": AI_DRIVER.status(), "presets": PROVIDER_PRESETS})
            return

        if self.path == "/mcp-config":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            token = ""
            tok_path = Path(str(MCP_CFG.get("token_file") or ""))
            if tok_path.is_file():
                try:
                    token = tok_path.read_text(encoding="utf-8").strip()
                except Exception:
                    token = ""
            with HUB.lock:
                game_online = bool(HUB.latest_status.get("connected"))
            mcp_url = str(MCP_CFG.get("mcp_url") or "http://127.0.0.1:8783/mcp")
            self._send_json(
                {
                    "ws_uri": str(MCP_CFG.get("ws_uri") or DEFAULT_GJ_URI),
                    "mcp_url": mcp_url,
                    "token": token,
                    "has_token": bool(token),
                    "python_exe": str(MCP_CFG.get("python_exe") or sys.executable),
                    "bridge_py": str(MCP_CFG.get("bridge_py") or ""),
                    "gateway_online": _probe_gateway_health(mcp_url),
                    "game_online": game_online,
                }
            )
            return

        if self.path == "/replay-data":
            with HUB.lock:
                payload = {
                    "protocol": "0.3",
                    "game": "wordgame-ep0",
                    "frames": list(HUB.replay_frames),
                    "thoughts": list(HUB.replay_thoughts),
                }
            self._send_json(payload)
            return

        if self.path == "/export-replay":
            with HUB.lock:
                payload = {
                    "protocol": "0.3",
                    "game": "wordgame-ep0",
                    "frames": list(HUB.replay_frames),
                    "thoughts": list(HUB.replay_thoughts),
                }
            body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="wordgame_gj_replay.json"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path.startswith("/directives"):
            after_id = 0
            if "after=" in self.path:
                try:
                    qpart = self.path.split("after=", 1)[1].split("&", 1)[0]
                    after_id = int(qpart)
                except ValueError:
                    after_id = 0
            self._send_json(HUB.pop_directives_since(after_id))
            return

        if self.path == "/events":
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = HUB.subscribe()
            try:
                while True:
                    try:
                        data = q.get(timeout=15.0)
                        if data is None:
                            break
                        self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except Exception:
                pass
            finally:
                HUB.unsubscribe(q)
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        ok_ho, err_ho = self._validate_host_and_origin()
        if not ok_ho:
            self._send_json({"ok": False, "error": err_ho}, HTTPStatus.FORBIDDEN)
            return
        if self.path == "/thought":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            if (self.headers.get("Origin") or "").strip() and not self._check_web_token():
                self._send_json({"ok": False, "error": "unauthorized"}, HTTPStatus.UNAUTHORIZED)
                return
        elif not self._check_web_token():
            self._send_json({"ok": False, "error": "unauthorized"}, HTTPStatus.UNAUTHORIZED)
            return

        if self.path == "/pause":
            try:
                payload = self._read_json()
                paused = bool(payload.get("paused", False))
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "paused": HUB.set_paused(paused)})
            return

        if self.path == "/toggle-lang":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            PENDING_WS_CMDS.put({"type": "toggle_lang"})
            self._send_json({"ok": True})
            return

        if self.path == "/directive":
            try:
                payload = self._read_json()
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if payload.get("clear"):
                HUB.clear_directives()
                self._send_json({"ok": True, "persistent_count": 0})
                return
            text = str(payload.get("text") or "").strip()
            if not text:
                self._send_json({"ok": False, "error": "empty text"}, HTTPStatus.BAD_REQUEST)
                return
            entry = HUB.add_directive(text, bool(payload.get("persistent", False)))
            self._send_json({"ok": True, **entry})
            return

        if self.path in ("/mod/install", "/mod/uninstall", "/mod/launch"):
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            try:
                payload = self._read_json()
                gdir = payload.get("game_dir") or None
                if self.path == "/mod/install":
                    res = mod_manager.install_mod(gdir)
                elif self.path == "/mod/uninstall":
                    res = mod_manager.uninstall_mod(gdir)
                else:
                    res = mod_manager.launch_game(gdir, auto_install=True)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, **res})
            return

        if self.path == "/ai/start":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            try:
                payload = self._read_json()
                payload["ws_uri"] = str(MCP_CFG.get("ws_uri") or DEFAULT_GJ_URI)
                st = AI_DRIVER.start(payload)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "status": st})
            return

        if self.path == "/ai/stop":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send_json({"ok": False, "error": "loopback_only"}, HTTPStatus.FORBIDDEN)
                return
            self._send_json({"ok": True, "status": AI_DRIVER.stop()})
            return

        if self.path == "/thought":
            try:
                payload = self._read_json()
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            payload.setdefault("ts", time.strftime("%H:%M:%S"))
            HUB.emit({"type": "thought", "data": payload})
            self._send_json(b'{"ok":true}')
            return

        self.send_error(HTTPStatus.NOT_FOUND)


async def spectator_loop(uri: str) -> None:
    while True:
        try:
            async with websockets.connect(uri, proxy=None) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "type": "spectate",
                            "protocol": "0.3",
                            "name": "WordGame-Web-Spectator",
                            "spectator_view": "public",
                        }
                    )
                )
                ack = json.loads(await ws.recv())
                if ack.get("type") != "spectating":
                    HUB.emit({"type": "status", "connected": False, "text": f"旁观握手失败: {ack}"})
                    await asyncio.sleep(2.0)
                    continue
                HUB.emit({"type": "status", "connected": True, "text": "已连接 · 纯语义实时观战"})
                while True:
                    while not PENDING_WS_CMDS.empty():
                        try:
                            cmd = PENDING_WS_CMDS.get_nowait()
                            await ws.send(json.dumps(cmd, ensure_ascii=False))
                        except queue.Empty:
                            break
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=0.2)
                    except asyncio.TimeoutError:
                        continue
                    msg = json.loads(raw)
                    if msg.get("type") == "semantic_frame":
                        HUB.emit({"type": "state", "frame": msg})
        except Exception as exc:
            HUB.emit({"type": "status", "connected": False, "text": f"等待游戏启动 ({exc})，2 秒后重连…"})
            await asyncio.sleep(2.0)


def main() -> None:
    for _stream in (sys.stdout, sys.stderr):
        if _stream is not None and hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = argparse.ArgumentParser(description="GameJack Spectator & Human Directive Web UI for Word Game: Episode 0")
    parser.add_argument("--uri", default=DEFAULT_GJ_URI, help="GameJack WebSocket URI (default: ws://127.0.0.1:8769)")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8782, help="HTTP bind port (default: 8782)")
    frozen = mod_manager.is_frozen()
    parser.add_argument("--sample", action="store_true", default=frozen, help="Preload samples/stage1_frame.json on startup")
    parser.add_argument("--auto-install", action="store_true", default=frozen, help="Auto-detect Steam game directory and install override.cfg on startup")
    parser.add_argument("--open-browser", action="store_true", default=frozen, help="Open default browser automatically on startup")
    parser.add_argument("--no-browser", action="store_true", help="Disable automatic browser launch")
    parser.add_argument("--record-jsonl", default=os.environ.get("WG_SPECTATOR_RECORD_JSONL", ""), help="Optional JSONL path to stream-record all state/thought/directive events")
    parser.add_argument("--mcp-url", default=os.environ.get("WG_MCP_URL", "http://127.0.0.1:8783/mcp"), help="MCP HTTP endpoint shown in the Connect AI modal")
    parser.add_argument("--token-file", default=os.environ.get("GJ_MCP_TOKEN_FILE", str(BASE_DIR / "mcp_token.txt")), help="Path to MCP bearer token file for the Connect AI modal")
    args = parser.parse_args()

    MCP_CFG["ws_uri"] = args.uri
    MCP_CFG["mcp_url"] = args.mcp_url
    MCP_CFG["token_file"] = args.token_file

    if args.auto_install:
        try:
            ms = mod_manager.install_mod()
            print(f"Mod ready: {ms['game_dir']} -> {ms['bridge_target']}", flush=True)
        except Exception as exc:
            print(f"[warn] Auto-install skipped: {exc}", flush=True)

    if args.record_jsonl:
        HUB.set_record_path(args.record_jsonl)
        print(f"Recording replay stream to {args.record_jsonl}", flush=True)

    if args.sample and SAMPLE_PATH.exists():
        try:
            HUB.emit({"type": "state", "frame": json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))})
        except Exception:
            pass

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    open_host = "127.0.0.1" if args.host in ("0.0.0.0", "::", "") else args.host
    url = f"http://{open_host}:{args.port}"
    print(f"WordGame Spectator Web running at {url} (bind {args.host}:{args.port}) -> {args.uri}", flush=True)
    if args.open_browser and not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        asyncio.run(spectator_loop(args.uri))
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
