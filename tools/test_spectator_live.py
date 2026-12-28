import asyncio
import http.client
import json
import os
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

MOD_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if MOD_DIR not in sys.path:
    sys.path.insert(0, MOD_DIR)

import wordgame_spectator_web as wsw

GAME_DIR = r"C:\Program Files\Steam\steamapps\common\文字遊戲：第零章"
EXE_PATH = os.path.join(GAME_DIR, "文字遊戲：第零章.exe")
REPORT_PATH = os.path.join(MOD_DIR, "spectator_live_report.txt")
WS_HOST = "127.0.0.1"
WS_PORT = 8769
WEB_PORT = 0


def http_json(method: str, path: str, body: dict | None = None):
    conn = http.client.HTTPConnection(WS_HOST, WEB_PORT, timeout=5)
    try:
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
        return resp.status, json.loads(raw) if raw.startswith("{") or raw.startswith("[") else raw
    finally:
        conn.close()


def sse_listener(stop_event: threading.Event, collected: list[dict], logs: list[str]):
    conn = http.client.HTTPConnection(WS_HOST, WEB_PORT, timeout=None)
    try:
        conn.request("GET", "/events")
        resp = conn.getresponse()
        while not stop_event.is_set():
            line = resp.readline()
            if not line:
                break
            text = line.decode("utf-8", "replace").strip()
            if text.startswith("data: "):
                try:
                    collected.append(json.loads(text[6:]))
                except Exception as exc:
                    logs.append(f"SSE parse error: {exc}")
    except Exception as exc:
        if not stop_event.is_set():
            logs.append(f"SSE listener stopped: {type(exc).__name__}")
    finally:
        conn.close()


async def run_all(logs: list[str], stop_event: threading.Event):
    import websockets

    uri = f"ws://{WS_HOST}:{WS_PORT}"
    spec_task = asyncio.create_task(wsw.spectator_loop(uri))

    async def get_frame(ws):
        await ws.send(json.dumps({"type": "get_state"}))
        latest = None
        deadline = asyncio.get_running_loop().time() + 1.5
        while asyncio.get_running_loop().time() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=0.3)
                data = json.loads(raw)
                if data.get("type") == "semantic_frame":
                    latest = data
            except asyncio.TimeoutError:
                if latest is not None:
                    break
        return latest

    async def send_action(ws, action: str, params: dict | None = None, frame_id: int | None = None):
        aid = f"spec_{int(time.time() * 1000)}_{action}"
        msg = {"type": "semantic_action", "action_id": aid, "action": action, "params": params or {}}
        if frame_id is not None:
            msg["frame_id"] = frame_id
        await ws.send(json.dumps(msg))
        deadline = asyncio.get_running_loop().time() + 4.0
        while asyncio.get_running_loop().time() < deadline:
            raw = await asyncio.wait_for(ws.recv(), timeout=max(0.2, deadline - asyncio.get_running_loop().time()))
            data = json.loads(raw)
            if data.get("type") == "action_ack" and data.get("action_id") == aid:
                return data
        return None

    ws = None
    try:
        for attempt in range(30):
            try:
                ws = await websockets.connect(uri, open_timeout=3, proxy=None)
                logs.append(f"[player] connected on attempt {attempt + 1}")
                break
            except Exception:
                await asyncio.sleep(0.4)
        if ws is None:
            logs.append("ERROR: Could not connect to GameJack WebSocket")
            return False

        await ws.send(json.dumps({"type": "join", "protocol": "0.3", "name": "SpectatorLiveTest"}))
        joined = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        logs.append(f"[player] joined seat={joined.get('seat_id')}")
        await asyncio.wait_for(ws.recv(), timeout=5)

        t0 = time.time()
        started = False
        advances = 0
        reached_map = False

        while time.time() - t0 < 50.0:
            frame = await get_frame(ws)
            if not frame:
                await asyncio.sleep(0.3)
                continue
            w = frame.get("world") or {}
            mode = w.get("mode", "")

            if mode == "title_menu" and not started:
                idx = (w.get("ui") or {}).get("selected_index", 0)
                if idx > 0:
                    await send_action(ws, "left", frame_id=frame["frame_id"])
                    await asyncio.sleep(0.3)
                    frame = await get_frame(ws)
                await send_action(ws, "accept", frame_id=frame["frame_id"])
                http_json("POST", "/thought", {"tool": "accept", "thought": "已选择「開始冒險」进入序章"})
                started = True
                await asyncio.sleep(0.8)
                continue

            if mode == "dialogue_wait":
                advances += 1
                await send_action(ws, "accept", frame_id=frame["frame_id"])
                await asyncio.sleep(0.3)
                continue

            if mode == "map_explore" and w.get("grid_rows"):
                pos0 = frame["self"]["public"].get("position")
                http_json("POST", "/thought", {"tool": "move", "thought": f"到达 {w.get('map_name')}，坐标 {pos0}，向右转身并移动"})
                await send_action(ws, "move", {"direction": "right"}, frame_id=frame["frame_id"])
                await asyncio.sleep(0.4)
                f2 = await get_frame(ws)
                if f2 and (f2.get("world") or {}).get("mode") == "map_explore":
                    await send_action(ws, "move", {"direction": "right"}, frame_id=f2["frame_id"])
                    await asyncio.sleep(0.4)
                f3 = await get_frame(ws)
                pos3 = f3["self"]["public"].get("position") if f3 else None
                logs.append(f"[player] map_explore={w.get('map_name')} advances={advances} pos={pos0}->{pos3}")
                reached_map = True
                break

            await asyncio.sleep(0.35)

        await asyncio.sleep(0.6)
        return reached_map
    finally:
        if ws is not None:
            await ws.close()
        spec_task.cancel()
        try:
            await spec_task
        except asyncio.CancelledError:
            pass


