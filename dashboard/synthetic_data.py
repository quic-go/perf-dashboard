"""Writes a data.json for the dashboard with made-up measurements.

The commits, dates, subjects and tags are quic-go master's real history,
picked the way the nightly run would pick them; every number is made up.
This lets the page be tried before perf-measurements has reports from the
dashboard's machines.

    python3 dashboard/synthetic_data.py [--quic-go PATH] [--quicly]
"""

import argparse
import datetime as dt
import math
import random

from build_dashboard import (
    TESTS,
    add_common_arguments,
    describe,
    iso,
    read_history,
    write,
)

NIGHT_HOUR = 3  # UTC

# transfers per pairing, and when the nightly run reaches the test (minutes after NIGHT_HOUR)
SCHEDULE = {"tput-short": (10, 12), "tput-long": (10, 47), "hs": (5, 83)}

# median and per-transfer spread (sigma of a log-normal) for each pairing,
# client<-server, near the November 2026 sizing campaigns on Azure
LEVELS = {
    "tput-short": {
        "quic-go<-quic-go": (1.17, 0.21),
        "quic-go<-msquic": (1.07, 0.29),
        "msquic<-quic-go": (3.45, 0.05),
        "msquic<-msquic": (4.65, 0.13),
    },
    "tput-long": {
        "quic-go<-quic-go": (0.85, 0.37),
        "quic-go<-msquic": (0.80, 0.37),
        "msquic<-quic-go": (2.2, 0.2),
        "msquic<-msquic": (3.9, 0.14),
    },
    "hs": {
        "quic-go<-quic-go": (976, 0.02),
        "quic-go<-msquic": (1447, 0.022),
        "msquic<-quic-go": (955, 0.015),
        "msquic<-msquic": (1475, 0.025),
    },
}
QUICLY_LEVELS = {
    "tput-short": {
        "quic-go<-quicly": (1.12, 0.24),
        "quicly<-quic-go": (3.2, 0.07),
        "quicly<-quicly": (4.9, 0.12),
    },
    "tput-long": {
        "quic-go<-quicly": (0.83, 0.36),
        "quicly<-quic-go": (2.1, 0.2),
        "quicly<-quicly": (4.0, 0.15),
    },
    "hs": {
        "quic-go<-quicly": (1200, 0.02),
        "quicly<-quic-go": (948, 0.015),
        "quicly<-quicly": (2100, 0.02),
    },
}

# versions on the runner images, from the day they arrived
VERSIONS = {
    "go": [
        ("2000-01-01", "1.27.1"),
        ("2026-10-08", "1.27.2"),
        ("2026-11-05", "1.27.4"),
        ("2026-12-03", "1.27.5"),
    ],
    "msquic": [("2000-01-01", "83a4497"), ("2026-11-12", "3c9ec01")],
    "quicly": [("2000-01-01", "e3aa7e9")],
}


