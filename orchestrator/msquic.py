import re
import sys
from dataclasses import replace

from quic_implementation import (
    HandshakeResult,
    QuicImplementation,
    SSHNode,
    ThroughputResult,
)

_SECNETPERF = (
    "env",
    "OPENSSL_CONF=/opt/msquic/openssl.cnf",  # only enables X25519MLKEM768
    "/opt/msquic/build/bin/Release/secnetperf",
)


def _parse_result(output: str, test: str) -> ThroughputResult | HandshakeResult:
    if test == "handshake":
        match = re.search(r"Result: (\d+) HPS\b", output)
        if not match or int(match.group(1)) == 0:
            raise ValueError(f"could not parse MsQuic handshake measurement:\n{output}")
        return HandshakeResult(handshakes_per_second=int(match.group(1)))
    match = re.search(
        r"Result: Download (\d+) bytes @ \d+ kbps \((\d+\.\d+) ms\)\.", output
    )
    if not match:
        raise ValueError(f"could not parse MsQuic benchmark output:\n{output}")
    num_bytes = int(match.group(1))
    duration = float(match.group(2)) / 1_000
    if num_bytes <= 0 or duration <= 0:
        raise ValueError(f"invalid MsQuic download measurement:\n{output}")
    match = re.search(r"^ +CipherSuite +(\w+)$", output, re.MULTILINE)
    cipher_suite = match.group(1) if match else None
    if cipher_suite == "0x1301":
        cipher_suite = "TLS_AES_128_GCM_SHA256"
    return ThroughputResult(
        bytes=num_bytes,
        duration_seconds=duration,
        bits_per_second=round(num_bytes * 8 / duration),
        cipher_suite=cipher_suite,
    )


class MsQuicImplementation(QuicImplementation):
    def server_command(self, test: str) -> tuple[str, ...]:
        # Line-buffer stdout. Otherwise, the statistics would still be buffered
        # when the server is killed at the end of the benchmark.
        command = (
            "stdbuf",
            "-oL",
            *_SECNETPERF,
            "-exec:maxtput",
            "-bind:0.0.0.0",
            # Only AES-128-GCM, which quic-go's server uses. MsQuic prefers AES-256-GCM.
            "-cipher:1",
        )
        if test == "throughput":
            # Print each connection's statistics when it closes. In handshake
            # benchmarks, this would print statistics for every handshake.
            command += ("-stats:1",)
        return command

    def run_throughput_test(
        self,
        client: SSHNode,
        server_address: str,
        download_bytes: int,
    ) -> ThroughputResult:
        # secnetperf parses the number with atoi before applying the unit.
        size, unit = download_bytes, ""
        for next_unit in ("kb", "mb", "gb"):
            if size % 1000:
                break
            size, unit = size // 1000, next_unit
        if size > 2_147_483_647:
            raise ValueError("MsQuic cannot represent this download size exactly")
        completed = client.run(
            (
                *_SECNETPERF,
                f"-target:{server_address}",
                "-port:4433",
                "-exec:maxtput",
                "-up:0",
                f"-down:{size}{unit}",
                "-pctput:1",
                "-pconn:1",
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
                *_SECNETPERF,
                f"-target:{server_address}",
                "-port:4433",
                "-scenario:hps",
                f"-conns:{concurrency}",
                f"-runtime:{duration_seconds}s",
            ),
            capture_output=True,
            timeout=duration_seconds + 30,
        )
        result = _parse_result(completed.stdout + completed.stderr, "handshake")
        # secnetperf would print the cipher suite for every single handshake.
        # Get it from a small download instead.
        download = self.run_throughput_test(client, server_address, 1_000)
        return replace(result, cipher_suite=download.cipher_suite)