def main():
    logs: list[str] = []
    collected: list[dict] = []
    stop_event = threading.Event()

    global WEB_PORT
    server = ThreadingHTTPServer((WS_HOST, 0), wsw.Handler)
    WEB_PORT = server.server_address[1]
    http_thread = threading.Thread(target=server.serve_forever, daemon=True)
    http_thread.start()
    logs.append(f"[web] in-process HTTP server listening on {WS_HOST}:{WEB_PORT}")

    # Test sideband endpoints
    st_html, _ = http_json("GET", "/")
    st_dir, _ = http_json("POST", "/directive", {"text": "测试人类指令：向右探索", "persistent": False})
    st_pause, p_res = http_json("POST", "/pause", {"paused": True})
    st_poll, poll_res = http_json("GET", "/directives?after=0")
    st_unpause, _ = http_json("POST", "/pause", {"paused": False})
    logs.append(
        f"[sideband] html={st_html} directive={st_dir} pause={st_pause} "
        f"poll_count={len(poll_res.get('one_shot', []))} paused_flag={p_res.get('paused')} unpause={st_unpause}"
    )

    sse_thread = threading.Thread(target=sse_listener, args=(stop_event, collected, logs), daemon=True)
    sse_thread.start()
    time.sleep(0.2)

    game_proc = None
    try:
        stdout_log = os.path.join(MOD_DIR, "godot_stdout.log")
        stderr_log = os.path.join(MOD_DIR, "godot_stderr.log")
        with open(stdout_log, "wb") as out, open(stderr_log, "wb") as err:
            game_proc = subprocess.Popen([EXE_PATH], cwd=GAME_DIR, stdout=out, stderr=err)
            logs.append(f"[game] launched PID={game_proc.pid}")
            time.sleep(1.5)
            reached = asyncio.run(run_all(logs, stop_event))

        stop_event.set()
        time.sleep(0.2)

        st_rep, rep = http_json("GET", "/export-replay")
        replay_frames = rep.get("frames", []) if isinstance(rep, dict) else []

        sse_status_ok = any(m.get("type") == "status" and m.get("connected") is True for m in collected)
        sse_states = [m.get("frame", {}) for m in collected if m.get("type") == "state"]
        sse_map_frames = [
            f for f in sse_states
            if (f.get("world") or {}).get("map_name") == "map0001" and (f.get("world") or {}).get("grid_rows")
        ]
        sse_thoughts = [m for m in collected if m.get("type") == "thought"]
        sse_directives = [m for m in collected if m.get("type") == "directive"]

        logs.append("\n=== SPECTATOR LIVE CHECK ===")
        logs.append(f"reached_stage1={reached}")
        logs.append(f"sse_total_events={len(collected)}")
        logs.append(f"sse_connected_status={sse_status_ok}")
        logs.append(f"sse_state_frames={len(sse_states)}")
        logs.append(f"sse_map0001_grid_frames={len(sse_map_frames)}")
        logs.append(f"sse_thoughts={len(sse_thoughts)}")
        logs.append(f"sse_directives={len(sse_directives)}")
        logs.append(f"export_replay_status={st_rep} replay_frames={len(replay_frames)}")

        ok = (
            reached
            and sse_status_ok
            and len(sse_map_frames) >= 1
            and len(sse_thoughts) >= 2
            and len(sse_directives) >= 1
            and len(replay_frames) >= 1
        )
        logs.append(f"OVERALL={'PASS' if ok else 'FAIL'}")
        return 0 if ok else 2
    finally:
        stop_event.set()
        if game_proc is not None:
            game_proc.terminate()
            try:
                game_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                game_proc.kill()
        server.shutdown()
        server.server_close()
        with open(REPORT_PATH, "w", encoding="utf-8") as rf:
            rf.write("\n".join(logs) + "\n")
        print("\n".join(logs), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
