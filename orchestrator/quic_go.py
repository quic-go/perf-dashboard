import json
import math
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
                        key_exchange=result.get("keyExchange"),
                        cipher_suite=result.get("cipherSuite"),
                    )
                num_bytes = result["downloadBytes"]
                duration = result["timeSeconds"]
                if num_bytes <= 0 or not math.isfinite(duration) or duration <= 0:
                    continue
                return ThroughputResult(
                    bytes=num_bytes,
                    duration_seconds=duration,
                    bits_per_second=round(num_bytes * 8 / duration),
                    key_exchange=result.get("keyExchange"),
                    cipher_suite=result.get("cipherSuite"),
                )
        except (json.JSONDecodeError, KeyError, TypeError, ZeroDivisionError):
            continue
    raise ValueError(f"could not parse quic-go benchmark output:\n{output}")


class QuicGoImplementation(QuicImplementation):
    def __init__(self, variant: str) -> None:
        self.binary = "/opt/quic-go/perf/quic-go-perf"
        if variant != "master":
            self.binary += f"-{variant}"

    def server_command(self, test: str) -> tuple[str, ...]:
        return (self.binary, "server", "--address=0.0.0.0:4433")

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
                self.binary,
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

    def get_key_exchange(self, client: SSHNode, server_address: str) -> str | None:
        completed = client.run(
            (
                *("env", "-u", "QLOGDIR"),  # not part of the benchmark
                self.binary,
                "throughput",
                f"--address={server_address}:4433",
                "--download-bytes=1000",
            ),
            capture_output=True,
            timeout=30,
        )
        return _parse_result(completed.stdout, "throughput").key_exchange

    def run_handshake_test(
        self,
        client: SSHNode,
        server_address: str,
        concurrency: int,
        duration_seconds: int,
    ) -> HandshakeResult:
        completed = client.run(
            (
                self.binary,
                "handshake",
                f"--address={server_address}:4433",
                f"--concurrency={concurrency}",
                f"--duration={duration_seconds}s",
            ),
            capture_output=True,
            timeout=duration_seconds + 30,
        )
        return _parse_result(completed.stdout + completed.stderr, "handshake")
