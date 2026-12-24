import copy
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from build_dashboard import build, git, read_history, read_reports

NOW = datetime(2026, 12, 22, 5, 0, tzinfo=timezone.utc)
SHORT = ("centralus", "northcentralus", "Standard_D8ps_v6")
HANDSHAKE = ("westus2", "westus2", "Standard_D2ps_v6")


class BuildDashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Keep the user's git configuration out of the test, and the test out of the
        # user's repository: git sets GIT_DIR for hooks and rebase --exec.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for role in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{role}_NAME": "t", f"GIT_{role}_EMAIL": "t@example.com"}
        environ = patch.dict(os.environ, env, clear=True)
        environ.start()
        cls.addClassCleanup(environ.stop)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.repo = tmp.name
        git(cls.repo, "init", "--quiet", "--initial-branch=master")
        cls.commits = [cls.commit(n) for n in range(6)]
        git(cls.repo, "switch", "--quiet", "--create=side", cls.commits[4])
        cls.side = cls.commit(9)
        git(cls.repo, "tag", "v0.1.0", cls.commits[0])
        git(cls.repo, "tag", "--annotate", "--message=v0.2.0", "v0.2.0", cls.commits[2])
        git(cls.repo, "tag", "v0.3.0", cls.commits[3])
        git(cls.repo, "tag", "v0.4.0-rc.1", cls.commits[4])
        cls.hist, cls.tags = read_history(cls.repo, "master")

    @classmethod
    def commit(cls, n):
        date = f"2026-12-{n + 1:02}T12:00:00Z"
        with patch.dict(os.environ, GIT_COMMITTER_DATE=date):
            git(cls.repo, "commit", "--quiet", "--allow-empty", f"--message=change {n}")
        return git(cls.repo, "rev-parse", "HEAD").strip()

    def report(self, sha, results, setup=SHORT, run=1, day=20, msquic="a" * 40):
        """A report with results given as (client, server, rate or None if failed)."""
        server_region, client_region, machine = setup
        test = "handshake" if setup == HANDSHAKE else "throughput"
        implementations = {
            "quic-go": {"commit": sha, "go_version": "go1.27.5", "perf_commit": "c"},
            "msquic": {"commit": msquic, "cxx_version": "13.3.0"},
        }
        report = {
            "schema_version": 1,
            "test": test,
            "recorded_at": f"2026-12-{day}T03:12:34.567890+00:00",
            "run": {"id": run, "attempt": 1, "url": ""},
            "nodes": {
                "server": {"region": server_region, "machine_type": machine},
                "client": {"region": client_region, "machine_type": machine},
            },
            "results": [],
        }
        for i, (client, server, rate) in enumerate(results):
            result = {
                "test": test,
                "client_implementation": client,
                "server_implementation": server,
                "started_at": f"2026-12-{day}T03:0{i}:00+00:00",
                "status": "failed" if rate is None else "success",
                "qlog": False,
                "parameters": {"download_bytes": 3_000_000_000},
                "build_info": {
                    role: {"implementations": copy.deepcopy(implementations)}
                    for role in ("server", "client")
                },
            }
            if test == "handshake":
                result["parameters"] = {"concurrency": 32, "duration_seconds": 12}
            if rate is not None:
                key = "handshakes_per_second"
                if test == "throughput":
                    key, rate = "bits_per_second", round(rate * 1e9)
                result["measurements"] = {key: rate}
            report["results"].append(result)
        return report

    def build(self, *reports):
        return build(reports, self.hist, self.tags, NOW)

    def test_points(self):
        data, skipped = self.build(
            self.report(
                self.commits[4],
                [("quic-go", "msquic", 1.5), ("quic-go", "quic-go", 1.23456)],
                run=1,
                msquic="b" * 40,
            ),
            # an older commit, measured twice, the second time with another MsQuic
            self.report(self.commits[1], [("quic-go", "quic-go", 1.1)], run=2, day=18),
            self.report(
                self.commits[1],
                [("quic-go", "quic-go", None), ("quic-go", "quic-go", 1.2)],
                run=3,
                day=21,
                msquic="b" * 40,
            ),
            self.report(
                self.commits[3],
                [("msquic", "quic-go", 955.25), ("quic-go", "quic-go", None)],
                HANDSHAKE,
                run=4,
            ),
        )
        self.assertFalse(skipped)
        self.assertEqual(data["built"], "2026-12-22T05:00Z")
        self.assertEqual(
            data["master"],
            {"sha": self.commits[5], "date": "2026-12-06", "unmeasured": 1},
        )
        self.assertEqual(
            [(c["sha"], c["subject"], c["date"], c["since"]) for c in data["commits"]],
            [
                (self.commits[1], "change 1", "2026-12-02", None),
                (self.commits[3], "change 3", "2026-12-04", 2),
                (self.commits[4], "change 4", "2026-12-05", 1),
            ],
        )
        self.assertEqual(
            [c["tag"] for c in data["commits"]], [None, "v0.2.0, v0.3.0", None]
        )
        env = {"machine": "Standard_D8ps_v6", "go": "1.27.5", "msquic": "bbbbbbb"}
        self.assertEqual(
            data["tests"]["tput-short"],
            {
                "regions": {"server": "centralus", "client": "northcentralus"},
                "params": {"download_bytes": 3_000_000_000},
                "runs": [
                    {"at": "2026-12-21T03:12Z", "env": env},
                    None,
                    {"at": "2026-12-20T03:12Z", "env": env},
                ],
                "series": {
                    "quic-go<-msquic": [None, None, {"v": [1.5]}],
                    "quic-go<-quic-go": [
                        {"v": [1.1, 1.2], "failed": 1},
                        None,
                        {"v": [1.235]},
                    ],
                },
            },
        )
        self.assertEqual(
            data["tests"]["hs"]["series"],
            {
                "msquic<-quic-go": [None, {"v": [955.2]}, None],
                "quic-go<-quic-go": [None, {"v": [], "failed": 1}, None],
            },
        )
        self.assertNotIn("tput-long", data["tests"])

    def test_skipped_results(self):
        pairing = [("quic-go", "quic-go", 1.0)]
        master = self.commits[0]
        other_setups = []
        for role in ("server", "client"):
            for key in ("region", "machine_type"):
                report = self.report(master, pairing)
                report["nodes"][role][key] = "other"
                other_setups.append(report)
        smaller = self.report(master, pairing)
        smaller["results"][0]["parameters"]["download_bytes"] = 1_000_000_000
        qlog = self.report(master, pairing, run=2)
        qlog["results"][0]["qlog"] = True
        unreachable = self.report(master, [("quic-go", "quic-go", None)], run=3)
        unreachable["results"][0]["build_info"] = {}
        mixed = self.report(master, pairing, run=4)
        images = mixed["results"][0]["build_info"]
        images["client"]["implementations"]["msquic"]["commit"] = "c" * 40
        branch = self.report(self.side, pairing, run=5)
        data, skipped = self.build(
            *other_setups, smaller, qlog, unreachable, mixed, branch
        )
        self.assertEqual(
            skipped,
            {
                "other machines, regions or parameters": 5,
                "qlogs captured": 1,
                "failed before the benchmark started": 1,
                "different images on the two nodes": 1,
                "quic-go commit not on master": 1,
            },
        )
        self.assertEqual(data["commits"], [])
        self.assertEqual(data["tests"], {})
        self.assertEqual(data["master"]["unmeasured"], 6)

    def test_rerun(self):
        first = self.report(
            self.commits[0], [("quic-go", "quic-go", 1.0), ("msquic", "msquic", None)]
        )
        second = copy.deepcopy(first)
        second["run"]["attempt"] = 2
        second["results"][1] = self.report(
            self.commits[0], [("msquic", "msquic", 4.0)], day=21
        )["results"][0]
        data, skipped = self.build(first, second)
        self.assertEqual(skipped, {"repeated in a rerun's report": 1})
        self.assertEqual(
            data["tests"]["tput-short"]["series"],
            {
                "msquic<-msquic": [{"v": [4.0], "failed": 1}],
                "quic-go<-quic-go": [{"v": [1.0]}],
            },
        )

    def test_read_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SystemExit, "no reports"):
                list(read_reports(tmp))
            path = Path(tmp) / "2026" / "12" / "report.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"schema_version": 1}))
            self.assertEqual(list(read_reports(tmp)), [{"schema_version": 1}])
            path.write_text(json.dumps({"schema_version": 2}))
            with self.assertRaisesRegex(SystemExit, "report.json"):
                list(read_reports(tmp))


if __name__ == "__main__":
    unittest.main()
