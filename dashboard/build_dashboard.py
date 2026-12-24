"""Writes the dashboard's data.json from the reports in quic-go/perf-measurements.

    python3 dashboard/build_dashboard.py MEASUREMENTS [--quic-go PATH]

MEASUREMENTS is a clone of quic-go/perf-measurements. A result belongs to the quic-go
commit that its runner images were built from, and all results for a commit are pooled.
Results that the dashboard doesn't show are skipped; the output counts them by reason.
"""

import argparse
import json
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

QUIC_GO = "https://github.com/quic-go/quic-go"
DATA_JSON = Path(__file__).parent / "site" / "data.json"

# What the dashboard shows. Results from other machines or regions, or with other
# parameters, are skipped, so changing an entry drops that test's earlier points.
TESTS = {
    "tput-short": {
        "test": "throughput",
        "regions": {"server": "centralus", "client": "northcentralus"},
        "machine": "Standard_D8ps_v6",
        "params": {"download_bytes": 3_000_000_000},
    },
    "tput-long": {
        "test": "throughput",
        "regions": {"server": "westus2", "client": "westus3"},
        "machine": "Standard_D8ps_v6",
        "params": {"download_bytes": 3_000_000_000},
    },
    "hs": {
        "test": "handshake",
        "regions": {"server": "westus2", "client": "westus2"},
        "machine": "Standard_D2ps_v6",
        "params": {"concurrency": 32, "duration_seconds": 12},
    },
}


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def read_history(repo=None, ref="origin/master"):
    """quic-go's first-parent history, and the release tags on it.

    The history is a list of (hash, commit time, subject), oldest first. The tags map
    positions in it to names. Without a repo, quic-go is cloned.
    """
    if repo is None:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                ["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout"]
                + [QUIC_GO, tmp],
                check=True,
            )
            return read_history(tmp, ref)
    hist = []
    log = git(
        repo, "log", "--first-parent", "--reverse", "--format=%H%x00%ct%x00%s", ref
    )
    for line in log.split("\n")[:-1]:
        sha, when, subject = line.split("\0", 2)
        hist.append((sha, datetime.fromtimestamp(int(when), timezone.utc), subject))
    position = {sha: p for p, (sha, _, _) in enumerate(hist)}
    tags = {}
    for name in git(repo, "tag", "--merged", ref, "--list", "v*").split():
        if re.fullmatch(r"v\d+\.\d+\.\d+", name):
            p = position.get(git(repo, "rev-list", "-n1", name).strip())
            if p is not None:
                tags[p] = f"{tags[p]}, {name}" if p in tags else name
    return hist, tags


def describe(hist, tags, order):
    """data.json's "commits" and "master", for the measured positions in the history."""
    commits = []
    for prev, p in zip([None, *order], order):
        sha, when, subject = hist[p]
        first = p if prev is None else prev + 1
        commits.append(
            {
                "sha": sha,
                "subject": subject,
                "date": when.strftime("%Y-%m-%d"),
                "tag": ", ".join(tags[q] for q in range(first, p + 1) if q in tags)
                or None,
                "since": None if prev is None else p - prev,
            }
        )
    sha, when, _ = hist[-1]
    newest = order[-1] if order else -1
    master = {
        "sha": sha,
        "date": when.strftime("%Y-%m-%d"),
        "unmeasured": len(hist) - 1 - newest,
    }
    return commits, master


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def read_reports(directory):
    paths = sorted(Path(directory).rglob("*.json"))
    if not paths:
        raise SystemExit(f"no reports in {directory}")
    for path in paths:
        report = json.loads(path.read_text())
        if report.get("schema_version") != 1:
            raise SystemExit(f"{path}: not a schema version 1 report")
        yield report


def find_test(nodes, result):
    for name, test in TESTS.items():
        if (
            result["test"] == test["test"]
            and result["parameters"] == test["params"]
            and all(
                nodes[role]["region"] == region
                and nodes[role]["machine_type"] == test["machine"]
                for role, region in test["regions"].items()
            )
        ):
            return name
    return None


