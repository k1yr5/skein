"""MCP stdio round-trip tests using real subprocess pipes."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple

from tests.helpers import copy_sample, index_repo, project_env

from skein.mcp import TOOLS

EXPECTED_TOOLS = [
    "skein_find",
    "skein_callers",
    "skein_callees",
    "skein_impact",
    "skein_outline",
    "skein_path",
    "skein_stats",
]


class McpPipeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = copy_sample(Path(cls._tmp.name) / "sample")
        cls.result = index_repo(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _rpc(self, lines: List[str], cwd: Path | None = None, timeout: int = 60) -> Tuple[List[Any], subprocess.CompletedProcess]:
        payload = ("\n".join(lines) + "\n").encode("utf-8")
        proc = subprocess.run(
            [sys.executable, "-m", "skein", "mcp"],
            input=payload,
            cwd=str(cwd or self.root),
            env=project_env(),
            capture_output=True,
            timeout=timeout,
        )
        stdout_text = proc.stdout.decode("utf-8")
        responses = []
        for line in stdout_text.splitlines():
            if line.strip():
                responses.append(json.loads(line))
        return responses, proc

    def _call(self, request_id: int, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }

    def test_initialize_notifications_ping_and_tools_list(self):
        lines = [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "skein-tests", "version": "0.1"},
                    },
                }
            ),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": "ping-1", "method": "ping"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}),
        ]
        responses, proc = self._rpc(lines)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(len(responses), 3)  # the initialized notification gets no reply
        self.assertEqual([r["id"] for r in responses], [1, "ping-1", 3])
        self.assertTrue(all(r["jsonrpc"] == "2.0" for r in responses))
        init = responses[0]["result"]
        self.assertEqual(init["protocolVersion"], "2024-11-05")
        self.assertEqual(init["serverInfo"]["name"], "skein")
        self.assertEqual(init["serverInfo"]["version"], "0.1.0")
        self.assertIn("tools", init["capabilities"])
        self.assertFalse(init["capabilities"]["tools"]["listChanged"])
        self.assertIn("instructions", init)
        ping = responses[1]["result"]
        self.assertEqual(ping, {})
        tools = responses[2]["result"]["tools"]
        self.assertEqual([tool["name"] for tool in tools], EXPECTED_TOOLS)
        self.assertEqual([tool["name"] for tool in TOOLS], EXPECTED_TOOLS)
        for tool in tools:
            self.assertTrue(tool["description"])
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertIn("properties", tool["inputSchema"])
        schemas = {tool["name"]: tool["inputSchema"] for tool in tools}
        self.assertEqual(schemas["skein_find"]["required"], ["pattern"])
        self.assertEqual(schemas["skein_path"]["required"], ["from", "to"])
        self.assertEqual(schemas["skein_stats"]["properties"], {})
        # Unknown protocolVersion is echoed so clients can negotiate.
        init_other, _ = self._rpc(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 9,
                        "method": "initialize",
                        "params": {"protocolVersion": "2099-01-01"},
                    }
                )
            ]
        )
        self.assertEqual(init_other[0]["result"]["protocolVersion"], "2099-01-01")

    def test_tools_call_round_trip_for_all_seven_tools(self):
        lines = [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
                }
            ),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps(self._call(1, "skein_find", {"pattern": "normalize", "limit": 5})),
            json.dumps(self._call(2, "skein_callers", {"symbol": "py.util.normalize_sku"})),
            json.dumps(self._call(3, "skein_callees", {"symbol": "py.core.price_order"})),
            json.dumps(self._call(4, "skein_impact", {"symbol": "py.util.normalize_sku", "depth": 3})),
            json.dumps(self._call(5, "skein_outline", {"file": "py/core.py"})),
            json.dumps(self._call(6, "skein_path", {"from": "py.app.main", "to": "py.util.normalize_sku"})),
            json.dumps(self._call(7, "skein_stats", {})),
        ]
        responses, proc = self._rpc(lines)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(proc.stderr, b"")  # stdout/stderr stay clean for stdio transport
        self.assertEqual([r["id"] for r in responses], [0, 1, 2, 3, 4, 5, 6, 7])
        results = {r["id"]: r["result"] for r in responses[1:]}
        for rid, result in results.items():
            self.assertFalse(result["isError"], rid)
            self.assertEqual(len(result["content"]), 1, rid)
            self.assertEqual(result["content"][0]["type"], "text")
            self.assertTrue(result["content"][0]["text"].strip())
            self.assertIsInstance(result["structuredContent"], dict)

        find = results[1]
        data = find["structuredContent"]
        self.assertEqual(data["pattern"], "normalize")
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["results"][0]["qualified_name"], "py.util.normalize_sku")
        self.assertIn("normalize_sku", find["content"][0]["text"])
        self.assertIn("py/util.py:15", find["content"][0]["text"])

        callers = results[2]["structuredContent"]
        self.assertEqual(callers["count"], 1)
        self.assertEqual(callers["symbol"]["qualified_name"], "py.util.normalize_sku")
        entry = callers["callers"][0]
        self.assertEqual(entry["node"]["qualified_name"], "py.core.validate_order")
        self.assertEqual((entry["edge"]["kind"], entry["edge"]["file"], entry["edge"]["line"], entry["edge"]["resolution"]), ("calls", "py/core.py", 13, "exact"))
        self.assertIn("py.core.validate_order", results[2]["content"][0]["text"])
        self.assertIn("py/core.py:13", results[2]["content"][0]["text"])

        callees = results[3]["structuredContent"]
        self.assertEqual(callees["count"], 2)
        self.assertEqual({c["node"]["qualified_name"] for c in callees["callees"]}, {"py.core.validate_order", "py.models.Order.total"})
        self.assertIn("Order.total", results[3]["content"][0]["text"])

        impact = results[4]["structuredContent"]
        self.assertEqual(impact["count"], 4)
        self.assertEqual(impact["depth"], 3)
        self.assertEqual({i["node"]["qualified_name"] for i in impact["impacted"]}, {"py.core.validate_order", "py.core.price_order", "py.app.main", "py.reporting.build_report"})
        self.assertIn("d3", results[4]["content"][0]["text"])
        self.assertIn("py.app.main", results[4]["content"][0]["text"])
        self.assertIn("py/app.py:9", results[4]["content"][0]["text"])

        outline = results[5]["structuredContent"]
        self.assertEqual(outline["count"], 4)
        self.assertEqual(outline["file"]["path"], "py/core.py")
        self.assertIn("validate_order", [n["name"] for n in outline["nodes"]])
        self.assertIn("py.core.price_order", results[5]["content"][0]["text"])

        path = results[6]["structuredContent"]
        self.assertTrue(path["found"])
        self.assertEqual(path["hops"], 3)
        self.assertEqual(len(path["steps"]), 3)
        self.assertEqual(path["nodes"][-1]["qualified_name"], "py.util.normalize_sku")
        self.assertIn("3 hops", results[6]["content"][0]["text"])
        self.assertIn("py/core.py:23", results[6]["content"][0]["text"])

        stats = results[7]["structuredContent"]
        self.assertEqual(stats["files"], 17)
        self.assertEqual(stats["nodes"], 74)
        self.assertEqual(stats["edges"], 128)
        self.assertEqual(stats["edges_by_kind"]["calls"], 45)
        self.assertEqual(stats["edges_by_resolution"]["unresolved"], 16)
        self.assertIn("74 nodes", results[7]["content"][0]["text"])
        self.assertIn("128 edges", results[7]["content"][0]["text"])

    def test_tool_errors_are_reported_without_killing_the_server(self):
        lines = [
            json.dumps(self._call(1, "skein_unknown", {})),
            json.dumps(self._call(2, "skein_callers", {})),
            json.dumps(self._call(3, "skein_callers", {"symbol": "no_such_symbol"})),
            json.dumps(self._call(4, "skein_callers", {"symbol": "main"})),
            json.dumps(self._call(5, "skein_impact", {"symbol": "py.util.normalize_sku", "depth": 99})),
            json.dumps(self._call(6, "skein_callees", {"symbol": "py.core.price_order"})),
            json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}),
        ]
        responses, proc = self._rpc(lines)
        self.assertEqual(proc.returncode, 0)
        by_id = {r["id"]: r for r in responses}
        self.assertEqual(by_id[1]["error"]["code"], -32602)
        for rid in (2, 3, 4, 5):
            result = by_id[rid]["result"]
            self.assertTrue(result["isError"], rid)
            self.assertIn("Error:", result["content"][0]["text"])
            self.assertIn("error", result["structuredContent"])
        self.assertIn("No symbol", by_id[3]["result"]["content"][0]["text"])
        self.assertIn("ambiguous", by_id[4]["result"]["content"][0]["text"])
        self.assertIn("depth", by_id[5]["result"]["content"][0]["text"])
        # Server remains responsive after tool errors.
        self.assertFalse(by_id[6]["result"]["isError"])
        self.assertEqual(by_id[7]["result"], {})

    def test_jsonrpc_errors_batches_and_notifications(self):
        lines = [
            "{not valid json",
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "does/not/exist"}),
            json.dumps({"jsonrpc": "2.0", "id": 2}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/unknown"}),
            "",
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}),
            json.dumps([{"jsonrpc": "2.0", "id": 4, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 5, "method": "tools/list"}]),
            json.dumps([]),
            json.dumps("not-an-object"),
        ]
        responses, proc = self._rpc(lines)
        self.assertEqual(proc.returncode, 0)
        # parse error, unknown method, invalid request, ping, batch, empty batch, scalar invalid request
        self.assertEqual(len(responses), 7)
        self.assertEqual(responses[0]["error"]["code"], -32700)
        self.assertIsNone(responses[0]["id"])
        self.assertEqual(responses[1]["error"]["code"], -32601)
        self.assertEqual(responses[2]["error"]["code"], -32600)
        self.assertEqual(responses[3], {"jsonrpc": "2.0", "id": 3, "result": {}})
        batch = responses[4]
        self.assertIsInstance(batch, list)
        self.assertEqual(len(batch), 2)
        self.assertEqual([item["id"] for item in batch], [4, 5])
        self.assertEqual(len(batch[1]["result"]["tools"]), 7)
        self.assertEqual(responses[5]["error"]["code"], -32600)
        self.assertEqual(responses[6]["error"]["code"], -32600)

    def test_missing_database_returns_tool_error_but_server_stays_alive(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            lines = [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}),
                json.dumps(self._call(2, "skein_stats", {})),
                json.dumps(self._call(3, "skein_find", {"pattern": "x"})),
                json.dumps({"jsonrpc": "2.0", "id": 4, "method": "ping"}),
            ]
            responses, proc = self._rpc(lines, cwd=cwd)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(len(responses), 4)
            self.assertIn("protocolVersion", responses[0]["result"])
            for rid in (2, 3):
                result = responses[1 if rid == 2 else 2]["result"]
                self.assertTrue(result["isError"])
                self.assertIn("No skein index found", result["content"][0]["text"])
            self.assertEqual(responses[3]["result"], {})

    def test_custom_db_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            db_path = self.root / ".skein" / "graph.db"
            lines = [json.dumps(self._call(1, "skein_stats", {}))]
            payload = ("\n".join(lines) + "\n").encode("utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "skein", "--db", str(db_path), "mcp"],
                input=payload,
                cwd=str(cwd),
                env=project_env(),
                capture_output=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
            responses = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
            stats = responses[0]["result"]
            self.assertFalse(stats["isError"])
            self.assertEqual(stats["structuredContent"]["nodes"], 74)


if __name__ == "__main__":
    unittest.main()
