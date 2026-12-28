import asyncio
import json
import os
import subprocess
import time

GAME_DIR = r"C:\Program Files\Steam\steamapps\common\文字遊戲：第零章"
EXE_PATH = os.path.join(GAME_DIR, "文字遊戲：第零章.exe")
MOD_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_PATH = os.path.join(MOD_DIR, "stage1_e2e_report.txt")
SAMPLE_PATH = os.path.join(MOD_DIR, "samples", "stage1_frame.json")
URI = "ws://127.0.0.1:8769"


def compact_grid(rows):
    """Strip completely empty top/bottom rows for readable logs while keeping full indices."""
    non_empty = [i for i, r in enumerate(rows) if any(ch != "＿" for ch in r)]
    if not non_empty:
        return ["<empty grid>"]
    lo, hi = non_empty[0], non_empty[-1]
    return [f"{i:02d}: {rows[i]}" for i in range(lo, hi + 1)]


async def send_action(ws, action, params=None, frame_id=None, aid_prefix="e2e"):
    aid = f"{aid_prefix}_{int(time.time() * 1000)}_{action}"
    msg = {
        "type": "semantic_action",
        "action_id": aid,
        "action": action,
        "params": params or {},
    }
    if frame_id is not None:
        msg["frame_id"] = frame_id
    await ws.send(json.dumps(msg))
    # Drain until we see matching action_ack
    deadline = asyncio.get_running_loop().time() + 4.0
    ack = None
    latest_frame = None
    while asyncio.get_running_loop().time() < deadline:
        raw = await asyncio.wait_for(ws.recv(), timeout=max(0.2, deadline - asyncio.get_running_loop().time()))
        data = json.loads(raw)
        if data.get("type") == "semantic_frame":
            latest_frame = data
        elif data.get("type") == "action_ack" and data.get("action_id") == aid:
            ack = data
            break
    return ack, latest_frame


async def get_latest_frame(ws, wait_sec=0.3):
    await ws.send(json.dumps({"type": "get_state"}))
    latest = None
    deadline = asyncio.get_running_loop().time() + max(wait_sec, 1.5)
    while asyncio.get_running_loop().time() < deadline:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=0.35)
            data = json.loads(raw)
            if data.get("type") == "semantic_frame":
                latest = data
        except asyncio.TimeoutError:
            if latest is not None:
                break
    return latest