def rate(result):
    """Gbit/s or handshakes/s, or None for a failed result."""
    if result["status"] != "success":
        return None
    measurements = result["measurements"]
    if result["test"] == "throughput":
        value = measurements["bits_per_second"] / 1e9
    else:
        value = measurements["handshakes_per_second"]
    return float(f"{value:.4g}")


def build(reports, hist, tags, now):
    """data.json's contents, and the number of skipped results by reason."""
    position = {sha: p for p, (sha, _, _) in enumerate(hist)}
    points = defaultdict(lambda: defaultdict(list))  # test -> position -> results
    skipped = Counter()
    seen = set()
    for report in reports:
        at = datetime.fromisoformat(report["recorded_at"])
        for result in report["results"]:
            client = result["client_implementation"]
            server = result["server_implementation"]
            # A rerun's report repeats the results of the jobs that weren't rerun.
            key = (report["run"]["id"], client, server, result["started_at"])
            test = find_test(report["nodes"], result)
            versions = [
                result["build_info"].get(role, {}).get("implementations")
                for role in ("server", "client")
            ]
            if test is None:
                skipped["other machines, regions or parameters"] += 1
            elif key in seen:
                skipped["repeated in a rerun's report"] += 1
            elif result.get("qlog"):
                skipped["qlogs captured"] += 1
            elif None in versions:
                skipped["failed before the benchmark started"] += 1
            elif versions[0] != versions[1]:
                skipped["different images on the two nodes"] += 1
            elif versions[0]["quic-go"]["commit"] not in position:
                skipped["quic-go commit not on master"] += 1
            else:
                p = position[versions[0]["quic-go"]["commit"]]
                points[test][p].append(
                    (at, versions[0], f"{client}<-{server}", rate(result))
                )
            seen.add(key)

    order = sorted({p for by_position in points.values() for p in by_position})
    tests = {}
    for name, test in TESTS.items():
        if name not in points:
            continue
        runs = []
        pairings = {r[2] for results in points[name].values() for r in results}
        series = {pairing: [] for pairing in sorted(pairings)}
        for p in order:
            results = points[name].get(p, [])
            for pairing, entries in series.items():
                rates = [r[3] for r in results if r[2] == pairing]
                entry = {"v": [v for v in rates if v is not None]}
                if None in rates:
                    entry["failed"] = rates.count(None)
                entries.append(entry if rates else None)
            if not results:
                runs.append(None)
                continue
            at, versions = max(results, key=lambda r: r[0])[:2]
            env = {
                "machine": test["machine"],
                "go": versions["quic-go"]["go_version"].removeprefix("go"),
            }
            for implementation, version in versions.items():
                if implementation != "quic-go":
                    env[implementation] = version["commit"][:7]
            runs.append({"at": iso(at), "env": env})
        tests[name] = {
            "regions": test["regions"],
            "params": test["params"],
            "runs": runs,
            "series": series,
        }

    commits, master = describe(hist, tags, order)
    data = {"built": iso(now), "master": master, "commits": commits, "tests": tests}
    return data, skipped


def write(path, data):
    Path(path).write_text(json.dumps(data, separators=(",", ":")) + "\n")


def add_common_arguments(parser):
    parser.add_argument("--quic-go", help="a quic-go clone (default: clone it)")
    parser.add_argument(
        "--ref",
        default="origin/master",
        help="the master branch in that clone (default: %(default)s)",
    )
    parser.add_argument("-o", "--output", default=DATA_JSON)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("measurements", help="a clone of quic-go/perf-measurements")
    add_common_arguments(parser)
    args = parser.parse_args()

    reports = list(read_reports(args.measurements))
    hist, tags = read_history(args.quic_go, args.ref)
    data, skipped = build(reports, hist, tags, datetime.now(timezone.utc))
    write(args.output, data)

    print(f"{args.output}: {len(reports)} reports, {len(data['commits'])} commits")
    for name, test in data["tests"].items():
        print(f"  {name}: {sum(run is not None for run in test['runs'])} commits")
    for reason, count in skipped.most_common():
        print(f"  skipped {count} results: {reason}")


if __name__ == "__main__":
    main()
