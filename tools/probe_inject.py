import os
import subprocess
import time

GAME_DIR = r"C:\Program Files\Steam\steamapps\common\文字遊戲：第零章"
EXE_PATH = os.path.join(GAME_DIR, "文字遊戲：第零章.exe")
MOD_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE_LOG = os.environ.get("GJ_LOG_PATH") or os.path.join(os.environ.get("APPDATA", ""), "文字遊戲：第零章", "gj_bridge.log")
STDOUT_LOG = os.path.join(MOD_DIR, "godot_stdout.log")
STDERR_LOG = os.path.join(MOD_DIR, "godot_stderr.log")

for p in (BRIDGE_LOG, STDOUT_LOG, STDERR_LOG):
    if os.path.exists(p):
        os.remove(p)

with open(STDOUT_LOG, "wb") as out, open(STDERR_LOG, "wb") as err:
    proc = subprocess.Popen(
        [EXE_PATH, "--verbose"],
        cwd=GAME_DIR,
        stdout=out,
        stderr=err,
    )
    time.sleep(5)
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()

print("=== BRIDGE LOG ===")
if os.path.exists(BRIDGE_LOG):
    print(open(BRIDGE_LOG, "r", encoding="utf-8", errors="replace").read())
else:
    print("NO BRIDGE LOG")

print("=== STDERR (first 40 lines) ===")
if os.path.exists(STDERR_LOG):
    lines = open(STDERR_LOG, "r", encoding="utf-8", errors="replace").read().splitlines()
    print("\n".join(lines[:40]))
print("=== STDOUT (first 25 lines) ===")
if os.path.exists(STDOUT_LOG):
    lines = open(STDOUT_LOG, "r", encoding="utf-8", errors="replace").read().splitlines()
    print("\n".join(lines[:25]))