async def run_e2e(logs):
    import websockets

    ws = None
    for attempt in range(30):
        try:
            ws = await websockets.connect(URI, open_timeout=3)
            logs.append(f"[connected on attempt {attempt + 1}]")
            break
        except Exception:
            await asyncio.sleep(0.4)
    if ws is None:
        logs.append("ERROR: Could not connect to ws://127.0.0.1:8769")
        return 1

    try:
        await ws.send(json.dumps({"type": "join", "protocol": "0.3", "name": "Stage1E2E"}))
        joined = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        logs.append(f"JOINED: seat={joined.get('seat_id')} protocol={joined.get('protocol')}")
        frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))

        # 1. Wait for TitleScreen to become ready (up to 40s for opening movie + typing + walk)
        t0 = time.time()
        started_game = False
        dialogue_advances = 0
        map_explore_frame = None
        seen_scenes = []

        while time.time() - t0 < 55.0:
            frame = await get_latest_frame(ws, 0.25)
            if frame is None:
                await asyncio.sleep(0.3)
                continue
            w = frame.get("world") or {}
            mode = w.get("mode", "")
            scene = w.get("scene", "")
            map_name = w.get("map_name", "")
            tag = f"{scene}/{map_name}/{mode}"
            if not seen_scenes or seen_scenes[-1] != tag:
                seen_scenes.append(tag)
                logs.append(f"[{time.time() - t0:5.1f}s] STATE -> {tag} (reason={w.get('transition_reason', '')})")

            if mode == "title_menu" and not started_game:
                ui = w.get("ui") or {}
                idx = ui.get("selected_index", 0)
                opts = ui.get("options") or []
                logs.append(f"TitleMenu ready! options={opts}, selected_index={idx}")
                if idx > 0:
                    ack, _ = await send_action(ws, "left", frame_id=frame["frame_id"])
                    logs.append(f"  sent left to pick start: ack={ack}")
                    await asyncio.sleep(0.3)
                    frame = await get_latest_frame(ws, 0.2)
                ack, _ = await send_action(ws, "accept", frame_id=frame["frame_id"])
                logs.append(f"  sent accept (start game): ack={ack}")
                started_game = True
                await asyncio.sleep(0.8)
                continue

            if mode == "dialogue_wait":
                dialogue_advances += 1
                styled = w.get("styled_cells") or []
                typed_chars = "".join(c.get("char", "") for c in styled if c.get("typed"))
                logs.append(f"  [dialogue_wait #{dialogue_advances}] typed_snippet={typed_chars[:80]!r}")
                ack, _ = await send_action(ws, "accept", frame_id=frame["frame_id"])
                logs.append(f"  sent accept (dialogue_next): ok={ack.get('ok') if ack else None}")
                await asyncio.sleep(0.35)
                continue

            if mode == "dialogue_typing":
                # Speed up typewriter by tapping accept gently? Or just wait briefly
                await asyncio.sleep(0.4)
                continue

            if mode == "map_explore" and w.get("grid_rows"):
                map_explore_frame = frame
                break

            await asyncio.sleep(0.4)

        if map_explore_frame is None:
            logs.append("ERROR: Did not reach map_explore within timeout.")
            return 1

        os.makedirs(os.path.dirname(SAMPLE_PATH), exist_ok=True)
        with open(SAMPLE_PATH, "w", encoding="utf-8") as sf:
            json.dump(map_explore_frame, sf, ensure_ascii=False, indent=2)

        w = map_explore_frame["world"]
        pub = map_explore_frame["self"]["public"]
        logs.append("\n=== REACHED REAL MAINMAP (map_explore) ===")
        logs.append(f"map_name={w.get('map_name')} section={w.get('section_name')} grid_size={w.get('grid_size')}")
        logs.append(f"player pos={pub.get('position')} facing={pub.get('facing')} powers={pub.get('powers')}")
        logs.append(f"available_actions={[a['action'] for a in map_explore_frame.get('available_actions', [])]}")
        logs.append(f"styled_cells_count={len(w.get('styled_cells') or [])}")
        logs.append("--- GRID (non-empty rows) ---")
        logs.extend(compact_grid(w.get("grid_rows") or []))

        # 2. Test movement: try turning & moving right, then left
        logs.append("\n=== TESTING MOVEMENT ===")
        pos0 = pub.get("position")
        face0 = pub.get("facing")
        moved_ok = False
        for test_dir in ["right", "left", "down", "up"]:
            # First move (might turn if facing differs)
            cur_f = await get_latest_frame(ws, 0.2)
            if (cur_f.get("world") or {}).get("mode") != "map_explore":
                break
            ack1, _ = await send_action(ws, "move", {"direction": test_dir}, frame_id=cur_f["frame_id"])
            await asyncio.sleep(0.45)
            f_after1 = await get_latest_frame(ws, 0.2)
            p1 = f_after1["self"]["public"].get("position")
            d1 = f_after1["self"]["public"].get("facing")
            logs.append(f"  move({test_dir}) #1 -> ack={ack1.get('ok') if ack1 else None}, pos={p1}, facing={d1}")

            if (f_after1.get("world") or {}).get("mode") == "map_explore":
                ack2, _ = await send_action(ws, "move", {"direction": test_dir}, frame_id=f_after1["frame_id"])
                await asyncio.sleep(0.45)
                f_after2 = await get_latest_frame(ws, 0.2)
                p2 = f_after2["self"]["public"].get("position")
                d2 = f_after2["self"]["public"].get("facing")
                logs.append(f"  move({test_dir}) #2 -> ack={ack2.get('ok') if ack2 else None}, pos={p2}, facing={d2}")
                if p2 != pos0:
                    moved_ok = True
                    logs.append(f"  MOVEMENT VERIFIED: {pos0} -> {p2} (facing {face0} -> {d2})")
                    break
            elif p1 != pos0:
                moved_ok = True
                logs.append(f"  MOVEMENT VERIFIED: {pos0} -> {p1}")
                break

        logs.append(f"\nSUMMARY: dialogue_advances={dialogue_advances}, moved_ok={moved_ok}")
        return 0 if moved_ok else 2
    finally:
        await ws.close()


def main():
    logs = []
    stdout_log = os.path.join(MOD_DIR, "godot_stdout.log")
    stderr_log = os.path.join(MOD_DIR, "godot_stderr.log")
    with open(stdout_log, "wb") as out, open(stderr_log, "wb") as err:
        proc = subprocess.Popen([EXE_PATH], cwd=GAME_DIR, stdout=out, stderr=err)
        logs.append(f"Launched PID={proc.pid}")
        try:
            time.sleep(1.5)
            rc = asyncio.run(run_e2e(logs))
            logs.append(f"EXIT_CODE={rc}")
            return rc
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            with open(REPORT_PATH, "w", encoding="utf-8") as rf:
                rf.write("\n".join(logs) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
