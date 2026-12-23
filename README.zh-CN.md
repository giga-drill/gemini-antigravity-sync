# ChatFerry (`gemini-antigravity-sync`)

[English](README.md) | **简体中文**

**ChatFerry** 在 **Google Gemini 网页端**（`gemini.google.com`）与本地 **Antigravity**（`v2.35.0+`）之间实现**双向会话同步**，由 Chrome MV3 扩展 + 本地 Antigravity Sidecar 组成。

## 核心功能

- **Gemini 网页端 → Antigravity**：在 `gemini.google.com` 一键导出 Markdown（弹窗内可动态选择目标 Antigravity 项目），本地 Sidecar 自动捕获并在 Antigravity 中创建同名、可继续追问的新会话。
- **Antigravity → Gemini 网页端**：在插件弹窗切换到 **「AGY → Gemini」** 标签，按项目筛选或搜索本地 Antigravity 会话，点击同步后自动打开 `gemini.google.com/app` 新对话、上传纯净对话 Markdown 附件（仅保留你的提问与正式回复，自动剥离工具调用日志与内部 thinking）、填入承接提示词并自动发送，随后即可直接在 Gemini 网页端接着聊。
- **纯本地运行、零额外 Python 依赖**：Sidecar（`service/watcher.py`）仅依赖 Python 3 标准库，HTTP 接口仅监听本机回环 `127.0.0.1`。

## 工作原理

```text
Gemini 网页端 → Antigravity：
  gemini.google.com ─(导出 Markdown)─► ~/Downloads/gemini-chats/[<项目名>/]<标题>.md
                                            │  (由 Sidecar service/watcher.py 监听)
                                            ▼
                                       Antigravity ConversationService（新建同名会话）

Antigravity → Gemini 网页端：
  Chrome 插件弹窗（「AGY → Gemini」）─(GET /conversations & /export)─► Sidecar (127.0.0.1:18765)
                                            │  (纯净对话 Markdown，去除工具日志与思考过程)
                                            ▼
                                       自动打开 gemini.google.com/app、上传 .md 附件并发送
```

