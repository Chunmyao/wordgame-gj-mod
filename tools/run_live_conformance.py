import asyncio
import json
import os
import subprocess
import sys
import time

GAME_DIR = r"C:\Program Files\Steam\steamapps\common\文字遊戲：第零章"
EXE_PATH = os.path.join(GAME_DIR, "文字遊戲：第零章.exe")
MOD_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GP_DIR = os.path.join(os.path.dirname(MOD_DIR), "gamejack-protocol")
CHECK_SERVER = os.path.join(GP_DIR, "conformance", "check_server.py")
REPORT_PATH = os.path.join(MOD_DIR, "conformance_report.txt")
URI = "ws://127.0.0.1:8769"


def write_log(lines, line):
    lines.append(line)


async def inspect_live(lines):
    import websockets

    last_err = None
    for attempt in range(25):
        try:
            async with websockets.connect(URI, open_timeout=3) as ws:
                write_log(lines, f"[connected on attempt {attempt + 1}]")
                await ws.send(json.dumps({"type": "join", "protocol": "0.3", "name": "Inspector"}))
                joined = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                write_log(lines, "=== JOINED ===")
                write_log(lines, json.dumps(joined, ensure_ascii=False, indent=2))
                frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                write_log(lines, "=== FIRST FRAME ===")
                write_log(lines, json.dumps(frame, ensure_ascii=False, indent=2))
                await ws.send(json.dumps({"type": "get_state"}))
                f2 = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                write_log(lines, "=== SECOND FRAME (mode/scene) ===")
                write_log(lines, json.dumps({
                    "type": f2.get("type"),
                    "frame_id": f2.get("frame_id"),
                    "world": f2.get("world"),
                    "available_actions": [a.get("action") for a in f2.get("available_actions", [])],
                }, ensure_ascii=False, indent=2))
                return True
        except Exception as e:
            last_err = e
            await asyncio.sleep(0.5)
    write_log(lines, f"ERROR: failed to connect: {last_err!r}")
    return False


def main():
    lines = []
    stdout_log = os.path.join(MOD_DIR, "godot_stdout.log")
    stderr_log = os.path.join(MOD_DIR, "godot_stderr.log")
    with open(stdout_log, "wb") as out, open(stderr_log, "wb") as err:
        proc = subprocess.Popen([EXE_PATH], cwd=GAME_DIR, stdout=out, stderr=err)
        write_log(lines, f"Launched PID={proc.pid}")
        try:
            time.sleep(2.5)
            ok = asyncio.run(inspect_live(lines))
            if not ok:
                return 1

            write_log(lines, "\n=== RUNNING BLACK-BOX CONFORMANCE CHECK ===")
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            res = subprocess.run(
                [sys.executable, CHECK_SERVER, "--uri", URI, "--players", "1"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=30,
            )
            write_log(lines, res.stdout)
            if res.stderr:
                write_log(lines, "STDERR:\n" + res.stderr)
            write_log(lines, f"CONFORMANCE EXIT CODE: {res.returncode}")
            return res.returncode
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            with open(REPORT_PATH, "w", encoding="utf-8") as rf:
                rf.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
