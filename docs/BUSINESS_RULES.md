# Business Rules: Gemini Web <-> Antigravity Bidirectional Sync

## Scope
Rules governing the local bidirectional sync workflow between `gemini.google.com` and the Antigravity Desktop app (`v2.35.0+`).

## Confirmed Rules — Gemini Web -> Antigravity

1. **Upstream Extension & License**
   - Uses `iplaysoft/gemini_chat_exporter` under the MIT License (`extension/LICENSE` preserved).
   - Minimal Chrome MV3 adjustments:
     - Markdown (`.md`) downloads route to `gemini-chats/<title>.md` with `saveAs: false`; PDF/HTML/TXT export behavior remains unchanged.
     - Fallback to base64 `data:` URL in MV3 Service Workers where `URL.createObjectURL` is unavailable.
     - `content.js` compiles as a self-contained classic IIFE for Chrome MV3 `content_scripts`, avoids `innerHTML` on Trusted-Types-protected pages, and uses `webextension-polyfill` uniformly.

2. **Drop Directory & Per-Project Routing**
   - Chrome extension exports Markdown files into `~/Downloads/gemini-chats/` (or `~/Downloads/gemini-chats/<project-name>/` when a specific Antigravity project is selected in the popup, with `antigravity_project_id` / `antigravity_project_name` recorded in YAML frontmatter).
   - Sidecar exposes a loopback-only read-only endpoint `GET http://127.0.0.1:18765/projects` (configurable via `GEMINI_SYNC_HTTP_PORT`, `0` to disable) listing user-facing Antigravity projects from `~/.gemini/config/projects/*.json` (excluding internal sidecar and `default-cli-project` entries).
   - Temporary/incomplete files (`.crdownload`, `.tmp`, `.part`, hidden dotfiles) and non-`.md` files are ignored.

3. **Sidecar Trigger & Stability**
   - Antigravity Sidecar `gemini-chat-sync` monitors `watch_dir` and 1-level project subdirectories (`watch_dir/*/*.md`).
   - A file is processed only when `size > 0` and `(size, mtime_ns)` remain unchanged for at least `GEMINI_SYNC_STABLE_SECONDS` (default `1.5s`).

4. **Title Extraction & Target Conversation Creation**
   - Title is extracted from YAML frontmatter `title:`, falling back to the first H1 heading or sanitized filename stem, and trailing ` - Google Gemini` / ` - Gemini` suffixes are stripped.
   - Target `projectId` is resolved in priority order: (1) frontmatter `antigravity_project_id`, (2) frontmatter `antigravity_project_name` or parent subfolder name matched against `~/.gemini/config/projects/*.json`, (3) Sidecar default `GEMINI_SYNC_PROJECT_ID` (omitted if unset).
   - Calls `product.v1.ConversationService/CreateConversation` with:
     - `projectId`: optional (`GEMINI_SYNC_PROJECT_ID`, omitted if unset).
     - `title`: extracted conversation title.
     - `tags`: `["gemini-web-sync"]`.
     - `model`: configurable via `GEMINI_SYNC_MODEL` (default `"flash"`).
     - `prompt`: embeds full Markdown content when `<= GEMINI_SYNC_MAX_INLINE_CHARS` (default `180000`), or a truncated preview + reference to the workspace backup copy in `imports/` when larger; instructs the agent not to redo completed work, briefly summarize progress, reply `"已接管上下文，请继续"`, and wait for the user.
   - Verifies returned `annotations.title == title`; if mismatched or empty, calls `UpdateConversation` to set the exact title.

5. **Deduplication & Workspace Backup**
   - Processed files are tracked by SHA-256 hash in `state.json` (`processed_hashes`).
   - Identical re-exports (same SHA-256) are skipped to prevent duplicate Antigravity conversations across restarts or accidental re-downloads.
   - Updated re-exports (different SHA-256) create a new Antigravity conversation.
   - Every processed Markdown file is backed up into `imports/` before creating the conversation.

## Confirmed Rules — Antigravity -> Gemini Web

6. **Bidirectional Integration**
   - Integrated directly into the existing `gemini-antigravity-sync` Sidecar (`127.0.0.1:18765`) and Chrome extension popup via a mode switcher (`Gemini → Antigravity` / `Antigravity → Gemini`).

7. **Antigravity Conversation Discovery & Clean Export**
   - Sidecar exposes loopback-only read-only endpoints:
     - `GET /conversations?projectId=<optional>&pageSize=<optional>`: lists non-archived, top-level Antigravity conversations via `product.v1.ConversationService/ListConversations`, enriched with `projectName` and `hasTranscript`.
     - `GET /conversations/<id>/export`: validates `<id>` against strict identifier rules (preventing path traversal), reads `~/.gemini/antigravity/brain/<id>/.system_generated/logs/transcript_full.jsonl` (falling back to `transcript.jsonl`), and renders clean Markdown.
   - **Clean Conversation Mode (Default)**:
     - Includes only explicit user inputs (`source == "USER_EXPLICIT"`, `type == "USER_INPUT"`) and user-facing assistant replies (`source == "MODEL"`, `type == "PLANNER_RESPONSE"` with non-empty `content`).
     - Strips internal `<USER_REQUEST>`, `<ADDITIONAL_METADATA>`, and `<CONTEXT_SUMMARY>` wrapper tags, omits internal `thinking` and raw `tool_calls` logs, and skips empty/pure-slash-command turns (e.g. `/compact`).
   - Returns `{ id, title, projectId, projectName, filename, turnCount, markdown, handoverPrompt }`.

8. **Auto-Injection into Gemini Web (`gemini.google.com/app`)**
   - Triggered from the Chrome extension popup and orchestrated by the MV3 Background Service Worker (so popup dismissal does not interrupt tab load or injection).
   - Opens a new `https://gemini.google.com/app` tab, waits for the composer to be ready, attaches the exported `.md` file via `DataTransfer` (file input / drop / paste) with a safe inline-text fallback if the upload UI does not register the file, fills the handover prompt without using `innerHTML` (CSP / Trusted Types safe), and automatically clicks the Send button once enabled.
