# 《文字游戏》GameJack 桥接插件（Godot 3.3.2）

<a href="https://store.steampowered.com/app/1507970/"><img alt="Steam" src="https://img.shields.io/badge/Steam-Word%20Game%3A%20Episode%200%20Free-1b2838?logo=steam&logoColor=white" /></a>

这是一个面向 Team9《文字游戏》（当前以免费前传《文字游戏：第零章》为首发验证目标）的 **GameJack v0.3** 语义原生桥接适配器。

## 目标与定位

- 补齐 GameJack 生态的 **Godot 引擎** 参考实现（与 Unity `helltaker-gj-mod`、UE5 `pukey-goddess-gj-mod` 共同构成三大主流引擎范例）。
- 利用 Godot 3.3.2 原生内置的 `WebSocketServer`，通过 `override.cfg` 无侵入挂载 AutoLoad，在游戏进程内直接提供标准 GameJack v0.3 WebSocket 接口（默认 `ws://127.0.0.1:8769`），无需修改原版 `.pck` 或外部文件 IPC 中转。
- 将汉字网格、视觉样式（颜色/旋转/高亮框/`typed` 标注）、主角能力与剧情对白提纯为低 Token、严格遵循 Information Parity（绝不读取或暴露 `MainMap.sentence_rules` 谜底与未揭开提示）的语义帧。

## 目录说明

| 文件 | 作用 |
| :--- | :--- |
| `godot_mod/GameJackBridge.gd` | Godot 3.3.2 进程内 AutoLoad 桥接节点：原生 `WebSocketServer`、`semantic_frame` 采集、`available_actions` 门控与防剧透隔离 |
| `wordgame_spectator_web.py` | 纯语义网页旁观与人类指挥台（默认 `http://127.0.0.1:8782`）：实时渲染 32×18 汉字网格、能力状态、暂停/指令侧链、JSONL 回放、Mod 管理与内置 AI 入口 |
| `builtin_ai_driver.py` | 内置多厂商 AI 直玩驱动（支持 DeepSeek / OpenAI / Gemini / Claude / OpenRouter / Ollama / 自定义 OpenAI 兼容） |
| `mod_manager.py` | Steam 游戏路径自动探测、`override.cfg` 安装/卸载、游戏一键启动（兼容 PyInstaller 单文件 `.exe`） |
| `start.bat` / `install_mod.bat` / `uninstall_mod.bat` | 脚本版一键启动（自动建 `.venv` 装 `websockets`）与 Mod 安装/卸载 |
| `tools/build_exe.ps1` | 使用 PyInstaller 打包免安装单文件 `dist/WordGame-AI.exe` |
| `tools/deploy.ps1` | 一键写入/卸载游戏目录 `override.cfg`（支持 `-Uninstall` 与自定义 `-GameDir`） |
| `start_suite.ps1` | 开发者联动启动脚本：旁观者网页 (8782) + `gamejack-protocol` MCP HTTP 网关 (8783) |
| `tools/run_live_conformance.py` | 自动拉起游戏、抓帧并调用 `gamejack-protocol/conformance/check_server.py` 执行黑盒体检 |
| `tools/test_stage1_e2e.py` | 自动跳过标题、翻完开场对白、抓取真实第一关 `map0001` 汉字网格并验证转身与移动 |
| `tools/unpack_and_decompile.py` | 纯 Python 解包 `.pck` 并将全部 35 个 `.gdc` 字节码还原至本地 `dump/`（不提交至 Git） |
| `samples/stage1_frame.json` | 实机采集的第一关 `map0001`（0-1）语义帧样本 |

## 快速开始（双端双轨发行）

