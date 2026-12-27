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
import json
import os
import queue
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import websockets

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_PATH = BASE_DIR / "samples" / "stage1_frame.json"

HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>文字遊戲：第零章 — GameJack 旁观与人类指挥台</title>
<style>
  :root {
    --bg: #07090e;
    --panel: #10141e;
    --panel-2: #161d2c;
    --border: #263147;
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
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: var(--sans); background: var(--bg); color: var(--text);
    height: 100vh; display: flex; flex-direction: column; overflow: hidden;
  }
  header {
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
    padding: 10px 16px; background: var(--panel); border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 10px; margin-right: auto; }
  .logo {
    width: 34px; height: 34px; border-radius: 9px; display: grid; place-items: center;
    background: #050608; border: 1.5px solid #e2e8f0; font-weight: 900; color: #fff;
    font-size: 16px; font-family: var(--mono);
  }
  .brand h1 { margin: 0; font-size: 15px; letter-spacing: .3px; }
  .brand small { display: block; color: var(--muted); font-size: 11px; }
  .badge {
    padding: 4px 10px; border-radius: 999px; font-size: 11.5px; font-weight: 600;
    border: 1px solid var(--border); background: var(--panel-2); color: var(--muted);
  }
  .badge.ok { color: var(--ok); border-color: rgba(52,211,153,.4); background: rgba(16,185,129,.12); }
  .badge.warn { color: var(--warn); border-color: rgba(251,191,36,.4); background: rgba(245,158,11,.12); }
  .badge.info { color: var(--accent); border-color: rgba(56,189,248,.4); background: rgba(14,165,233,.12); }
  button.btn {
    cursor: pointer; border: 1px solid var(--border); background: var(--panel-2); color: var(--text);
    padding: 6px 12px; border-radius: 8px; font-size: 12px; font-weight: 600; transition: .15s;
  }
  button.btn:hover { border-color: var(--accent); }
  button.btn.primary { background: #0284c7; border-color: #38bdf8; color: #fff; }
  button.btn.danger { background: rgba(244,63,94,.18); border-color: rgba(251,113,133,.5); color: #fecdd3; }
  button.btn.resume { background: rgba(16,185,129,.18); border-color: rgba(52,211,153,.5); color: #bbf7d0; }

  main {
    flex: 1; display: grid; grid-template-columns: 1.38fr 0.62fr;
    gap: 12px; padding: 12px; overflow: hidden; min-height: 0;
  }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    display: flex; flex-direction: column; overflow: hidden; min-height: 0;
  }
  .card-hd {
    padding: 9px 14px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
    font-size: 13px; font-weight: 700; gap: 8px;
  }
  .card-hd .sub { font-weight: 400; color: var(--muted); font-size: 11.5px; font-family: var(--mono); }
  .card-body { flex: 1; overflow: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; min-height: 0; }

  .status-strip {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    padding: 8px 10px; border-radius: 9px; background: #0a0e17; border: 1px solid var(--border);
    font-size: 12px;
  }
  .kv { display: inline-flex; align-items: center; gap: 5px; font-family: var(--mono); font-size: 11.5px; }
  .kv .k { color: var(--muted); }
  .kv .v { color: #e2e8f0; font-weight: 600; }

  .powers { display: flex; flex-wrap: wrap; gap: 6px; margin-left: auto; }
  .pwr {
    padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;
    border: 1px solid #242e42; background: #0d121d; color: #52627e;
  }
  .pwr.on {
    border-color: rgba(52,211,153,.55); background: rgba(16,185,129,.15); color: #6ee7b7;
  }

  .board-wrap {
    position: relative; background: #040507; border: 1px solid #2a3449; border-radius: 10px;
    padding: 10px; overflow: auto;
  }
  .grid-stage {
    position: relative; display: grid; width: 100%; aspect-ratio: 32 / 18;
    min-width: 560px; user-select: text;
  }
  .cell {
    display: flex; align-items: center; justify-content: center;
    font-family: var(--mono); font-size: clamp(11px, 1.35vw, 20px); line-height: 1;
    color: #f8fafc; position: relative; border-radius: 3px;
  }
  .cell.empty { color: rgba(148,163,184,.12); font-size: 10px; }
  .cell.player {
    background: rgba(56,189,248,.22); border: 1px solid rgba(56,189,248,.85);
    color: #7dd3fc; font-weight: 900; box-shadow: 0 0 10px rgba(56,189,248,.28);
  }
  .cell.player.pulling {
    background: rgba(251,191,36,.22); border-color: #fbbf24; color: #fde68a;
  }
  .cell.player .dir-tag {
    position: absolute; top: -6px; right: -4px; font-size: 9px; line-height: 1;
    background: #0284c7; color: #fff; padding: 1px 2px; border-radius: 3px;
  }
  .cell.typed { text-shadow: 0 0 6px rgba(255,255,255,.22); }
  .cell.dialog-end {
    color: #fbbf24 !important; animation: blink 1s steps(2, start) infinite;
  }
  @keyframes blink { 50% { opacity: .25; } }

  .hint-box {
    position: absolute; pointer-events: none;
    border: 1.5px dashed rgba(251,191,36,.85); background: rgba(251,191,36,.08);
    border-radius: 4px; box-sizing: border-box;
  }

  .ui-panel {
    padding: 11px 13px; border-radius: 10px; background: #0c1220; border: 1px solid rgba(56,189,248,.35);
    display: flex; flex-direction: column; gap: 8px;
  }
  .section-title { font-size: 11.5px; color: var(--muted); font-weight: 700; margin-bottom: 4px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip {
    padding: 5px 10px; border-radius: 7px; font-size: 12px;
    background: var(--panel-2); border: 1px solid var(--border); color: var(--text);
  }
  .chip.sel { border-color: var(--accent); background: rgba(14,165,233,.2); color: #e0f2fe; font-weight: 700; }
  .chip.ev { font-family: var(--mono); font-size: 11px; color: #cbd5e1; }
  .murmur {
    padding: 8px 10px; border-radius: 8px; background: #080c15; border: 1px solid var(--border);
    font-size: 12.5px; color: #cbd5e1; white-space: pre-wrap;
  }

  details pre {
    margin: 6px 0 0; padding: 10px; border-radius: 8px; background: #05070d; border: 1px solid var(--border);
    font-family: var(--mono); font-size: 11px; max-height: 240px; overflow: auto; color: #94a3b8;
  }

  .ctrl-box {
    padding: 12px; border-bottom: 1px solid var(--border); background: #0c111d;
    display: flex; flex-direction: column; gap: 8px;
  }
  .ctrl-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .ctrl-row input[type=text] {
    flex: 1; min-width: 140px; padding: 7px 10px; border-radius: 8px;
    background: var(--bg); border: 1px solid var(--border); color: var(--text); font-size: 12.5px;
  }
  label.chk { display: flex; align-items: center; gap: 4px; font-size: 11.5px; color: var(--muted); cursor: pointer; }
  .feed { flex: 1; overflow: auto; padding: 12px; display: flex; flex-direction: column; gap: 8px; min-height: 0; }
  .item {
    padding: 9px 11px; border-radius: 9px; background: var(--panel-2); border: 1px solid var(--border);
    font-size: 12px; line-height: 1.48; white-space: pre-wrap; word-break: break-word;
  }
  .item.thought { border-left: 3px solid var(--violet); }
  .item.action { border-left: 3px solid var(--accent); }
  .item.directive { border-left: 3px solid var(--warn); background: rgba(245,158,11,.08); }
  .item .meta { font-size: 10.5px; color: var(--muted); margin-bottom: 3px; font-family: var(--mono); }

  @media (max-width: 1020px) {
    main { grid-template-columns: 1fr; overflow: auto; }
    body { height: auto; min-height: 100vh; overflow: auto; }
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
  <button class="btn" onclick="loadSample()">加载第一关示例帧</button>
  <button class="btn" onclick="location.href='/export-replay'">导出回放 JSON</button>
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
        <div class="grid-stage" id="gridStage">
          <div style="grid-column:1/-1;display:grid;place-items:center;color:var(--muted);font-size:13px">
            等待连接 ws://127.0.0.1:8769（或点击右上角“加载第一关示例帧”预览）
          </div>
        </div>
      </div>

      <div id="eventsArea" style="display:none">
        <div class="section-title">本帧增量事件</div>
        <div class="chips" id="eventsList"></div>
      </div>

      <details>
        <summary style="cursor:pointer;font-size:12px;color:var(--muted)">查看原始 semantic_frame JSON</summary>
        <pre id="rawJson">{}</pre>
      </details>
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

<script>
let isPaused = false;
let persistCount = 0;

const DIR_ARROW = { up: '↑', down: '↓', left: '←', right: '→' };

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function addFeed(cls, meta, body) {
  const feed = document.getElementById('feed');
  const div = document.createElement('div');
  div.className = 'item ' + cls;
  div.innerHTML = `<div class="meta">${esc(meta)}</div>${esc(body)}`;
  feed.prepend(div);
  while (feed.children.length > 120) feed.removeChild(feed.lastChild);
}

async function togglePause() {
  await fetch('/pause', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({paused: !isPaused})
  });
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

function renderFrame(f) {
  const w = f.world || {};
  const sp = (f.self || {}).public || {};
  const pw = sp.powers || {};
  const mode = w.mode || '-';

  document.getElementById('frameMeta').textContent =
    `frame ${f.frame_id ?? '-'} · mode ${mode}${w.stale ? ' (transition)' : ''} · scene ${w.scene || '-'}`;
  document.getElementById('rawJson').textContent = JSON.stringify(f, null, 2);

  document.getElementById('stMap').textContent = w.map_name || '-';
  document.getElementById('stSec').textContent = w.section_name || '-';
  document.getElementById('stPos').textContent = sp.position ? `(${sp.position.x}, ${sp.position.y})` : '-';
  document.getElementById('stFace').textContent = sp.facing ? `${sp.facing} ${DIR_ARROW[sp.facing] || ''}` : '-';

  const flagEl = document.getElementById('stFlag');
  const flags = [];
  if (w.dialogue_waiting) flags.push('▼ 等待翻页');
  if (w.sentence_legal_playing) flags.push('✨ 改句生效演出');
  if (sp.pulling) flags.push('🔒 拉字锁定');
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
    document.getElementById('uiOptions').innerHTML = opts.map((o, i) =>
      `<span class="chip ${i === sel ? 'sel' : ''}">${i === sel ? '▶ ' : ''}${esc(o)}</span>`
    ).join('');
    const murmurEl = document.getElementById('uiMurmur');
    if (ui.murmur) {
      murmurEl.style.display = 'block';
      murmurEl.textContent = `内心独白：${ui.murmur}`;
    } else {
      murmurEl.style.display = 'none';
    }
    const hintsEl = document.getElementById('uiHints');
    const hints = Array.isArray(ui.revealed_hints) ? ui.revealed_hints : [];
    if (hints.length) {
      hintsEl.style.display = 'block';
      hintsEl.textContent = `已解锁提示：\n${hints.join('\n')}`;
    } else {
      hintsEl.style.display = 'none';
    }
  } else {
    uiArea.style.display = 'none';
  }

  // Grid rendering
  const rows = Array.isArray(w.grid_rows) ? w.grid_rows : [];
  const stage = document.getElementById('gridStage');
  if (rows.length) {
    const height = (w.grid_size && w.grid_size.height) || rows.length;
    const width = (w.grid_size && w.grid_size.width) || Array.from(rows[0]).length || 32;
    stage.style.gridTemplateColumns = `repeat(${width}, minmax(0, 1fr))`;
    stage.style.gridTemplateRows = `repeat(${height}, minmax(0, 1fr))`;
    stage.style.aspectRatio = `${width} / ${height}`;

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

    const parts = [];
    for (let y = 0; y < height; y++) {
      const chars = Array.from(rows[y] || '');
      for (let x = 0; x < width; x++) {
        const wx = vpX + x;
        const wy = vpY + y;
        const ch = chars[x] ?? '＿';
        const key = `${wx},${wy}`;
        const sc = styledMap.get(key);
        const isPlayer = (wx === px && wy === py) || ch === 'Ｍ';
        const isEmpty = !isPlayer && (ch === '＿' || ch === ' ' || ch === '');

        const classes = ['cell'];
        if (isEmpty) classes.push('empty');
        if (isPlayer) {
          classes.push('player');
          if (sp.pulling) classes.push('pulling');
        }
        if (sc && sc.typed) classes.push('typed');
        if (sc && sc.dialog_end) classes.push('dialog-end');

        const styles = [];
        if (sc && sc.color && sc.color !== '#ffffff' && !isPlayer) {
          styles.push(`color:${sc.color}`);
        }
        if (sc && sc.rotation) {
          styles.push(`transform:rotate(${Number(sc.rotation)}deg)`);
        }

        const tip = isPlayer
          ? `玩家 我 (${wx},${wy}) 朝向 ${sp.facing || '-'}`
          : `(${wx},${wy}) ${ch}${sc ? ` [${sc.color}${sc.typed ? ' typed' : ''}]` : ''}`;
        const displayCh = isEmpty ? '·' : (isPlayer ? '我' : esc(ch));
        const dirHtml = isPlayer && arrow ? `<span class="dir-tag">${arrow}</span>` : '';
        parts.push(`<div class="${classes.join(' ')}" style="${styles.join(';')}" title="${esc(tip)}">${displayCh}${dirHtml}</div>`);
      }
    }

    // Visual hints overlay (already drawn on screen)
    if (Array.isArray(w.visual_hints)) {
      for (const h of w.visual_hints) {
        const left = ((h.x - vpX) / width) * 100;
        const top = ((h.y - vpY) / height) * 100;
        const ww = (h.w / width) * 100;
        const hh = (h.h / height) * 100;
        parts.push(`<div class="hint-box" style="left:${left}%;top:${top}%;width:${ww}%;height:${hh}%"></div>`);
      }
    }
    stage.innerHTML = parts.join('');
  } else {
    stage.style.gridTemplateColumns = '1fr';
    stage.style.gridTemplateRows = '1fr';
    stage.innerHTML = `<div style="display:grid;place-items:center;color:var(--muted);font-size:13px">当前场景 (${esc(w.scene || mode)}) 无汉字地图网格</div>`;
  }

  // Events
  const evs = Array.isArray(f.events) ? f.events : [];
  const evArea = document.getElementById('eventsArea');
  if (evs.length) {
    evArea.style.display = 'block';
    document.getElementById('eventsList').innerHTML = evs.map(e =>
      `<span class="chip ev">${esc(e.kind)}: ${esc(JSON.stringify(e.data || {}))}</span>`
    ).join('');
  } else {
    evArea.style.display = 'none';
  }
}

const es = new EventSource('/events');
es.onmessage = (ev) => {
  let msg;
  try { msg = JSON.parse(ev.data); } catch { return; }
  if (msg.type === 'status') {
    const b = document.getElementById('connBadge');
    b.textContent = msg.text || (msg.connected ? '已连接' : '断开');
    b.className = 'badge ' + (msg.connected ? 'ok' : 'warn');
  } else if (msg.type === 'pause') {
    renderPause(msg.paused);
  } else if (msg.type === 'state' && msg.frame) {
    renderFrame(msg.frame);
  } else if (msg.type === 'thought' && msg.data) {
    const d = msg.data;
    const tool = d.tool || d.action || 'thought';
    const text = d.thought || d.text || JSON.stringify(d);
    const isAct = !!d.action;
    addFeed(isAct ? 'action' : 'thought', `AI · ${tool}${d.ts ? ' · ' + d.ts : ''}`, text);
  } else if (msg.type === 'directive' && msg.data) {
    const d = msg.data;
    if (typeof d.persistent_count === 'number') {
      persistCount = d.persistent_count;
      document.getElementById('dirMeta').textContent = `持久指令 ${persistCount} 条`;
    }
    addFeed('directive', `人类指令 #${d.id}${d.persistent ? '（持久）' : '（单次）'}`, d.text);
  }
};
</script>
</body>
</html>
"""


class Hub:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.clients: list[queue.Queue[str]] = []
        self.history: collections.deque[dict[str, Any]] = collections.deque(maxlen=30)
        self.replay_frames: collections.deque[dict[str, Any]] = collections.deque(maxlen=600)
        self.thought_history: collections.deque[dict[str, Any]] = collections.deque(maxlen=80)
        self.latest_status: dict[str, Any] = {"type": "status", "connected": False, "text": "等待连接游戏服务…"}
        self.ai_paused = False
        self.directive_seq = 0
        self.one_shot_directives: list[dict[str, Any]] = []
        self.persistent_directives: list[dict[str, Any]] = []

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
            entry_out = dict(entry, persistent_count=len(self.persistent_directives))
        self.emit({"type": "directive", "data": entry_out})
        return entry_out

    def clear_directives(self) -> None:
        with self.lock:
            self.one_shot_directives.clear()
            self.persistent_directives.clear()

    def pop_directives_since(self, after_id: int) -> dict[str, Any]:
        with self.lock:
            one_shot = [d for d in self.one_shot_directives if int(d.get("id", 0)) > after_id]
            persistent = list(self.persistent_directives)
            latest_id = self.directive_seq
            return {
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
            elif etype == "status":
                self.latest_status.update(event)
            dead: list[queue.Queue[str]] = []
            for q in self.clients:
                try:
                    q.put_nowait(raw)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                if q in self.clients:
                    self.clients.remove(q)

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=200)
        with self.lock:
            q.put_nowait(json.dumps(self.latest_status, ensure_ascii=False))
            q.put_nowait(json.dumps({"type": "pause", "paused": self.ai_paused}, ensure_ascii=False))
            if self.history:
                q.put_nowait(json.dumps(self.history[-1], ensure_ascii=False))
            for item in self.thought_history:
                q.put_nowait(json.dumps(item, ensure_ascii=False))
            self.clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)


HUB = Hub()
DEFAULT_GJ_URI = "ws://127.0.0.1:8769"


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
        raw = self.rfile.read(length) if length > 0 else b"{}"
        payload = json.loads(raw.decode("utf-8", "replace"))
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")
        return payload

    def do_GET(self) -> None:
        if self.path == "/" or self.path.startswith("/?"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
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

        if self.path == "/export-replay":
            with HUB.lock:
                payload = {
                    "protocol": "0.3",
                    "game": "wordgame-ep0",
                    "frames": list(HUB.replay_frames),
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
        if self.path == "/pause":
            try:
                payload = self._read_json()
                paused = bool(payload.get("paused", False))
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "paused": HUB.set_paused(paused)})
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
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=0.5)
                    except asyncio.TimeoutError:
                        continue
                    msg = json.loads(raw)
                    if msg.get("type") == "semantic_frame":
                        HUB.emit({"type": "state", "frame": msg})
        except Exception as exc:
            HUB.emit({"type": "status", "connected": False, "text": f"等待游戏启动 ({exc})，2 秒后重连…"})
            await asyncio.sleep(2.0)


def main() -> None:
    parser = argparse.ArgumentParser(description="GameJack Spectator & Human Directive Web UI for Word Game: Episode 0")
    parser.add_argument("--uri", default=DEFAULT_GJ_URI, help="GameJack WebSocket URI (default: ws://127.0.0.1:8769)")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8782, help="HTTP bind port (default: 8782)")
    parser.add_argument("--sample", action="store_true", help="Preload samples/stage1_frame.json on startup")
    args = parser.parse_args()

    if args.sample and SAMPLE_PATH.exists():
        try:
            HUB.emit({"type": "state", "frame": json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))})
        except Exception:
            pass

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    print(f"WordGame Spectator Web running at http://{args.host}:{args.port} -> {args.uri}", flush=True)
    try:
        asyncio.run(spectator_loop(args.uri))
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
