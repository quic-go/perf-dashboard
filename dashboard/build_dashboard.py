"""Writes the dashboard's data.json from the reports in quic-go/perf-measurements."""

import argparse
import json
import subprocess
from collections import Counter
from datetime import datetime, timezone
from itertools import pairwise
from pathlib import Path

DATA_JSON = Path(__file__).parent / "site" / "data.json"
PULL_REQUESTS_JSON = Path(__file__).parent / "pull-requests.json"
TIME_FORMAT = "%Y-%m-%d %H:%M UTC"

# What the dashboard shows. Results from other machines or regions, or with other
# parameters, are skipped. site/index.html describes these setups, too.
COMMON_PARAMS = {
    "key_exchange": "X25519MLKEM768",
    "cipher_suite": "TLS_AES_128_GCM_SHA256",
    "network": "private",
}
HANDSHAKE_PARAMS = {
    "concurrency": 32,
    "duration_seconds": 12,
    "certificate": "ECDSA P-384",
    **COMMON_PARAMS,
}
TESTS = {
    "tput-short": {
        "test": "throughput",
        "regions": {"server": "centralus", "client": "northcentralus"},
        "machines": {"server": "Standard_D8ps_v7", "client": "Standard_D8ps_v7"},
        "params": {"download_bytes": 3_000_000_000, **COMMON_PARAMS},
    },
    "tput-long": {
        "test": "throughput",
        "regions": {"server": "westus2", "client": "northcentralus"},
        "machines": {"server": "Standard_D8ps_v7", "client": "Standard_D8ps_v7"},
        "params": {"download_bytes": 3_000_000_000, **COMMON_PARAMS},
    },
    "hs-client": {
        "test": "handshake",
        "regions": {"server": "eastus2", "client": "eastus2"},
        "machines": {"server": "Standard_D8ps_v7", "client": "Standard_D2ps_v7"},
        "params": HANDSHAKE_PARAMS,
    },
    "hs-server": {
        "test": "handshake",
        "regions": {"server": "southcentralus", "client": "southcentralus"},
        "machines": {"server": "Standard_D2ps_v7", "client": "Standard_D8ps_v7"},
        "params": HANDSHAKE_PARAMS,
    },
}


def read_reports(measurements):
    for path in sorted(Path(measurements).rglob("*.json")):
        report = json.loads(path.read_text())
        if report.get("schema_version") != 1:
            raise SystemExit(f"{path}: not a schema version 1 report")
        yield report


def read_history(quic_go):
    """The commits on quic-go's master branch with their release tags, oldest first."""
    log = subprocess.run(
        ["git", "-C", quic_go, "log", "--first-parent", "--reverse"]
        + ["--decorate-refs=refs/tags/v*"]
        + ["--format=%H %cs %(decorate:prefix=,suffix=,tag=) %s", "origin/master"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    history = []
    for line in log.splitlines():
        sha, date, tag, subject = line.split(" ", 3)
        history.append({"sha": sha, "date": date, "tag": tag, "subject": subject})
    return history


def find_test(nodes, result):
    for name, test in TESTS.items():
        if (
            result["test"] == test["test"]
            and result["parameters"] == test["params"]
            and all(
                nodes[role]["region"] == region
                and nodes[role]["machine_type"] == test["machines"][role]
                for role, region in test["regions"].items()
            )
        ):
            return name
    return None


def rate(result):
    """Gbit/s or handshakes/s, with four significant digits."""
    measurements = result["measurements"]
    if result["test"] == "throughput":
        value = measurements["bits_per_second"] / 1e9
    else:
        value = measurements["handshakes_per_second"]
    return float(f"{value:.4g}")


def build(reports, history):
    """Each test's points, oldest commit first, and the skipped results by reason."""
    position = {commit["sha"]: i for i, commit in enumerate(history)}
    points = {name: {} for name in TESTS}  # test -> position in the history -> point
    skipped = Counter()
    seen = set()
    for report in reports:
        for result in report["results"]:
            client = result["client_implementation"]
            server = result["server_implementation"]
            test = find_test(report["nodes"], result)
            # A rerun's report repeats the results of the jobs that weren't rerun.
            key = (report["run"]["id"], client, server, result["started_at"])
            repeated = key in seen
            seen.add(key)
            server_versions, client_versions = (
                result["build_info"].get(role, {}).get("implementations")
                for role in ("server", "client")
            )
            if test is None:
                skipped["other machines, regions or parameters"] += 1
            elif repeated:
                skipped["repeated in a rerun's report"] += 1
            elif result.get("qlog"):
                skipped["qlogs captured"] += 1
            elif server_versions is None or client_versions is None:
                skipped["failed before the benchmark started"] += 1
            elif server_versions != client_versions:
                skipped["different images on the two nodes"] += 1
            elif server_versions["quic-go"]["commit"] not in position:
                skipped["quic-go commit not on master"] += 1
            else:
                i = position[server_versions["quic-go"]["commit"]]
                point = points[test].setdefault(i, {**history[i], "results": {}})
                # If a commit was measured more than once, these are from the last run.
                started_at = datetime.fromisoformat(result["started_at"])
                point["measured"] = started_at.strftime(TIME_FORMAT)
                point["go"] = server_versions["quic-go"]["go_version"]
                point["msquic"] = server_versions["msquic"]["commit"]
                pairing = point["results"].setdefault(
                    f"{client}<-{server}", {"values": [], "failed": 0}
                )
                if result["status"] == "success":
                    pairing["values"].append(rate(result))
                else:
                    pairing["failed"] += 1
    tests = {
        name: [by_position[i] for i in sorted(by_position)]
        for name, by_position in points.items()
    }
    return tests, skipped


def add_events(points, history, pull_requests):
    """Adds the events to mark in the charts: what's new since the previous point."""
    position = {commit["sha"]: i for i, commit in enumerate(history)}
    for point in points:
        point["events"] = []
    for previous, point in pairwise(points):
        events = point["events"]
        if point["go"] != previous["go"]:
            events.append({"kind": "go-version", "name": point["go"]})
        start = position[previous["sha"]] + 1
        end = position[point["sha"]] + 1
        for commit in history[start:end]:
            if commit["tag"]:
                events.append({"kind": "release", "name": commit["tag"]})
            for number, name in pull_requests.items():
                if commit["subject"].endswith(f"(#{number})"):
                    events.append({"kind": "pull-request", "name": name, "pr": number})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("measurements", help="a clone of quic-go/perf-measurements")
    parser.add_argument("quic_go", help="a clone of quic-go/quic-go")
    args = parser.parse_args()

    history = read_history(args.quic_go)
    tests, skipped = build(read_reports(args.measurements), history)
    pull_requests = json.loads(PULL_REQUESTS_JSON.read_text())
    for name, points in tests.items():
        add_events(points, history, pull_requests[TESTS[name]["test"]])
    built = datetime.now(timezone.utc).strftime(TIME_FORMAT)
    DATA_JSON.write_text(json.dumps({"built": built, "tests": tests}))

    for name, points in tests.items():
        print(f"{name}: {len(points)} commits")
    for reason, count in skipped.items():
        print(f"skipped {count} results: {reason}")


if __name__ == "__main__":
    main()
