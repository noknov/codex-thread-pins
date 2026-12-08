import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / "plugins" / "thread-pins" / "server.py"
THREAD_A = "11111111-1111-4111-8111-111111111111"
THREAD_B = "22222222-2222-4222-8222-222222222222"
PIN = {
    "title": "Queue latency",
    "conclusion": "The connection pool looks saturated.",
    "source_excerpt": "The connection pool looks saturated.",
}


class Client:
    def __init__(self, database):
        self.process = subprocess.Popen(
            [sys.executable, str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", env={**os.environ, "THREAD_PINS_DB": str(database)},
        )
        self.request_id = 0

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        finally:
            self.process.stdout.close()

    def send(self, message):
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.process.stdin.flush()

    def rpc(self, method, params=None):
        self.request_id += 1
        self.send({"id": self.request_id, "method": method, "params": params or {}})
        response = json.loads(self.process.stdout.readline())
        assert response["id"] == self.request_id
        return response["result"]

    def call(self, name, arguments=None, thread=THREAD_A):
        return self.rpc("tools/call", {
            "name": name, "arguments": arguments or {}, "_meta": {"threadId": thread},
        })


class McpTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "pins.sqlite3"
        self.client = self.new_client()

    def new_client(self):
        client = Client(self.database)
        self.addCleanup(client.close)
        version = client.rpc("initialize", {"protocolVersion": "2025-11-25"})
        self.assertEqual(version["protocolVersion"], "2025-11-25")
        client.send({"method": "notifications/initialized"})
        return client

    def test_lists_tools_and_panel(self):
        tools = self.client.rpc("tools/list")["tools"]
        self.assertEqual({tool["name"] for tool in tools}, {"create_pin", "update_pin", "list_pins"})
        descriptor = next(tool for tool in tools if tool["name"] == "list_pins")
        self.assertEqual(descriptor["_meta"]["openai/ui"]["entrypoints"], [{"type": "thread"}])
        uri = descriptor["_meta"]["ui"]["resourceUri"]
        resource = self.client.rpc("resources/read", {"uri": uri})["contents"][0]
        self.assertEqual(resource["mimeType"], "text/html;profile=mcp-app")
        self.assertIn("Thread Pins", resource["text"])

    def test_revision_and_source_survive_a_new_process(self):
        pin = self.client.call("create_pin", PIN)["structuredContent"]["pin"]
        args = {
            "pin_id": pin["id"], "expected_revision": 1, "conclusion": "The retry loop is the bottleneck.",
            "change_note": "Traces ruled out the connection pool.",
        }
        updated = self.client.call("update_pin", args)["structuredContent"]
        self.assertTrue(updated["updated"])
        self.assertEqual(updated["pin"]["revision"], 2)
        self.assertEqual(updated["pin"]["source_excerpt"], PIN["source_excerpt"])

        resumed = self.new_client().call("list_pins", {"pin_id": pin["id"]})["structuredContent"]
        self.assertEqual(resumed["pin"]["conclusion"], args["conclusion"])
        self.assertEqual(resumed["source_url"], f"codex://threads/{THREAD_A}")
        self.assertEqual([entry["revision"] for entry in resumed["revisions"]], [2, 1])
        self.assertEqual(resumed["revisions"][1]["conclusion"], PIN["conclusion"])

    def test_scope_and_missing_context(self):
        pin = self.client.call("create_pin", PIN)["structuredContent"]["pin"]
        self.assertEqual(
            self.client.call("list_pins", thread=THREAD_B)["structuredContent"]["pins"], []
        )
        self.assertTrue(self.client.call("list_pins", {"pin_id": pin["id"]}, thread=THREAD_B)["isError"])
        self.assertTrue(self.client.call("list_pins", {"thread_id": THREAD_B})["isError"])
        self.assertTrue(self.client.call("list_pins", thread=None)["isError"])
        fallback = self.client.call("list_pins", {"thread_id": THREAD_A}, thread=None)
        self.assertEqual(fallback["structuredContent"]["pins"][0]["id"], pin["id"])

    def test_create_retries_and_list_pagination(self):
        first = self.client.call("create_pin", PIN)["structuredContent"]
        retry = self.client.call("create_pin", PIN)["structuredContent"]
        self.assertFalse(retry["created"])
        self.assertEqual(first["pin"]["id"], retry["pin"]["id"])
        self.client.call("create_pin", {**PIN, "title": "Second finding"})
        page = self.client.call("list_pins", {"limit": 1})["structuredContent"]
        next_page = self.client.call(
            "list_pins", {"limit": 1, "offset": page["next_offset"]}
        )["structuredContent"]
        self.assertNotEqual(page["pins"][0]["id"], next_page["pins"][0]["id"])
        self.assertIsNone(next_page["next_offset"])

    def test_concurrent_updates_reject_a_stale_revision(self):
        pin = self.client.call("create_pin", PIN)["structuredContent"]["pin"]
        second = self.new_client()
        args = {"pin_id": pin["id"], "expected_revision": 1, "change_note": "New evidence."}
        with concurrent.futures.ThreadPoolExecutor() as pool:
            updates = [
                pool.submit(client.call, "update_pin", {**args, "conclusion": value})
                for client, value in [(self.client, "New conclusion A"), (second, "New conclusion B")]
            ]
            results = [future.result() for future in updates]
        self.assertEqual(sum(result.get("isError", False) for result in results), 1)
        conflict = next(result for result in results if result.get("isError"))
        self.assertIn("Revision conflict", conflict["content"][0]["text"])
        data = self.client.call("list_pins", {"pin_id": pin["id"]})["structuredContent"]
        self.assertEqual([entry["revision"] for entry in data["revisions"]], [2, 1])

    def test_malformed_arguments_are_rejected(self):
        self.assertTrue(self.client.call("list_pins", {"limit": True})["isError"])
        self.assertTrue(self.client.call("create_pin", {**PIN, "title": "  "})["isError"])
        self.assertTrue(self.client.call("create_pin", {**PIN, "unexpected": True})["isError"])


if __name__ == "__main__":
    unittest.main()
