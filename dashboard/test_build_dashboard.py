import copy
import unittest

from build_dashboard import COMMON_PARAMS, HANDSHAKE_PARAMS, TESTS, add_events, build

HISTORY = [
    {"sha": sha, "date": "2026-12-20", "subject": f"change {sha}"} for sha in "abc"
]


def report(commit, results, run=1, msquic="1111"):
    """A short-RTT report. Results are (client, server, Gbit/s or None if failed)."""
    versions = {
        "quic-go": {"commit": commit, "go_version": "go1.27.5"},
        "msquic": {"commit": msquic},
    }
    return {
        "run": {"id": run},
        "nodes": {
            "server": {"region": "centralus", "machine_type": "Standard_D8ps_v7"},
            "client": {"region": "northcentralus", "machine_type": "Standard_D8ps_v7"},
        },
        "results": [
            {
                "test": "throughput",
                "client_implementation": client,
                "server_implementation": server,
                "started_at": f"2026-12-20T03:0{i}:00+00:00",
                "status": "failed" if rate is None else "success",
                "qlog": False,
                "parameters": {"download_bytes": 3_000_000_000, **COMMON_PARAMS},
                "build_info": {
                    "server": {"implementations": copy.deepcopy(versions)},
                    "client": {"implementations": copy.deepcopy(versions)},
                },
                "measurements": rate and {"bits_per_second": rate * 1e9},
            }
            for i, (client, server, rate) in enumerate(results)
        ],
    }


def handshake_report(commit, tested_side, handshakes_per_second, run):
    r = report(commit, [("quic-go", "quic-go", 1.0)], run=run)
    for role, node in r["nodes"].items():
        node["region"] = "eastus2" if tested_side == "client" else "southcentralus"
        node["machine_type"] = f"Standard_D{2 if role == tested_side else 8}ps_v7"
    r["results"][0].update(
        test="handshake",
        parameters=HANDSHAKE_PARAMS,
        measurements={"handshakes_per_second": handshakes_per_second},
    )
    return r


class BuildTest(unittest.TestCase):
    def test_points(self):
        tests, skipped = build(
            [
                report("c", [("quic-go", "msquic", 1.23456)], run=1),
                report("a", [("quic-go", "quic-go", 1.1)], run=2),
                report(
                    "a",
                    [("quic-go", "quic-go", None), ("quic-go", "quic-go", 1.2)],
                    run=3,
                    msquic="2222",
                ),
                handshake_report("b", "client", 955.25, run=4),
                handshake_report("b", "server", 1800.0, run=5),
            ],
            HISTORY,
        )
        self.assertFalse(skipped)
        self.assertEqual(
            tests["tput-short"],
            [
                {
                    **HISTORY[0],
                    "measured": "2026-12-20 03:01 UTC",
                    "go": "go1.27.5",
                    "msquic": "2222",
                    "results": {
                        "quic-go<-quic-go": {"values": [1.1, 1.2], "failed": 1}
                    },
                },
                {
                    **HISTORY[2],
                    "measured": "2026-12-20 03:00 UTC",
                    "go": "go1.27.5",
                    "msquic": "1111",
                    "results": {"quic-go<-msquic": {"values": [1.235], "failed": 0}},
                },
            ],
        )
        self.assertEqual(tests["tput-long"], [])
        self.assertEqual(
            tests["hs-client"][0]["results"],
            {"quic-go<-quic-go": {"values": [955.2], "failed": 0}},
        )
        self.assertEqual(
            tests["hs-server"][0]["results"],
            {"quic-go<-quic-go": {"values": [1800.0], "failed": 0}},
        )

    def test_skipped_results(self):
        pairing = [("quic-go", "quic-go", 1.0)]
        region = report("a", pairing, run=1)
        region["nodes"]["client"]["region"] = "westus3"
        machine = report("a", pairing, run=2)
        machine["nodes"]["server"]["machine_type"] = "Standard_D2ps_v6"
        download = report("a", pairing, run=3)
        download["results"][0]["parameters"]["download_bytes"] = 1_000_000_000
        tls = report("a", pairing, run=8)
        del tls["results"][0]["parameters"]["key_exchange"]
        qlog = report("a", pairing, run=4)
        qlog["results"][0]["qlog"] = True
        unreachable = report("a", [("quic-go", "quic-go", None)], run=5)
        unreachable["results"][0]["build_info"] = {}
        images = report("a", pairing, run=6)
        build_info = images["results"][0]["build_info"]
        build_info["client"]["implementations"]["msquic"]["commit"] = "2222"
        branch = report("not on master", pairing, run=7)
        tests, skipped = build(
            [region, machine, download, tls, qlog, unreachable, images, branch], HISTORY
        )
        self.assertEqual(tests, {name: [] for name in TESTS})
        self.assertEqual(
            skipped,
            {
                "other machines, regions or parameters": 4,
                "qlogs captured": 1,
                "failed before the benchmark started": 1,
                "different images on the two nodes": 1,
                "quic-go commit not on master": 1,
            },
        )

    def test_rerun(self):
        results = [("quic-go", "quic-go", 1.0), ("msquic", "msquic", None)]
        first = report("a", results)
        second = copy.deepcopy(first)
        second["results"][1]["started_at"] = "2026-12-20T04:00:00+00:00"
        second["results"][1]["status"] = "success"
        second["results"][1]["measurements"] = {"bits_per_second": 4e9}
        tests, skipped = build([first, second], HISTORY)
        self.assertEqual(skipped, {"repeated in a rerun's report": 1})
        self.assertEqual(
            tests["tput-short"][0]["results"],
            {
                "quic-go<-quic-go": {"values": [1.0], "failed": 0},
                "msquic<-msquic": {"values": [4.0], "failed": 1},
            },
        )

    def test_events(self):
        history = [
            {"sha": "a", "tag": "v0.1.0", "subject": "change a (#1)"},
            {"sha": "b", "tag": "v0.2.0", "subject": "change b (#2)"},
            {"sha": "c", "tag": "", "subject": "change c (#3)"},
            {"sha": "d", "tag": "", "subject": "change d (#4)"},
        ]
        points = [  # b wasn't measured
            {"sha": "a", "go": "go1.1"},
            {"sha": "c", "go": "go1.1"},
            {"sha": "d", "go": "go1.2"},
        ]
        add_events(points, history, {"1": "smaller packets", "3": "larger queue"})
        self.assertEqual(
            [point["events"] for point in points],
            [
                [],  # there's no earlier point to compare it with
                [
                    {"kind": "release", "name": "v0.2.0"},
                    {"kind": "pull-request", "name": "larger queue", "pr": "3"},
                ],
                [{"kind": "go-version", "name": "go1.2"}],
            ],
        )


if __name__ == "__main__":
    unittest.main()