def version(name, day):
    return [v for since, v in VERSIONS[name] if since <= day][-1]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_common_arguments(ap)
    ap.add_argument(
        "--nights", type=int, default=120, help="nights of history (default: 120)"
    )
    ap.add_argument(
        "--quicly",
        action="store_true",
        help="add quicly as a peer for the last third of the nights",
    )
    ap.add_argument("--seed", type=int, default=20261214)
    a = ap.parse_args()

    hist, tags = read_history(a.quic_go, a.ref)

    rng = random.Random(a.seed)
    now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)

    # the nightly run measures master's HEAD and skips a night without new commits; the last night is one whose run has finished
    last_night = now.replace(hour=NIGHT_HOUR, minute=0)
    if (
        last_night
        + dt.timedelta(minutes=max(minutes for _, minutes in SCHEDULE.values()))
        > now
    ):
        last_night -= dt.timedelta(days=1)
    nights, p = [], 0
    for k in range(a.nights - 1, -1, -1):
        t = last_night - dt.timedelta(days=k)
        while p + 1 < len(hist) and hist[p + 1][1] <= t:
            p += 1
        if hist[p][1] <= t and (not nights or nights[-1][0] != p):
            nights.append((p, t))
    # three nights in a row without runs, as when the benchmark is broken
    out = round(len(nights) * 0.16)
    del nights[out : out + 3]
    N = len(nights)
    if N < 15:
        ap.error(f"only {N} nights with new commits; use a larger --nights")

    # made-up changes, each at a commit between two nights that are at least 3 commits apart,
    # so that the bisect below has commits to measure: (night, test kind, factor per pairing)
    events = []

    def event(frac, kind, factor):
        want = round(N * frac)
        ok = [
            k
            for k in range(1, N)
            if k not in {e["night"] for e in events}
            and nights[k][0] - nights[k - 1][0] >= 3
        ]
        at = min(ok, key=lambda k: (abs(k - want), k)) if ok else want
        p0, p1 = nights[at - 1][0], nights[at][0]
        cause = p0 + 1 + rng.randrange(p1 - p0)
        events.append({"night": at, "pos": cause, "kind": kind, "factor": factor})

    # quic-go's receiver gets 15% slower, and a fix restores it
    event(0.26, "tput", lambda t, c, s: 0.85 if c == "quic-go" else 1)
    event(0.31, "tput", lambda t, c, s: 1 / 0.85 if c == "quic-go" else 1)
    # a sender gain: only MsQuic's receiver is fast enough to show it
    event(
        0.45,
        "tput",
        lambda t, c, s: (
            (1.14 if t == "tput-short" else 1.07)
            if s == "quic-go" and c != "quic-go"
            else 1
        ),
    )
    # a server-side handshake gain
    event(0.62, "hs", lambda t, c, s: 1.06 if s == "quic-go" else 1)
    # a receiver gain
    event(
        0.84,
        "tput",
        lambda t, c, s: (1.18 if t == "tput-short" else 1.12) if c == "quic-go" else 1,
    )

    # runs started by hand bisect each change on one test, the day after the night that showed it
    measured = {}  # position -> {test: run time}
    for p, t in nights:
        for test, (_, minutes) in SCHEDULE.items():
            measured.setdefault(p, {})[test] = t + dt.timedelta(minutes=minutes)
    for e in events:
        p0, t1 = nights[e["night"] - 1][0], nights[e["night"]][1]
        lo, hi, step = p0, nights[e["night"]][0], 0
        test = "tput-short" if e["kind"] == "tput" else "hs"
        while hi - lo > 1:
            mid = (lo + hi) // 2
            measured.setdefault(mid, {})[test] = t1 + dt.timedelta(hours=10 + step)
            step += 1
            lo, hi = (lo, mid) if mid >= e["pos"] else (mid, hi)

    # one night without a long-RTT run, one without handshakes
    del measured[nights[round(N * 0.55)][0]]["tput-long"]
    del measured[nights[round(N * 0.36)][0]]["hs"]
    all_failed = nights[round(N * 0.71)][
        0
    ]  # every MsQuic <- quic-go transfer fails at short RTT
    quicly_from = nights[round(N * 2 / 3)][0]

    order = sorted(measured)
    commits, master = describe(hist, tags, order)

    def level(test, c, s, p):
        f = 1.0
        for e in events:
            if p >= e["pos"] and (e["kind"] == "hs") == (test == "hs"):
                f *= e["factor"](test, c, s)
        return f

    tests = {}
    for test, (n, _) in SCHEDULE.items():
        hs = test == "hs"
        levels = dict(LEVELS[test], **(QUICLY_LEVELS[test] if a.quicly else {}))
        runs, series = [], {key: [] for key in levels}
        for p in order:
            at = measured[p].get(test)
            if at is None:
                runs.append(None)
                for key in levels:
                    series[key].append(None)
                continue
            day = at.strftime("%Y-%m-%d")
            env = {
                "machine": TESTS[test]["machine"],
                "go": version("go", day),
                "msquic": version("msquic", day),
            }
            if a.quicly and p >= quicly_from:
                env["quicly"] = version("quicly", day)
            runs.append({"at": iso(at), "env": env})
            for key, (median, sigma) in levels.items():
                c, s = key.split("<-")
                if "quicly" in (c, s) and p < quicly_from:
                    series[key].append(None)
                    continue
                if (
                    test == "tput-short"
                    and key == "msquic<-quic-go"
                    and p == all_failed
                ):
                    series[key].append({"v": [], "failed": n})
                    continue
                f = level(test, c, s, p)
                if (
                    key == "msquic<-msquic"
                    and env["msquic"] != VERSIONS["msquic"][0][1]
                ):
                    f *= 1.015
                run = math.exp(
                    (0.004 if hs else 0.03 if c == s != "quic-go" else 0.06)
                    * rng.gauss(0, 1)
                )
                v, failed = [], 0
                for _ in range(n):
                    # quic-go receiving from MsQuic aborts now and then
                    if not hs and key == "quic-go<-msquic" and rng.random() < 0.04:
                        failed += 1
                        continue
                    x = median * f * run * math.exp(sigma * rng.gauss(0, 1))
                    if not hs and c != s and rng.random() < 0.07:
                        x *= 0.74
                    v.append(float(f"{x:.4g}"))
                series[key].append({"v": v, "failed": failed} if failed else {"v": v})
        tests[test] = {
            "regions": TESTS[test]["regions"],
            "params": TESTS[test]["params"],
            "runs": runs,
            "series": series,
        }

    data = {
        "synthetic": True,
        "built": iso(now),
        "master": master,
        "commits": commits,
        "tests": tests,
    }
    write(a.output, data)
    print(
        f"{a.output}: {len(commits)} commits ({N} nights, {len(commits) - N} bisect runs), "
        f"{commits[0]['date']} to {commits[-1]['date']}"
    )


if __name__ == "__main__":
    main()
