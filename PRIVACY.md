# Privacy Policy — ChatFerry

Last updated: 2026-12-23

**ChatFerry — Sync for Gemini & Antigravity** ("ChatFerry") is an open-source, local-first browser extension. Your privacy is fundamental to how the extension works.

## 1. Data Collection

ChatFerry does **not** collect, track, sell, rent, or transmit your personal data, browsing history, or conversation contents to any developer-controlled or third-party remote server.

- No analytics or telemetry scripts are included.
- No remote backend server is operated by the extension author.
- No user accounts or sign-ins are required by ChatFerry.

## 2. How Data Is Processed Locally

When you explicitly trigger an export or sync action in the extension popup:

- **Gemini Web (`https://gemini.google.com/*`)**: ChatFerry reads the active conversation DOM on the page solely to format and export your conversation (Markdown, PDF, HTML, or TXT) or to inject a conversation you explicitly selected from your local Antigravity instance into a new Gemini chat.
- **User-uploaded images (`https://*.googleusercontent.com/*`)**: When image export is enabled, ChatFerry fetches user-uploaded images displayed in your active Gemini conversation locally inside the browser to embed them into your exported file.
- **Local Sidecar (`http://127.0.0.1:18765/*`)**: ChatFerry communicates exclusively with the optional local loopback Sidecar running on your own machine (`127.0.0.1`) to list your local Antigravity projects/conversations and read the conversation you choose to sync. No data leaves your computer through this endpoint.
- **Local Browser Storage (`chrome.storage` / IndexedDB)**: Used solely to remember your extension preferences (format, language, target project selection) and local export cache inside your browser.

## 3. Data Sharing

ChatFerry never transfers user data to third parties. All processing happens locally in your browser and—when you opt to install the companion Sidecar—with your local Antigravity desktop application.

## 4. Open Source & Contact

The complete source code is publicly auditable at:
https://github.com/giga-drill/gemini-antigravity-sync

If you have questions or privacy concerns, please open an issue at:
https://github.com/giga-drill/gemini-antigravity-sync/issues
