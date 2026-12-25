import json
import math
import shlex
import sys
from pathlib import Path

from quic_implementation import (
    HandshakeResult,
    QuicImplementation,
    SSHNode,
    ThroughputResult,
)


def _parse_result(output: str, test: str) -> ThroughputResult | HandshakeResult:
    for line in output.splitlines():
        try:
            result = json.loads(line)
            if isinstance(result, dict) and result.get("type") == "final":
                if test == "handshake":
                    rate = result["handshakesPerSecond"]
                    if not math.isfinite(rate) or rate <= 0:
                        continue
                    return HandshakeResult(
                        handshakes_per_second=rate,
                        handshakes=result["handshakes"],
                        failed_handshakes=result["failedHandshakes"],
                        incomplete_handshakes=result["incompleteHandshakes"],
                    )
                num_bytes = result["downloadBytes"]
                duration = result["timeSeconds"]
                if num_bytes <= 0 or not math.isfinite(duration) or duration <= 0:
                    continue
                return ThroughputResult(
                    bytes=num_bytes,
                    duration_seconds=duration,
                    bits_per_second=round(num_bytes * 8 / duration),
                )
        except (json.JSONDecodeError, KeyError, TypeError, ZeroDivisionError):
            continue
    raise ValueError(f"could not parse quic-go benchmark output:\n{output}")


# Rebuilds quic-go-perf, unless it was already built from this commit.
_BUILD_SCRIPT = """set -eu
info=/home/perf/build-info.json
[ "$(jq -r '.implementations["quic-go"].commit' "$info")" != "$commit" ] || exit 0
cd /opt/quic-go
git -C quic-go fetch --quiet --depth 1 origin "$commit"
git -C quic-go checkout --quiet FETCH_HEAD
go work use ./quic-go
go build -o perf/quic-go-perf ./perf/cmd
jq --arg commit "$(git -C quic-go rev-parse HEAD)" \
  --arg go_version "$(go version perf/quic-go-perf | awk '{print $NF}')" \
  '.implementations["quic-go"] += {commit: $commit, go_version: $go_version}' "$info" >"$info.new"
mv -f "$info.new" "$info"
"""


def build_quic_go(node: SSHNode, commit: str) -> None:
    script = f"commit={shlex.quote(commit)}\n{_BUILD_SCRIPT}"
    node.run(script, capture_output=True, timeout=10 * 60)


class QuicGoImplementation(QuicImplementation):
    def server_command(self, test: str) -> tuple[str, ...]:
        return ("/opt/quic-go/perf/quic-go-perf", "server", "--address=0.0.0.0:4433")

    def collect_qlog(self, node: SSHNode, destination: Path) -> None:
        with destination.open("wb") as archive:
            node.run(
                'tar --zstd -cf - -C "$QLOGDIR" .',
                stdout=archive,
                timeout=15 * 60,
            )
        node.run('find "$QLOGDIR" -maxdepth 1 -name "*.sqlog" -delete', timeout=30)

    def run_throughput_test(
        self,
        client: SSHNode,
        server_address: str,
        download_bytes: int,
    ) -> ThroughputResult:
        completed = client.run(
            (
                "/opt/quic-go/perf/quic-go-perf",
                "throughput",
                f"--address={server_address}:4433",
                f"--download-bytes={download_bytes}",
            ),
            capture_output=True,
            timeout=15 * 60,
        )
        output = completed.stdout + completed.stderr
        print("Client output:", output, sep="\n", file=sys.stderr, end="")
        return _parse_result(output, "throughput")

    def run_handshake_test(
        self,
        client: SSHNode,
        server_address: str,
        concurrency: int,
        duration_seconds: int,
    ) -> HandshakeResult:
        completed = client.run(
            (
                "/opt/quic-go/perf/quic-go-perf",
                "handshake",
                f"--address={server_address}:4433",
                f"--concurrency={concurrency}",
                f"--duration={duration_seconds}s",
            ),
            capture_output=True,
            timeout=duration_seconds + 30,
        )
        return _parse_result(completed.stdout + completed.stderr, "handshake")
