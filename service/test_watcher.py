import json
import os
import socket
import tempfile
import unittest
import urllib.request
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

import watcher


SAMPLE_EXPORTER_MD = """---
title: "设计 \"Gemini\" 同步工具 & 计划"
author: "You"
date: 2026-11-25T03:00:00.000Z
url: https://gemini.google.com/app/abc123
model: "Gemini 3 Pro"
---

### 🧑 **You**

你好，帮我看一下同步方案。

---

### 🤖 **Gemini**

好的，我们可以用 Sidecar 监听目录。

---
"""


class WatcherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.watch_dir = self.root / "watch"
        self.imports_dir = self.root / "imports"
        self.projects_dir = self.root / "projects"
        self.state_file = self.root / "state.json"
        self.watch_dir.mkdir()
        self.projects_dir.mkdir()
        self.config = watcher.WatcherConfig(
            watch_dir=self.watch_dir,
            imports_dir=self.imports_dir,
            project_id="proj-123",
            model="flash",
            state_file=self.state_file,
            projects_dir=self.projects_dir,
            http_port=0,
            poll_interval=0.1,
            stable_seconds=1.5,
            max_inline_chars=5000,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_extract_title_from_frontmatter_h1_and_filename(self) -> None:
        self.assertEqual(
            watcher.extract_title(SAMPLE_EXPORTER_MD, Path("ignored.md")),
            '设计 "Gemini" 同步工具 & 计划',
        )
        self.assertEqual(
            watcher.extract_title('---\ntitle: "Reddit 推广文案创作 - Google Gemini"\n---\n', Path("ignored.md")),
            "Reddit 推广文案创作",
        )
        self.assertEqual(
            watcher.extract_title("# **标题测试** `v2` - Gemini\n\n正文", Path("ignored.md")),
            "标题测试 v2",
        )
        self.assertEqual(
            watcher.extract_title("没有标题的正文", Path("我的对话 (2).md")),
            "我的对话",
        )

    def test_ignores_temp_and_non_markdown_files(self) -> None:
        cr = self.watch_dir / "chat.md.crdownload"
        tmp = self.watch_dir / "chat.tmp"
        pdf = self.watch_dir / "chat.pdf"
        dot = self.watch_dir / ".hidden.md"
        md = self.watch_dir / "chat.md"
        for p in (cr, tmp, pdf, dot, md):
            p.write_text("hello", encoding="utf-8")

        self.assertFalse(watcher.is_eligible_markdown_file(cr))
        self.assertFalse(watcher.is_eligible_markdown_file(tmp))
        self.assertFalse(watcher.is_eligible_markdown_file(pdf))
        self.assertFalse(watcher.is_eligible_markdown_file(dot))
        self.assertTrue(watcher.is_eligible_markdown_file(md))

    def test_stability_guard_and_deduplication(self) -> None:
        md_file = self.watch_dir / "sync_test.md"
        md_file.write_text(SAMPLE_EXPORTER_MD, encoding="utf-8")

        fake_now = [100.0]
        mock_client = MagicMock(spec=watcher.ConversationServiceClient)
        mock_client.create_and_ensure_title.return_value = {
            "id": "conv-1",
            "annotations": {"title": '设计 "Gemini" 同步工具 & 计划'},
        }
        sw = watcher.SyncWatcher(
            self.config,
            client_factory=lambda: mock_client,
            time_fn=lambda: fake_now[0],
        )

        # First scan: records candidate, does not import yet
        self.assertEqual(sw.scan_once(), [])
        mock_client.create_and_ensure_title.assert_not_called()

        # Before stable_seconds elapsed: still waits
        fake_now[0] = 101.0
        self.assertEqual(sw.scan_once(), [])

        # After stable_seconds elapsed: imports once
        fake_now[0] = 102.0
        imported = sw.scan_once()
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]["conversationId"], "conv-1")
        self.assertTrue((self.imports_dir / "sync_test.md").exists())

        # Identical re-scan is skipped (deduped)
        fake_now[0] = 105.0
        self.assertEqual(sw.scan_once(), [])
        self.assertEqual(mock_client.create_and_ensure_title.call_count, 1)

        # Modified file content creates a new conversation after stabilizing
        md_file.write_text(SAMPLE_EXPORTER_MD + "\n追加一轮对话\n", encoding="utf-8")
        mock_client.create_and_ensure_title.return_value = {
            "id": "conv-2",
            "annotations": {"title": '设计 "Gemini" 同步工具 & 计划'},
        }
        self.assertEqual(sw.scan_once(), [])  # size/mtime changed, reset stability timer
        fake_now[0] = 107.0
        imported2 = sw.scan_once()
        self.assertEqual(len(imported2), 1)
        self.assertEqual(imported2[0]["conversationId"], "conv-2")

    def test_create_and_ensure_title_calls_update_when_missing(self) -> None:
        calls: list[tuple[str, dict]] = []

        class FakeResponse:
            def __init__(self, payload: dict) -> None:
                self._payload = payload

            def read(self) -> bytes:
                return json.dumps(self._payload).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(req, timeout=15.0):
            method = req.full_url.rsplit("/", 1)[-1]
            data = json.loads(req.data.decode("utf-8"))
            calls.append((method, data))
            self.assertEqual(req.get_header("X-antigravity-csrf-token"), "secret-token")
            if method == "CreateConversation":
                return FakeResponse({"conversation": {"id": "conv-99", "annotations": {}}})
            if method == "UpdateConversation":
                return FakeResponse({"conversation": {"id": "conv-99", "annotations": {"title": data["annotations"]["title"]}}})
            raise AssertionError(f"Unexpected method {method}")

        client = watcher.ConversationServiceClient(
            ls_address="127.0.0.1:12345",
            csrf_token="secret-token",
            urlopen_fn=fake_urlopen,
        )
        conv = client.create_and_ensure_title(
            project_id="proj-123",
            title="我的精准标题",
            model="flash",
            prompt_text="历史内容",
        )
        self.assertEqual(conv["id"], "conv-99")
        self.assertEqual(conv["annotations"]["title"], "我的精准标题")
        self.assertEqual([c[0] for c in calls], ["CreateConversation", "UpdateConversation"])
        self.assertEqual(calls[0][1].get("projectId"), "proj-123")

        calls.clear()
        client.create_and_ensure_title(
            project_id="",
            title="无项目标题",
            model="flash",
            prompt_text="历史内容",
        )
        self.assertNotIn("projectId", calls[0][1])

    def test_project_discovery_routing_and_subfolder_watch(self) -> None:
        (self.projects_dir / "p1.json").write_text(
            json.dumps({
                "id": "proj-alpha",
                "name": "AlphaApp",
                "projectResources": {"resources": [{"folderUri": "file:///tmp/alpha"}]},
            }),
            encoding="utf-8",
        )
        (self.projects_dir / "p2.json").write_text(
            json.dumps({
                "id": "proj-beta",
                "name": "BetaTool",
                "projectResources": {"resources": [{"gitFolder": {"folderUri": "file:///tmp/beta"}}]},
            }),
            encoding="utf-8",
        )
        (self.projects_dir / "sidecar.json").write_text(
            json.dumps({"id": "proj-sc", "name": "internal/sidecar", "sidecar": {"sidecarId": "x"}}),
            encoding="utf-8",
        )
        (self.projects_dir / "default-cli-project.json").write_text(
            json.dumps({"id": "default-cli-project", "name": "CLI Project"}),
            encoding="utf-8",
        )

        projects = watcher.list_antigravity_projects(self.projects_dir)
        self.assertEqual([p["name"] for p in projects], ["AlphaApp", "BetaTool"])
        self.assertEqual(projects[0]["folder"], "/tmp/alpha")
        self.assertEqual(projects[1]["folder"], "/tmp/beta")

        # 1) Explicit frontmatter ID takes priority
        fm_id_md = '---\ntitle: "T1"\nantigravity_project_id: "proj-beta"\n---\nHello'
        self.assertEqual(
            watcher.resolve_target_project_id(fm_id_md, self.watch_dir / "AlphaApp" / "t1.md", self.config),
            "proj-beta",
        )
        # 2) Subfolder name resolves to matching project ID
        sub_dir = self.watch_dir / "AlphaApp"
        sub_dir.mkdir()
        sub_file = sub_dir / "chat.md"
        sub_file.write_text(SAMPLE_EXPORTER_MD, encoding="utf-8")
        self.assertEqual(
            watcher.resolve_target_project_id(SAMPLE_EXPORTER_MD, sub_file, self.config),
            "proj-alpha",
        )
        # 3) Root file falls back to config default
        self.assertEqual(
            watcher.resolve_target_project_id(SAMPLE_EXPORTER_MD, self.watch_dir / "root.md", self.config),
            "proj-123",
        )

        # Subfolder scan imports and routes to proj-alpha + preserves subfolder in imports/
        fake_now = [100.0]
        mock_client = MagicMock(spec=watcher.ConversationServiceClient)
        mock_client.create_and_ensure_title.return_value = {"id": "conv-sub", "annotations": {"title": '设计 "Gemini" 同步工具 & 计划'}}
        sw = watcher.SyncWatcher(self.config, client_factory=lambda: mock_client, time_fn=lambda: fake_now[0])
        self.assertEqual(sw.scan_once(), [])
        fake_now[0] = 102.0
        imported = sw.scan_once()
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]["projectId"], "proj-alpha")
        self.assertEqual(mock_client.create_and_ensure_title.call_args.kwargs["project_id"], "proj-alpha")
        self.assertTrue((self.imports_dir / "AlphaApp" / "chat.md").exists())

    def test_projects_http_endpoint(self) -> None:
        (self.projects_dir / "p1.json").write_text(
            json.dumps({"id": "proj-alpha", "name": "AlphaApp", "projectResources": {}}),
            encoding="utf-8",
        )
        http_cfg = watcher.WatcherConfig(
            watch_dir=self.watch_dir,
            imports_dir=self.imports_dir,
            project_id="proj-alpha",
            model="flash",
            state_file=self.state_file,
            projects_dir=self.projects_dir,
            http_port=18991,
        )
        server = watcher.start_projects_http_server(http_cfg)
        self.assertIsNotNone(server)
        try:
            with urllib.request.urlopen("http://127.0.0.1:18991/projects", timeout=3) as resp:
                self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "*")
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["defaultProjectId"], "proj-alpha")
                self.assertEqual(len(data["projects"]), 1)
                self.assertEqual(data["projects"][0]["id"], "proj-alpha")
        finally:
            server.shutdown()
            server.server_close()


class ConversationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.brain = self.root / "brain"
        self.logs = self.brain / "chat_001" / ".system_generated" / "logs"
        self.logs.mkdir(parents=True)
        self.full = self.logs / "transcript_full.jsonl"
        self.short = self.logs / "transcript.jsonl"

    def test_brain_config(self):
        with patch.dict(os.environ, clear=True):
            self.assertEqual(watcher.load_config_from_env().brain_dir, Path.home() / ".gemini/antigravity/brain")
            os.environ["GEMINI_SYNC_BRAIN_DIR"] = "~/example-brain"
            self.assertEqual(watcher.load_config_from_env().brain_dir, Path.home() / "example-brain")

    def test_rpc_requests(self):
        response = MagicMock()
        response.__enter__.return_value.read.side_effect = [
            b'{"conversations":[{"id":"chat_001"}]}', b'{}', b'{"conversation":{"id":"chat_001"}}',
        ]
        send = MagicMock(return_value=response)
        client = watcher.ConversationServiceClient("localhost", "", urlopen_fn=send)
        self.assertEqual(client.list_conversations(), [{"id": "chat_001"}])
        self.assertEqual(client.list_conversations("project", 7), [])
        self.assertEqual(client.get_conversation("chat_001"), {"id": "chat_001"})
        requests = [call.args[0] for call in send.call_args_list]
        base = "http://localhost/product.v1.ConversationService/"
        self.assertEqual([req.full_url for req in requests], [
            base + "ListConversations", base + "ListConversations", base + "GetConversation",
        ])
        defaults = {"pageSize": 50, "includeArchived": False, "parentConversationId": ""}
        self.assertEqual([json.loads(req.data) for req in requests], [
            defaults, {**defaults, "pageSize": 7, "projectId": "project"}, {"conversationId": "chat_001"},
        ])

    def test_get_conversation_direct_and_wrapped(self):
        conversation = {
            "id": "chat_001",
            "metadata": {"projectId": "project", "createTime": "2026-01-02T03:04:05Z"},
            "annotations": {"title": "Title"},
            "state": {"summary": "Summary"},
        }
        client = watcher.ConversationServiceClient("localhost", "")
        for payload in (conversation, {"conversation": conversation}):
            with self.subTest(payload=payload), patch.object(client, "_post", return_value=payload):
                self.assertEqual(client.get_conversation("chat_001"), conversation)

    def test_clean_markdown(self):
        user = {"source": "USER_EXPLICIT", "type": "USER_INPUT"}
        model = {"source": "MODEL", "type": "PLANNER_RESPONSE"}
        records = [
            {**user, "content": "hidden<USER_REQUEST>你好\nworld</USER_REQUEST>hidden"},
            {**model, "content": " Hello ", "thinking": "hidden", "tool_calls": ["hidden"]},
            {**user, "content": "<ADDITIONAL_METADATA>hidden\nhidden</ADDITIONAL_METADATA>Next"
                                "<CONTEXT_SUMMARY>hidden</CONTEXT_SUMMARY>"},
            {**user, "content": "<USER_REQUEST>/compact</USER_REQUEST>"},
            {**user, "content": "<CONTEXT_SUMMARY>hidden</CONTEXT_SUMMARY>"},
            {**user, "source": "SYSTEM", "content": "hidden"},
            {**user, "type": "OTHER", "content": "hidden"},
            {**model, "type": "TOOL_RESULT", "content": "hidden"},
            {**model, "source": "SYSTEM", "content": "hidden"},
            {**model, "thinking": "hidden", "content": " "},
            {**model, "content": ["hidden"]},
            None,
        ]
        self.full.write_text("incomplete\n" + "\n".join(map(json.dumps, records)), encoding="utf-8")
        self.short.write_text(json.dumps({**user, "content": "hidden"}))
        title = '计划: "A/B"'
        result = watcher.export_antigravity_conversation("chat_001", self.brain, {
            "title": title, "projectId": "project", "projectName": "Example",
        })
        self.assertEqual(result["turnCount"], 3)
        self.assertEqual(result["filename"], "计划_ _A_B_.md")
        header, body = result["markdown"].split("\n---\n")
        self.assertTrue(header.startswith("---\ntitle: " + json.dumps(title, ensure_ascii=False)))
        self.assertIn('\nsource: antigravity\nconversation_id: "chat_001"\nproject_name: "Example"\nexported_at: ', header)
        self.assertEqual(body, "\n## You\n\n你好\nworld\n\n## Antigravity\n\nHello\n\n## You\n\nNext\n")
        self.assertEqual(result["handoverPrompt"], (
            f"以下是从 Antigravity 同步过来的历史对话记录（标题：「{title}」），完整内容见附件 Markdown 文件。"
            "请你先阅读附件掌握上下文，简短总结当前进展并确认已接管上下文，不需要重复执行已经完成的操作，接下来我们继续往下聊。"
        ))

    def test_id_and_file_boundaries(self):
        for cid in ("", "a" * 7, "a" * 129, "../chat_001", "chat_001\n", "chat.001"):
            with self.subTest(cid=cid), self.assertRaises(ValueError):
                watcher.export_antigravity_conversation(cid, self.brain)
        self.full.touch()
        self.short.touch()
        for cid in ("chat_001", "a" * 128):
            with self.assertRaises(FileNotFoundError):
                watcher.export_antigravity_conversation(cid, self.brain)

    @patch.object(watcher.ConversationServiceClient, "from_env")
    def test_loopback_conversations(self, from_env):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        config = replace(watcher.load_config_from_env(), http_port=port, brain_dir=self.brain, projects_dir=self.root)
        (self.root / "project.json").write_text(json.dumps({"id": "project", "name": "Example"}))
        server = watcher.start_projects_http_server(config)
        self.assertIsNotNone(server)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def get(path, status=200, origin=None):
            request = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
            if origin:
                request.add_header("Origin", origin)
            try:
                response = urllib.request.urlopen(request, timeout=3)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                self.assertEqual(response.status, status, path)
                return json.load(response)

        client = from_env.return_value
        first = {"id": "chat_001", "annotations": {"title": "Title"}, "state": {"summary": "other"},
                 "metadata": {"projectId": "project", "createTime": "2026-01-02T03:04:05Z"}}
        client.list_conversations.return_value = [
            first,
            {"id": "chat_002", "state": {"summary": "长" * 81}, "projectId": "project", "createTime": "legacy"},
            {"id": "chat_003"},
            {"id": "../invalid"},
        ]
        self.full.touch()
        self.short.write_text(json.dumps({"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Ready"}))
        self.assertEqual(get("/health"), {"ok": True})
        get("/conversations", 403, "https://example.org")
        for size in ("0", "-1", "bad"):
            get("/conversations?pageSize=" + size, 400)
        client.list_conversations.assert_not_called()
        items = get("/conversations?projectId=a%20b&pageSize=3", origin="chrome-extension://example")["conversations"]
        client.list_conversations.assert_called_once_with("a b", 3)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0], {"id": "chat_001", "title": "Title", "projectId": "project",
                                    "projectName": "Example", "createTime": "2026-01-02T03:04:05Z", "hasTranscript": True})
        self.assertEqual(items[1]["title"], "长" * 80)
        self.assertEqual(items[1]["projectId"], "project")
        self.assertEqual(items[1]["projectName"], "Example")
        self.assertEqual(items[1]["createTime"], "legacy")
        self.assertFalse(items[1]["hasTranscript"])
        self.assertEqual(items[2]["title"], "chat_003")
        for cid in ("short", "%2E%2E%2Fchat_001", "../chat_001"):
            get(f"/conversations/{cid}/export", 400)
        client.get_conversation.assert_not_called()
        client.get_conversation.return_value = {**first, "projectId": "stale", "createTime": "stale"}
        result = get("/conversations/chat_001/export")
        client.get_conversation.assert_called_once_with("chat_001")
        self.assertEqual(set(result), {"id", "title", "projectId", "projectName", "filename", "turnCount",
                                       "markdown", "handoverPrompt", "createTime"})
        for field in ("title", "projectId", "projectName", "createTime"):
            self.assertEqual(result[field], items[0][field])
        self.assertIn('project_name: "Example"', result["markdown"])
        self.assertEqual(result["filename"], "Title.md")
        self.assertIn("## Antigravity\n\nReady", result["markdown"])
        client.get_conversation.return_value = {"id": "chat_001", "projectId": "project", "createTime": "legacy"}
        legacy = get("/conversations/chat_001/export")
        self.assertEqual(legacy["projectName"], "Example")
        self.assertEqual(legacy["createTime"], "legacy")
        client.list_conversations.side_effect = RuntimeError("offline")
        get("/conversations", 502)
        client.list_conversations.assert_called_with("", 50)
        client.get_conversation.side_effect = RuntimeError("offline")
        self.full.write_text(self.short.read_text())
        self.short.unlink()
        self.assertEqual(get("/conversations/chat_001/export")["title"], "chat_001")
        self.full.write_text("")
        from_env.reset_mock()
        get("/conversations/chat_001/export", 404)
        from_env.assert_not_called()
        self.short.write_text(json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "Hi"}))
        from_env.side_effect = RuntimeError("missing environment")
        self.assertIn("## You\n\nHi", get("/conversations/chat_001/export")["markdown"])
        get("/conversations", 502)


if __name__ == "__main__":
    unittest.main()
