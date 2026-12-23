# Chrome Web Store Submission Guide — ChatFerry

Everything ready to paste into the [Chrome Web Store Developer Dashboard](https://chrome.google.com/webstore/devconsole) once your developer account (\$5 one-time fee) is active.

## 1. Build the Upload Package

```bash
python3 scripts/package_chrome_store.py
```

Upload the generated `release/chatferry-chrome-v<version>.zip` to the Chrome Web Store Dashboard.

## 2. Store Listing Copy

- **Extension Name (EN)**: `ChatFerry — Sync for Gemini & Antigravity`
- **Extension Name (ZH-CN)**: `ChatFerry — Gemini 与 Antigravity 双向同步`
- **Short Description (EN, <= 132 chars)**:
  `Bidirectionally sync and export conversations between Gemini web and local Antigravity in Markdown, PDF, HTML, or TXT.`
- **Short Description (ZH-CN, <= 132 chars)**:
  `在 Gemini 网页端与本地 Antigravity 之间双向同步对话，并支持导出为 Markdown、PDF、HTML 或 TXT。`
- **Category**: Productivity
- **Privacy Policy URL**:
  `https://github.com/giga-drill/gemini-antigravity-sync/blob/main/PRIVACY.md`
- **Homepage / Support URL**:
  `https://github.com/giga-drill/gemini-antigravity-sync`

### Detailed Description (EN)

```text
ChatFerry lets you export Google Gemini web conversations (Markdown, PDF, HTML, TXT) and—when paired with the optional open-source local Sidecar—bidirectionally sync conversations between gemini.google.com and your local Antigravity desktop app.

Key Features:
• Export Gemini web chats to Markdown, PDF (Notion / Academic / Screenplay themes), HTML, or TXT, or copy directly to clipboard.
• Export current chat, selected turns, or batch history.
• Gemini → Antigravity: Pick your target local Antigravity project right in the popup and silently save Markdown so the local Sidecar creates a titled, resumable Antigravity conversation automatically.
• Antigravity → Gemini: Switch to the "AGY → Gemini" tab, search/filter your local Antigravity conversations, and send a clean Markdown transcript (user prompts + assistant replies, without raw tool logs) directly into a new gemini.google.com chat.
• 100% Local-First & Open Source: Zero analytics, zero remote servers. All data stays on your machine.

Works standalone on gemini.google.com without any local setup for exporting chats. To enable bidirectional Antigravity sync, install the open-source companion Sidecar from GitHub:
https://github.com/giga-drill/gemini-antigravity-sync

Unofficial open-source community tool. Not affiliated with, endorsed by, or sponsored by Google LLC.
```

## 3. Single Purpose & Permission Justifications

### Single Purpose Description
`Export conversations from gemini.google.com and bidirectionally sync them with the user's optional local Antigravity Sidecar.`

### Permission Justifications
- **`activeTab`**: Access the currently active `gemini.google.com` tab when the user clicks the extension popup to extract or inject a conversation.
- **`scripting`**: Recover and inject the extension's content script into an already-open `gemini.google.com` tab if the tab was opened before extension install/reload.
- **`storage`**: Persist user preferences (export format, language, theme, selected Antigravity project) and local export cache in browser storage.
- **`tabs`**: Open a new `https://gemini.google.com/app` tab (or reuse an open empty `/app` tab) when syncing a conversation from local Antigravity to Gemini, and coordinate batch export across chats.
- **`clipboardWrite`**: Support the "Copy to Clipboard" output mode when the user explicitly chooses clipboard export.
- **`downloads`**: Save exported Markdown, PDF, HTML, or TXT files directly to the user's local Downloads folder (`gemini-chats/`).
- **Host permissions**:
  - `https://gemini.google.com/*`: Read conversation content for export and inject user-selected Antigravity transcripts into a new Gemini chat.
  - `https://*.googleusercontent.com/*`: Fetch user-uploaded images displayed inside the user's own Gemini conversation so they can be embedded in exported files.
  - `http://127.0.0.1:18765/*`: Communicate exclusively with the user's optional local loopback Antigravity Sidecar to list local projects/conversations and fetch clean Markdown transcripts. No external server is contacted.

### Reviewer Testing Notes (Important!)
```text
No login to any third-party service is required by ChatFerry.
1. Standalone test (no local Sidecar needed): Open any conversation on https://gemini.google.com/, click the ChatFerry toolbar icon, and click "Export and Save" (Markdown / PDF / HTML / TXT) or "Copy to Clipboard".
2. Optional local Sidecar mode ("AGY → Gemini" tab and target project dropdown): Connects only to http://127.0.0.1:18765 on localhost. When the Sidecar is not installed, the extension gracefully displays an offline notice and all standalone Gemini export features continue to work normally.
```
