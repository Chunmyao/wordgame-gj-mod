# 《文字游戏》GameJack 桥接插件（Godot 3.3.2）

这是一个面向 Team9《文字游戏》（当前以免费前传《文字游戏：第零章》为首发验证目标）的 **GameJack v0.3** 语义原生桥接适配器。

## 目标与定位

- 补齐 GameJack 生态的 **Godot 引擎** 参考实现（与 Unity `helltaker-gj-mod`、UE5 `pukey-goddess-gj-mod` 共同构成三大主流引擎范例）。
- 利用 Godot 3.3.2 原生内置的 `WebSocketServer`，在游戏进程内直接提供标准 GameJack v0.3 WebSocket 接口，无需外部文件 IPC 中转。
- 将汉字网格、视觉样式（颜色/高亮/朝向）、主角能力与剧情对白提纯为低 Token、严格遵循 Information Parity（不剧透内部脚本谜底）的语义帧。

## 当前进展

- [x] Steam《文字游戏：第零章》本地安装目录与 `.pck` 体检（Godot 3.3.2，未加密，原生包含 `WebSocketServer`）
- [x] `tools/unpack_and_decompile.py`：纯 Python 解包 `.pck` 并将全部 35 个 `.gdc` 字节码零报错反编译至本地 `dump/`（不提交至 Git）
- [ ] 无侵入 AutoLoad / 补丁包注入与进程内 `WebSocketServer` 最小闭环
- [ ] GameJack v0.3 语义帧输出、动作派发与 `conformance/check_server.py` 黑盒体检
