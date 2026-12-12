# DeepSeek 对话查看器

基于 PyQt6 的本地 DeepSeek 对话导出查看器，支持两种导出格式：

- **旧版**：单个 `conversations.json`（数组 + mapping 树）
- **新版 v3**：`manifest.json` + `chat_sessions/*.json`

功能：会话列表、按提问快速定位、深度思考折叠、Markdown 正文渲染、基于历史继续追问（可选 API）。

## 运行

需要 Python 3.13 与 PyQt6、PyQt6-WebEngine、`markdown`、`requests`（程序对可选依赖有降级处理）。

```bash
python 对话查看器.py
```

也可直接把导出的 `.zip` / `.json` 文件拖入窗口打开。程序会自动记住上次打开的文件。

## 说明

- 默认窗口大小为屏幕可用区的一半（`restore_geometry`）。
- WebEngine 使用软件渲染参数启动，避免部分环境下 GPU 上下文创建失败导致正文空白。
