"""Phase 1-3 regression checks using only deterministic synthetic inputs."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mcp"))
from scripts.seed_data import generate
from data_tools import DirectFileReader, ToolGateway, make_server
from agent.context import summarize_logs


class Phase23Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_seeded_output_is_byte_deterministic(self):
        for scenario in ("S1", "S2", "S3", "S4"):
            a = generate(scenario, seed=77, out=self.base / (scenario + "a"))
            b = generate(scenario, seed=77, out=self.base / (scenario + "b"))
            for name in ("logs.jsonl", "metrics.json", "deploys.json", "alert.json"):
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), scenario + "/" + name)

    def test_scenario_ids_are_seeded_independently_and_logs_are_sorted(self):
        trace_sets = {}
        for scenario in ("S1", "S2", "S3", "S4"):
            folder = generate(scenario, seed=42, out=self.base / scenario)
            with (folder / "logs.jsonl").open(encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
            timestamps = [row["timestamp"] for row in rows]
            self.assertEqual(timestamps, sorted(timestamps))
            self.assertGreater(len({stamp.split(".")[1].split("+")[0] for stamp in timestamps[:100]}), 50)
            trace_sets[scenario] = {row["trace_id"] for row in rows[:100]}
            self.assertEqual(len(trace_sets[scenario]), 100)
        self.assertTrue(trace_sets["S1"].isdisjoint(trace_sets["S2"]))
        with (self.base / "S2" / "logs.jsonl").open(encoding="utf-8") as f:
            s2 = [json.loads(line) for line in f]
        self.assertRegex(next(row["message"] for row in s2 if "pool exhausted" in row["message"]),
                         r"in_use=100 limit=100 waiting=\d+")

    def test_mcp_unavailable_falls_back_and_marks_degraded(self):
        generate("S1", out=ROOT / "data" / "generated" / "S1")
        gateway = ToolGateway(mcp_call=lambda *a, **k: (_ for _ in ()).throw(ConnectionError("server offline")))
        answer = gateway.call("search_logs", scenario="S1", service="checkout", limit=2)
        self.assertTrue(gateway.degraded_data_source)
        self.assertEqual(answer["count"], 2)
        self.assertIn("log_id", answer["logs"][0])

    def test_official_mcp_servers_construct(self):
        for domain, expected in (("logs", {"search_logs", "get_log_window"}),
                                 ("metrics", {"get_metric"}),
                                 ("deploys", {"list_deploys", "get_deploy_diff"})):
            server = make_server(domain)
            self.assertEqual(set(server._tool_manager._tools), expected)


    def test_50k_lines_reduced_and_root_cause_kept_for_s1_to_s3(self):
        for scenario in ("S1", "S2", "S3"):
            folder = generate(scenario, count=50_000, seed=9, out=self.base / scenario)
            with (folder / "logs.jsonl").open(encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
            summary = summarize_logs(rows, top_k=5, input_budget=1500, output_budget=400)
            self.assertEqual(summary.total_lines, 50_000)
            self.assertLessEqual(len(summary.clusters), 5)
            self.assertLessEqual(summary.output_tokens_estimate, 400)
            text = " ".join(c.template.lower() for c in summary.clusters)
            expected = {"S1": "database connection failed", "S2": "pool exhausted", "S3": "memory elevated"}[scenario]
            self.assertIn(expected, text)

    def test_rare_root_cause_at_1_5_percent_survives_top_five_of_50k(self):
        from datetime import datetime, timedelta, timezone
        rows = []
        start = datetime(2026, 1, 15, 11, tzinfo=timezone.utc)
        noise = ["health check completed", "deprecated field ignored", "cache refresh completed",
                 "routine request completed", "INFO exporter heartbeat", "ERROR harmless poll failed"]
        for i in range(50_000):
            message = "database connection failed: host=db-741.internal" if i < 750 else noise[i % len(noise)]
            rows.append({"timestamp": (start + timedelta(seconds=i)).isoformat(),
                         "service": "checkout", "level": "ERROR" if "failed" in message else "INFO",
                         "message": message})
        summary = summarize_logs(rows, top_k=5, input_budget=1500, output_budget=400)
        self.assertEqual(summary.total_lines, 50_000)
        self.assertIn("database connection failed", " ".join(c.template for c in summary.clusters))

    def test_s4_loud_harmless_error_and_real_cause_survive_top_five(self):
        folder = generate("S4", count=10_000, seed=42, out=self.base / "S4")
        with (folder / "logs.jsonl").open(encoding="utf-8") as f:
            rows = [json.loads(line) for line in f]
        summary = summarize_logs(rows, top_k=5)
        self.assertTrue(any("database connection failed" in c.template for c in summary.clusters))
        self.assertTrue(any("harmless cache refresh" in c.template for c in summary.clusters))
        harmless_ids = {r["message"].split("key=")[1].split(";")[0] for r in rows if "harmless cache refresh" in r["message"]}
        real_ids = {r["message"].split("db-")[1].split(".")[0] for r in rows if "database connection failed" in r["message"]}
        self.assertGreater(len(harmless_ids), 100)
        self.assertGreater(len(real_ids), 100)
        self.assertGreater(sum("harmless cache refresh" in r["message"] for r in rows), sum("database connection failed" in r["message"] for r in rows))


if __name__ == "__main__":
    unittest.main(verbosity=2)