1. **Chrome MV3 扩展（`extension/`）**：基于 [`iplaysoft/gemini_chat_exporter`](https://github.com/iplaysoft/gemini_chat_exporter)（MIT 协议）二次开发，补齐了 Chrome MV3 兼容修复、动态 **Antigravity 目标项目选择器**（`Gemini → AGY`），以及 **AGY → Gemini** 双向同步面板与自动注入器。
2. **Antigravity Sidecar（`service/watcher.py`）**：监听 `~/Downloads/gemini-chats/`（及一级项目子目录），在 `127.0.0.1:18765` 提供只读回环接口 `/projects`、`/conversations` 和 `/conversations/<id>/export`；按 SHA-256 去重、自动备份到 `imports/`，并通过 `ConversationService` 在选定项目中创建同名会话。

## 环境要求

- **Google Antigravity** `v2.35.0` 或更高版本（支持 `ConversationService` 与 Sidecar）
- **Node.js** `>= 20.18.1` 与 **npm** `>= 10`
- **Python** `>= 3.10`
- **Google Chrome**（或 Chromium 内核浏览器）

## 快速开始

1. 克隆仓库：
   ```bash
   git clone https://github.com/giga-drill/gemini-antigravity-sync.git
   cd gemini-antigravity-sync
   ```

2. 运行一键安装脚本（可选绑定默认 Antigravity 项目名称或 UUID）：
   ```bash
   python3 scripts/install.py
   # 或指定默认同步的 Antigravity 项目：
   python3 scripts/install.py --project-name my-project
   # 也可传入 --project-id <uuid> / --model pro
   ```
   该脚本会自动构建 `extension/dist/chrome`、创建 `~/Downloads/gemini-chats/`、注册 `~/.gemini/config/sidecars/gemini-chat-sync/sidecar.json`，并在 `~/.gemini/config/config.json` 中启用该 Sidecar。

3. 在 Chrome 中加载已解压的扩展：
   - 打开 `chrome://extensions/`
   - 开启右上角 **开发者模式**
   - 点击 **加载已解压的扩展程序**，选择 `<仓库路径>/extension/dist/chrome`

4. 若 Sidecar 未自动启动，重启一次 Antigravity 即可开始双向同步：
   - **Gemini → AGY**：打开任意 `https://gemini.google.com/` 对话，点击扩展图标，在 **「Gemini → AGY」** 中选择目标 Antigravity 项目（可选），点击 **「🚀 导出并保存」**（`Markdown` + `下载为文件`）。1–2 秒内 Antigravity 侧栏就会出现同名会话。
   - **AGY → Gemini**：点击扩展图标切换到 **「AGY → Gemini」**，按项目筛选或搜索标题，选中要同步的本地 Antigravity 会话并点击 **「🚀 同步到 Gemini」**。扩展会自动打开 `https://gemini.google.com/app`、上传纯净对话 `.md` 附件、填入承接提示词并自动发送。

## 配置项

可编辑 `~/.gemini/config/sidecars/gemini-chat-sync/sidecar.json`（或重新运行 `scripts/install.py`）：

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `GEMINI_SYNC_WATCH_DIR` | `~/Downloads/gemini-chats` | 监听导出 `.md` 文件的目录 |
| `GEMINI_SYNC_PROJECT_ID` | `""` | 可选的默认目标 Antigravity 项目 UUID |
| `GEMINI_SYNC_MODEL` | `flash` | 模型档位（`flash_lite`、`flash`、`pro`）或模型 ID |
| `GEMINI_SYNC_HTTP_PORT` | `18765` | 仅本机回环监听的端口，提供 `/projects`、`/conversations`、`/conversations/<id>/export`（设为 `0` 关闭） |
| `GEMINI_SYNC_BRAIN_DIR` | `~/.gemini/antigravity/brain` | 读取 Antigravity 会话记录的 brain 目录 |
| `GEMINI_SYNC_STABLE_SECONDS` | `1.5` | 文件大小与修改时间保持稳定的等待秒数 |
| `GEMINI_SYNC_MAX_INLINE_CHARS` | `180000` | 直接内联进初始提示词的最大字符数 |

Sidecar 运行日志位于 `~/.gemini/antigravity/sidecar_data/gemini-chat-sync/logs/`。

## 验证与测试

- **Python 单元测试**：
  ```bash
  PYTHONPATH=service python3 -m unittest service/test_watcher.py -v
  ```
- **扩展类型检查与生产构建**：
  ```bash
  cd extension
  npm run type-check
  BUILD_VARIANT=production BROWSER_TARGET=chrome ENABLE_USER_INPUT_IMAGE_EXPORT=true npm run build:bundle
  ```
- **单文件干跑（Dry-run）**：
  ```bash
  python3 service/watcher.py --file /path/to/chat.md --dry-run
  ```
- **真浏览器 MV3 + 实时 Sidecar 双向端到端测试**（需本机可用 `playwright-core` 及 `ANTIGRAVITY_LS_ADDRESS`、`ANTIGRAVITY_CSRF_TOKEN`）：
  ```bash
  node service/e2e_chrome_extension.mjs
  ```

## 隐私政策与 Chrome 商店打包

- **隐私政策**：见 [PRIVACY.md](PRIVACY.md)（100% 本地优先，零埋点，不上传任何第三方服务器）。
- **打包 Chrome 商店上传包**：运行 `python3 scripts/package_chrome_store.py`，提交文案与权限说明见 [docs/CHROME_WEB_STORE.md](docs/CHROME_WEB_STORE.md)。

## 开源协议

MIT — 详见 [LICENSE](LICENSE) 与 [extension/LICENSE](extension/LICENSE)。

*本项目为非官方开源社区工具，与 Google LLC 无隶属、背书或赞助关系。*