> **前置条件**：请先在 Steam 免费获取并安装 [《文字遊戲：第零章》](https://store.steampowered.com/app/1507970/)（AppID: `1507970`）。

### 方式一：免安装单文件版（零 Python 环境）
- **Windows**：下载 Release 中的 `WordGame-AI-Windows.exe` 直接双击（首次若被 Defender 拦截，点「更多信息」→「仍要运行」）。
- **macOS**：下载 Release 中的 `WordGame-AI-macOS.zip` 解压，终端执行 `chmod +x WordGame-AI && xattr -dr com.apple.quarantine WordGame-AI && ./WordGame-AI`。
- 网页打开后点右上角 **`接入 AI`** → **`启动游戏`** → 填 API Key（DeepSeek / OpenAI / Gemini / Claude / OpenRouter / Ollama）点 **`启动内置 AI`** 开玩；不用时点 **`卸载 Mod`** 恢复原版。

### 方式二：脚本版 / 源码运行
- **Windows**：双击 **`start.bat`**（自动建 `.venv` 装 `websockets`、自动挂载 Mod 并打开网页）。
- **macOS**：双击 **`start.command`**（或终端 `chmod +x start.command && ./start.command`）。
- 开发者如需同时开启 **MCP HTTP 网关（8783）**：
```powershell
.\start_suite.ps1
# 可选录制 JSONL 回放：.\start_suite.ps1 -RecordJsonl ".\replays\session.jsonl"
```

### 自动双端打包
推送 `v*` 标签即可触发 GitHub Actions（`.github/workflows/release.yml`），自动构建并发布 `WordGame-AI-Windows.exe`、`WordGame-AI-macOS.zip` 与 `*-scripts.zip`。

本地手动打包 Windows `.exe`：
```powershell
..\gamejack-protocol\.venv\Scripts\pip.exe install pyinstaller
.\tools\build_exe.ps1
```

### 验证与卸载
```powershell
# 运行 GameJack v0.3 黑盒协议体检（请先关闭正在运行的游戏实例）
..\gamejack-protocol\.venv\Scripts\python.exe .\tools\run_live_conformance.py

# 卸载（恢复原版启动）
.\tools\deploy.ps1 -Uninstall
```

### MCP 客户端接入
- Streamable HTTP 端点：`http://127.0.0.1:8783/mcp`（远程可自行挂载反向代理或 Tailscale Funnel）
- 鉴权方式：`Authorization: Bearer <token>`（首次启动自动生成并保存至本地 `mcp_token.txt`，**切勿提交至 Git**）
- 旁观与指挥台：`http://127.0.0.1:8782`（支持暂停/继续 AI、下发单次或持久指令、实时思考流、导入/导出 JSON/JSONL 回放）

## 当前进展（v0.1.1）

- [x] Steam《文字游戏：第零章》本地安装目录与 `.pck` 体检（Godot 3.3.2，未加密，原生包含 `WebSocketServer`）
- [x] `tools/unpack_and_decompile.py`：全部 35 个 `.gdc` 零报错反编译至本地 `dump/`
- [x] 无侵入 `override.cfg` AutoLoad 注入与进程内 `WebSocketServer` 监听（`ws://127.0.0.1:8769`）
- [x] GameJack v0.3 黑盒协议体检 **6/6 PASS**（版本拒门、信封与防泄密、最小错误码集、幂等防重、断线重连顶号、公开观战只读隔离）
- [x] 实机自动进入第一关（`map0001` / `0-1`），完成开场对白翻页、32×18 汉字网格抓帧与移动验证
- [x] 纯语义网页旁观与人类指挥台 `wordgame_spectator_web.py`（兼容 `mcp_http_gateway.py` 侧链与 JSONL 流式录制/回放）
- [x] **无记忆 AI 实机完整通关 `0-1` → `0-19-2`**：覆盖推/拉/删/拆字、史莱姆洞窟、牢房谜题、`EscMenu` 提示与离开确认、标题四项设置及简繁即时切换、结局动画字幕同步与致谢页二维码 10×10 占位显示
- [x] 去除全部硬编码本机路径（日志默认 `user://gj_bridge.log`，支持 `GJ_LOG_PATH` 覆盖）
- [x] **v0.1.1 流畅度与输入补齐**：`GameJackBridge.gd` 推帧从 `120/450ms` 提频至 `33/66ms`；观战网页改为增量 DOM diff + rAF 合帧、移除持续动画与毛玻璃、思考流上限 50 条；新增 `.gitattributes` 强制 `.bat/.ps1` 为 CRLF；补齐 `toggle_lang`（简繁切换 / `X`）、`save`（`Ctrl+S`）、`move.dash`（`ui_shift` 跑步）、`skip_dialogue`（`ui_skip` 快进对白）及观战页顶栏「简/繁」按钮

> **免责声明**：本项目仅为外部协议桥接适配器，**不包含**游戏本体、资源文件或反编译产物（`dump/`）。请前往 Steam 获取免费的 [《文字遊戲：第零章》](https://store.steampowered.com/app/1507970/_/)。
