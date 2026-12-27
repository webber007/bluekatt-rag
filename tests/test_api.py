"""Opt-in API tests. Use the Compose Qdrant server but never the app collection."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx


@unittest.skipUnless(os.getenv("RUN_INTEGRATION") == "1", "requires a running Qdrant")
class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app import main

        collection = f"rag_test_{uuid4().hex}"
        url = f"{os.environ['QDRANT_URL'].rstrip('/')}/collections/{collection}"

        def drop_test_collection():
            response = httpx.delete(url, timeout=20)
            if response.status_code != 404:
                response.raise_for_status()

        cls.data = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.enterClassContext(patch.object(main, "DATA_DIR", cls.data))
        cls.enterClassContext(patch.object(main, "COLLECTION", collection))
        cls.enterClassContext(patch.object(main, "SERVER_KEY", ""))
        cls.addClassCleanup(drop_test_collection)
        cls.client = cls.enterClassContext(TestClient(main.app, base_url="http://127.0.0.1:8000"))
        cls.client.post("/api/auth/setup", json={"username": "TestAdmin", "password": uuid4().hex}).raise_for_status()
        cls.headers = {"Authorization": "Bearer test-token"}

    def upload(self, name, text, content_type="text/plain"):
        response = self.client.post(
            "/api/documents", files={"file": (name, text.encode(), content_type)}
        )
        self.assertTrue(response.is_success, response.text)
        return response.json()

    def test_document_lifecycle(self):
        question = "银河图书馆的借阅期限是多久？"
        text = "银河图书馆的借阅期限是 30 天。"
        first = self.upload("图书馆.txt", text)
        self.assertFalse(first["duplicate"])
        self.assertEqual(first["chunks"], 1)
        duplicate = self.upload("图书馆.txt", text)
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["id"], first["id"])
        second = self.upload("餐厅.txt", "银河餐厅每天 9 点开门。")
        ids = [d["id"] for d in self.client.get("/api/documents").json()]
        self.assertCountEqual(ids, [first["id"], second["id"]])

        def search(**options):
            result = self.client.post("/api/search", json={"question": question, **options})
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()

        top = search()[0]
        self.assertEqual(top["document_id"], first["id"])
        self.assertEqual(top["text"], text)
        self.assertEqual(top["chunk_index"], 1)
        filtered = search(document_ids=[second["id"]])
        self.assertEqual({s["document_id"] for s in filtered}, {second["id"]})
        for doc_id in ids:
            self.assertEqual(self.client.delete(f"/api/documents/{doc_id}").status_code, 204)
        self.assertEqual(self.client.get("/api/documents").json(), [])
        self.assertEqual(search(), [])

    def test_markdown_upload(self):
        text = "# 星河展馆\n\n- 开放时间为 **9 点**。\n- 入口编号为 `A3`。"
        doc = self.upload("展馆.md", text, "text/markdown")
        self.addCleanup(self.client.delete, f"/api/documents/{doc['id']}")
        body = {"question": "星河展馆的开放时间？", "document_ids": [doc["id"]]}
        result = self.client.post("/api/search", json=body)
        self.assertEqual(result.status_code, 200, result.text)
        source = result.json()[0]
        self.assertEqual(source["document_id"], doc["id"])
        self.assertEqual(source["filename"], "展馆.md")
        self.assertEqual(source["text"], text)

        async def fake_generate(client, **kwargs):
            yield "9 点 [1]"

        with patch("app.main.generate", fake_generate):
            reply = self.client.post("/api/chat", json=body, headers=self.headers)
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(json.loads(next(reply.iter_lines()))["sources"][0]["filename"], "展馆.md")

    def test_note_lifecycle(self):
        text = "# 营业时间 🕘\n\n- 门店每周三 **9 点** 开门。"
        with patch("app.main.generate") as generate:
            response = self.client.post("/api/notes", json={"text": "\n " + text.replace("\n", "\r\n") + " "})
            self.assertEqual(response.status_code, 200, response.text)
            generate.assert_not_called()
        note = response.json()
        self.assertFalse(note["duplicate"])
        self.assertEqual(note["filename"], "笔记 · 营业时间 🕘")
        self.assertEqual(note["size"], len(text.encode()))
        self.assertEqual(note["chunks"], 1)
        path = f"/api/documents/{note['id']}"
        self.addCleanup(self.client.delete, path)
        again = self.client.post("/api/notes", json={"text": text}).json()
        for duplicate in (again, self.upload("营业时间.md", text, "text/markdown")):
            self.assertTrue(duplicate["duplicate"])
            self.assertEqual(duplicate["id"], note["id"])
        self.assertEqual([doc["id"] for doc in self.client.get("/api/documents").json()], [note["id"]])
        query = {"question": "门店周三什么时候开门？"}
        source = self.client.post("/api/search", json=query).json()[0]
        self.assertEqual(source["document_id"], note["id"])
        self.assertEqual(source["filename"], note["filename"])
        self.assertEqual(source["text"], text)
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(self.client.post("/api/search", json=query).json(), [])

    def test_note_limits(self):
        for value in (" \r\n ", "a\0b", "a\u202eb", "字" * 4001):
            with self.subTest(length=len(value)):
                response = self.client.post("/api/notes", json={"text": value})
                self.assertEqual(response.status_code, 400)
                self.assertIsInstance(response.json()["detail"], str)
        for body in ({}, {"text": None}, {"text": "内容", "name": "指定标题"}):
            self.assertEqual(self.client.post("/api/notes", json=body).status_code, 422)
        cross_site = self.client.post("/api/notes", json={"text": "内容"}, headers={"Origin": "https://example.org"})
        self.assertEqual(cross_site.status_code, 403)
        self.assertEqual(self.client.get("/api/documents").json(), [])
        response = self.client.post("/api/notes", json={"text": "字" * 4000})
        self.assertEqual(response.status_code, 200, response.text)
        note = response.json()
        self.addCleanup(self.client.delete, f"/api/documents/{note['id']}")
        self.assertEqual(note["filename"], "笔记 · " + "字" * 24 + "…")
        self.assertGreater(note["chunks"], 1)

    def test_disk_and_libraries(self):
        name = "说明.md"
        raw = "  # 工作手册\r\n甲部门\r\n".encode("gb18030")
        lib = self.client.post("/api/libraries", json={"name":"公司"}).raise_for_status().json()["id"]
        path = f"/api/libraries/{lib}"
        self.addCleanup(self.client.delete, path)
        self.assertEqual(self.client.post("/api/libraries", json={"name": "公司"}).status_code, 409)
        def upload(library_id):
            return self.client.post("/api/documents", params={"library_id": library_id},
                                    files={"file":(name, raw, "text/markdown")}).raise_for_status().json()
        a, b = upload(lib), upload("default")
        self.assertNotEqual(a["id"], b["id"])
        url = "/api/documents/" + a["id"]
        self.addCleanup(self.client.delete, url)
        self.addCleanup(self.client.delete, "/api/documents/" + b["id"])
        self.assertEqual((self.data/"knowledge/公司/说明.md").read_bytes(), raw)
        self.assertEqual(self.client.get(url+"/download").content, raw)
        self.assertEqual(self.client.delete(path).status_code,409)
        query = {"question":"工作", "document_ids":[a["id"]]}
        self.assertEqual(self.client.post("/api/search", json=query).status_code, 404)
        self.assertEqual(self.client.post("/api/chat", json=query,headers=self.headers).status_code,404)
        query["library_id"] = lib
        self.assertEqual(self.client.post("/api/search", json=query).json()[0]["document_id"],a["id"])
        self.client.put(path,json={"name":"单位"}).raise_for_status()
        self.assertTrue((self.data/"knowledge/单位/说明.md").exists())
        source = self.client.get(url).json()
        change = {k:source[k] for k in ("filename","text","revision","library_id")}
        change["filename"] = "人员.md"
        saved = self.client.put(url,json=change).raise_for_status().json()
        self.assertEqual(self.client.get(url+"/download").content,raw)
        self.assertEqual(self.client.put(url,json=change).status_code,409)
        self.assertEqual(self.client.delete(url,params={"revision":change["revision"]}).status_code,409)
        change.update(text="新内容",library_id="default",revision=saved["revision"])
        self.client.put(url,json=change).raise_for_status()
        self.assertEqual((self.data/"knowledge/默认知识库/人员.md").read_text(),"新内容")
        self.assertFalse((self.data/"knowledge/单位/人员.md").exists())
        self.assertEqual(self.client.post("/api/search",json=query).status_code,404)
        self.assertEqual(self.client.post("/api/reindex").json()["indexed"],2)
        self.assertEqual(self.client.delete(path).status_code,204)

    def test_note_source_and_model_routing(self):
        doc = self.client.post("/api/notes",json={"text":"设备型号\nQ911"}).json()
        self.addCleanup(self.client.delete, "/api/documents/"+doc["id"])
        self.assertEqual((self.data/"notes/默认知识库/设备型号.md").read_text(),"设备型号\nQ911")
        received = []
        async def fake(client, **options):
            received.append(options)
            yield "Q911"
        url = "/api/settings/models"
        allowed = self.client.get("/api/health").json()["allowed_models"]
        self.addCleanup(self.client.put, url, json={"allowed_models": allowed})
        body = {"question": "型号", "provider": "ollama", "model": "offline"}
        with patch("app.main.generate",fake):
            self.assertEqual(self.client.post("/api/chat", json=body).status_code, 403)
            self.client.put(url, json={"allowed_models": [{"provider": "ollama", "model": "offline"}]}).raise_for_status()
            self.client.post("/api/chat", json=body).raise_for_status()
        self.assertEqual(received[0]["api_key"],"")
        self.assertEqual(received[0]["provider"].id,"ollama")
        self.assertEqual(received[0]["model"],"offline")

    def test_chat(self):
        calls = []

        async def fake_generate(client, **kwargs):
            calls.append(kwargs)
            yield "12 个月"
            yield " [1]"

        health = self.client.get("/api/health").json()
        self.assertFalse(health["key_configured"])
        doc = self.upload("保修.txt", "极光相机的保修期限为 12 个月。")
        self.addCleanup(self.client.delete, f"/api/documents/{doc['id']}")
        body = {
            "question": "它的保修期限是多久？",
            "document_ids": [doc["id"]],
            "history": [{"role": "user", "content": "相机型号？"},
                        {"role": "assistant", "content": "极光相机"}],
        }
        with patch("app.main.generate", fake_generate):
            self.assertEqual(self.client.post("/api/chat", json=body).status_code, 401)
            self.assertFalse(calls)
            response = self.client.post("/api/chat", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("application/x-ndjson", response.headers["content-type"])
        self.assertNotIn("test-token", response.text)
        events = [json.loads(line) for line in response.iter_lines() if line]
        self.assertEqual([e["type"] for e in events], ["sources", "delta", "delta", "done"])
        self.assertEqual(events[0]["sources"][0]["document_id"], doc["id"])
        self.assertEqual("".join(e["text"] for e in events[1:3]), "12 个月 [1]")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["api_key"], "test-token")
        self.assertEqual(calls[0]["model"], health["model"])
        self.assertEqual(calls[0]["language"], "zh")
        self.assertEqual(calls[0]["history"], body["history"])
        self.assertEqual(calls[0]["sources"], events[0]["sources"])

    def test_bad_inputs(self):
        for name, content in [("file.csv", b"a"), ("empty.txt", b" "), ("bad.txt", b"a\0b"),
                              ("empty.md", b" "), ("bad.markdown", b"a\0b")]:
            with self.subTest(name=name):
                result = self.client.post("/api/documents", files={"file": (name, content)})
                self.assertIn(result.status_code, range(400, 500))
        for body in [{"question": ""}, {"question": "测试", "document_ids": ["bad-id"]}]:
            with self.subTest(body=body):
                result = self.client.post("/api/search", json=body)
                self.assertIn(result.status_code, range(400, 500))

    ui = {"X-BlueKatt-UI": "1"}

    def grant(self, scope="read"):
        res = self.client.post("/api/access-keys", json={"scope": scope, "name": "回归测试"}, headers=self.ui)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.headers["cache-control"], "no-store")
        meta = res.json()
        self.addCleanup(self.client.delete, "/api/access-keys/" + meta["id"], headers=self.ui)
        return meta["id"], {"Authorization": "Bearer " + meta["key"]}

    def mcp(self, auth, method, params=None):
        headers = {**auth, "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        response = self.client.post("/mcp", json=body, headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn(auth["Authorization"][7:], response.text)
        return response.json()["result"]

    def call_tool(self, auth, name, **arguments):
        result = self.mcp(auth, "tools/call", {"name": name, "arguments": arguments})
        self.assertFalse(result["isError"], result)
        self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])
        return result["structuredContent"]

    def test_mcp_authentication_and_revocation(self):
        key_id, auth = self.grant()
        # TestClient is signed in as an administrator. Its cookie cannot authorize MCP.
        for headers in ({}, self.headers, list(auth.items()) * 2):
            response = self.client.post("/mcp", content=b"invalid", headers=headers)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["www-authenticate"], "Bearer")
        self.assertEqual(self.client.get("/mcp").status_code, 401)
        for field, value in (("Origin", "https://example.org"), ("Host", "example.org")):
            response = self.client.post("/mcp", headers={**auth, field: value}, json={})
            self.assertIn(response.status_code, (403, 421))
        info = self.mcp(auth, "initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        })
        self.assertEqual(info["serverInfo"]["name"], "bluekatt-rag")
        self.assertEqual(info["serverInfo"]["title"], "BlueKatt-Rag")
        self.client.delete("/api/access-keys/" + key_id, headers=self.ui).raise_for_status()
        self.assertEqual(self.client.post("/mcp", headers=auth, json={}).status_code, 401)

    def test_mcp_tool_scopes_and_limits(self):
        for scope in ("write", "read", "chat"):
            _, auth = self.grant(scope)
            tools = self.mcp(auth, "tools/list")["tools"]
            readonly = {"list_libraries", "list_documents", "search", "read_document"}
            self.assertEqual({t["name"] for t in tools if t["annotations"]["readOnlyHint"]}, readonly)
            self.assertEqual({t["name"] for t in tools}, readonly | ({"add_note"} if scope == "write" else set()))
            invalid = [("search", {"query": "   "}), ("search", {"query": "a", "document_ids": []}),
                       ("list_libraries", {"offset": -1}), ("list_documents", {"limit": 51}),
                       ("read_document", {"document_id": "../config/access.sqlite3"}),
                       ("read_document", {"document_id": str(uuid4()), "limit": 12001}),
                       ("add_note", {"text": "x" * 4001 if scope == "write" else "拒绝写入"})]
            for name, args in invalid:
                with self.subTest(scope=scope, tool=name):
                    result = self.mcp(auth, "tools/call", {"name": name, "arguments": args})
                    self.assertTrue(result["isError"])
        self.assertEqual(self.client.get("/api/documents").json(), [])

    @patch("app.main.generate")
    def test_mcp_note_retrieval_and_pagination(self, generate):
        _, writer = self.grant("write")
        _, reader = self.grant()
        library = self.client.post("/api/libraries", json={"name": "MCP 测试"}).raise_for_status().json()
        lib = library["id"]
        self.addCleanup(self.client.delete, "/api/libraries/" + lib)
        libraries = self.call_tool(reader, "list_libraries", limit=1)
        self.assertEqual(libraries["next_offset"], 1)
        self.assertIn(lib, [item["id"] for item in self.call_tool(reader, "list_libraries", offset=1)["libraries"]])
        text = "# 🐈 蓝猫\n\n借阅期限为 **21 天**。"
        note = self.call_tool(writer, "add_note", library_id=lib, text=text)
        doc_id = note["document_id"]
        self.addCleanup(self.client.delete, "/api/documents/" + doc_id)
        self.assertFalse(note["duplicate"])
        duplicate = self.call_tool(writer, "add_note", library_id=lib, text=text)
        self.assertEqual(duplicate, {**note, "duplicate": True})
        docs = self.call_tool(reader, "list_documents", library_id=lib)
        self.assertEqual([d["id"] for d in docs["documents"]], [doc_id])
        args = {"query": "借阅期限", "document_ids": [doc_id]}
        self.assertTrue(self.mcp(reader, "tools/call", {"name": "search", "arguments": args})["isError"])
        hits = self.call_tool(reader, "search", library_id=lib, **args)["matches"]
        self.assertEqual(hits, [{"document_id": doc_id, "text": text, "filename": note["filename"], "chunk_index": 1}])
        first = self.call_tool(reader, "read_document", document_id=doc_id, limit=3)
        last = self.call_tool(reader, "read_document", document_id=doc_id, offset=first["next_offset"])
        self.assertEqual(first["text"] + last["text"], text)
        self.assertEqual(last["revision"], docs["documents"][0]["revision"])
        self.assertIsNone(last["next_offset"])
        for item in (last, docs["documents"][0]):
            self.assertTrue({"storage", "fingerprint", "raw_hash"}.isdisjoint(item))
        generate.assert_not_called()

    def test_versioned_authorization(self):
        self.assertEqual(self.client.get("/api/access-keys").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/libraries").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/libraries", headers=self.headers).status_code, 401)
        key_id, auth = self.grant()
        self.assertEqual(self.client.get("/api/v1/health",headers=auth).status_code,200)
        listing = self.client.get("/api/access-keys", headers=self.ui)
        self.assertNotIn(auth["Authorization"][7:], listing.text)
        self.assertNotIn("digest", listing.text)
        self.assertEqual(self.client.get("/api/v1/access-keys", headers=auth).status_code,404)
        self.assertEqual(self.client.post("/api/v1/search", json={"question":"测试"}, headers=auth).status_code,200)
        for path, data in (("libraries",{"name":"拒绝"}),("notes",{"text":"拒绝"}),("reindex",{}),
                           ("chat",{"question":"你好","provider":"ollama"})):
            self.assertEqual(self.client.post("/api/v1/"+path,json=data,headers=auth).status_code,403)
        self.assertEqual(self.client.post("/api/chat", json={"question":"不要泄露"},headers=auth).status_code,400)
        self.assertEqual(self.client.delete("/api/access-keys/"+key_id,headers=self.ui).status_code,204)
        self.assertEqual(self.client.get("/api/v1/health",headers=auth).status_code,401)
        schema=self.client.get("/openapi.json").json()
        self.assertTrue(all(p.startswith("/api/v1/") for p in schema["paths"]))
        self.assertTrue(all(op.get("security") for route in schema["paths"].values() for op in route.values()))

    def test_versioned_chat_and_crud(self):
        _, chat = self.grant("chat")
        _, writer = self.grant("write")
        base="/api/v1/"
        doc=self.client.post(base+"notes", json={"text":"猫的名字是芝麻。"}, headers=writer).raise_for_status().json()
        url=base+"documents/"+doc["id"]
        self.addCleanup(self.client.delete, url, headers=writer)
        entry=self.client.get(url,headers=chat).raise_for_status().json()
        self.assertIn("芝麻",entry["text"])
        self.assertEqual(self.client.delete(url,headers=chat).status_code,403)
        self.assertEqual(self.client.post(base+"notes",headers=chat,json={"text":"拒绝"}).status_code,403)
        query={"question":"猫的名字是什么？", "language":"en"}
        calls=[]
        async def fake(client, **kwargs):
            self.assertEqual(kwargs["language"], "en")
            calls.append(kwargs["api_key"])
            yield "芝"
            yield "麻 [1]"
        with patch("app.main.generate",fake):
            self.assertEqual(self.client.post(base+"chat",json=query,headers=chat).status_code,401)
            headers={**chat,"X-Model-Key":"model-test-only"}
            sync=self.client.post(base+"chat",json=query,headers=headers).raise_for_status()
            self.assertEqual(sync.json()["answer"],"芝麻 [1]")
            self.assertEqual(sync.json()["sources"][0]["document_id"],doc["id"])
            stream=self.client.post(base+"chat",json={**query,"stream":True},headers=headers).raise_for_status()
            self.assertEqual([json.loads(line)["type"] for line in stream.iter_lines()],
                             ["sources","delta","delta","done"])
            self.assertNotIn(chat["Authorization"][7:],stream.text)
            self.assertEqual(calls,["model-test-only","model-test-only"])
