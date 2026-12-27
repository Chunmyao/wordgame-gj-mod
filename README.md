# 《文字游戏》GameJack 桥接插件（Godot 3.3.2）

这是一个面向 Team9《文字游戏》（当前以免费前传《文字游戏：第零章》为首发验证目标）的 **GameJack v0.3** 语义原生桥接适配器。

## 目标与定位

- 补齐 GameJack 生态的 **Godot 引擎** 参考实现（与 Unity `helltaker-gj-mod`、UE5 `pukey-goddess-gj-mod` 共同构成三大主流引擎范例）。
- 利用 Godot 3.3.2 原生内置的 `WebSocketServer`，通过 `override.cfg` 无侵入挂载 AutoLoad，在游戏进程内直接提供标准 GameJack v0.3 WebSocket 接口（默认 `ws://127.0.0.1:8769`），无需修改原版 `.pck` 或外部文件 IPC 中转。
- 将汉字网格、视觉样式（颜色/旋转/高亮框/`typed` 标注）、主角能力与剧情对白提纯为低 Token、严格遵循 Information Parity（绝不读取或暴露 `MainMap.sentence_rules` 谜底与未揭开提示）的语义帧。

## 目录说明

| 文件 | 作用 |
| :--- | :--- |
| `godot_mod/GameJackBridge.gd` | Godot 3.3.2 进程内 AutoLoad 桥接节点：原生 `WebSocketServer`、`semantic_frame` 采集、`available_actions` 门控与防剧透隔离 |
| `wordgame_spectator_web.py` | 纯语义网页旁观与人类指挥台（默认 `http://127.0.0.1:8781`）：实时渲染 32×18 汉字网格、能力状态、暂停/指令侧链与回放导出 |
| `tools/deploy.ps1` | 一键写入/卸载游戏目录 `override.cfg`（支持 `-Uninstall`） |
| `tools/run_live_conformance.py` | 自动拉起游戏、抓帧并调用 `gamejack-protocol/conformance/check_server.py` 执行黑盒体检 |
| `tools/test_stage1_e2e.py` | 自动跳过标题、翻完开场对白、抓取真实第一关 `map0001` 汉字网格并验证转身与移动 |
| `tools/unpack_and_decompile.py` | 纯 Python 解包 `.pck` 并将全部 35 个 `.gdc` 字节码还原至本地 `dump/`（不提交至 Git） |
| `tools/probe_inject.py` | 最小注入验证探针 |
| `samples/stage1_frame.json` | 实机采集的第一关 `map0001`（0-1）语义帧样本 |

## 快速部署与验证

```powershell
# 1. 部署无侵入 override.cfg 到 Steam 游戏目录
.\tools\deploy.ps1

# 2. 启动游戏并运行 GameJack v0.3 黑盒协议体检（6/6 PASS）
..\gamejack-protocol\.venv\Scripts\python.exe .\tools\run_live_conformance.py

# 3. 启动网页旁观与人类指挥台（打开 http://127.0.0.1:8781，可加 --sample 离线预览第一关）
..\gamejack-protocol\.venv\Scripts\python.exe .\wordgame_spectator_web.py --sample --port 8781

# 卸载（恢复原版启动）
.\tools\deploy.ps1 -Uninstall
```

## 当前进展

- [x] Steam《文字游戏：第零章》本地安装目录与 `.pck` 体检（Godot 3.3.2，未加密，原生包含 `WebSocketServer`）
- [x] `tools/unpack_and_decompile.py`：全部 35 个 `.gdc` 零报错反编译至本地 `dump/`
- [x] 无侵入 `override.cfg` AutoLoad 注入与进程内 `WebSocketServer` 监听（`ws://127.0.0.1:8769`）
- [x] GameJack v0.3 黑盒协议体检 **6/6 PASS**（版本拒门、信封与防泄密、最小错误码集、幂等防重、断线重连顶号、公开观战只读隔离）
- [x] 实机自动进入第一关（`map0001` / `0-1`），完成开场对白翻页、32×18 汉字网格抓帧与移动验证
- [x] 纯语义网页旁观与人类指挥台 `wordgame_spectator_web.py`（兼容 `mcp_http_gateway.py` 侧链）
- [ ] 接入 AI Agent 实机通关验证推/拉/删/拆字与 `EscMenu` 提示流程
