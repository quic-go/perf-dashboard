import os
import shlex
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


@dataclass(frozen=True)
class ThroughputResult:
    bytes: int
    duration_seconds: float
    bits_per_second: int
    key_exchange: str | None = None
    cipher_suite: str | None = None


@dataclass(frozen=True)
class HandshakeResult:
    handshakes_per_second: float
    handshakes: int | None = None
    failed_handshakes: int | None = None
    incomplete_handshakes: int | None = None
    key_exchange: str | None = None
    cipher_suite: str | None = None


@dataclass(frozen=True)
class SSHNode:
    host: str
    port: int
    user: str
    identity_file: Path
    known_hosts_file: Path

    def run(
        self,
        command: str | tuple[str, ...],
        *,
        check: bool = True,
        capture_output: bool = False,
        stdout: BinaryIO | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if not isinstance(command, str):
            command = shlex.join(command)
        if qlog_dir := os.environ.get("QLOGDIR"):
            command = f"export QLOGDIR={shlex.quote(qlog_dir)}; {command}"
        args = ["ssh", "-i", str(self.identity_file), "-p", str(self.port)]
        args += ["-oBatchMode=yes", "-oConnectTimeout=5"]
        args += ["-oStrictHostKeyChecking=accept-new"]
        args += [f"-oUserKnownHostsFile={self.known_hosts_file}"]
        args += [f"{self.user}@{self.host}", command]
        return subprocess.run(
            args,
            check=check,
            capture_output=capture_output,
            stdout=stdout,
            text=True,
            timeout=timeout,
        )

    def wait_for_ssh(self, timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                attempt = self.run("true", check=False, capture_output=True, timeout=6)
                if attempt.returncode == 0:
                    return
            except subprocess.TimeoutExpired:
                pass
            time.sleep(1)
        raise TimeoutError(f"SSH did not become ready at {self.host}:{self.port}")


class QuicImplementation(ABC):
    @abstractmethod
    def server_command(self, test: str) -> tuple[str, ...]:
        pass

    def collect_qlog(self, node: SSHNode, destination: Path) -> None:
        pass

    @abstractmethod
    def run_throughput_test(
        self,
        client: SSHNode,
        server_address: str,
        download_bytes: int,
    ) -> ThroughputResult:
        pass

    @abstractmethod
    def run_handshake_test(
        self,
        client: SSHNode,
        server_address: str,
        concurrency: int,
        duration_seconds: int,
    ) -> HandshakeResult:
        pass

    def start_server(self, server: SSHNode, test: str) -> None:
        command = shlex.join(self.server_command(test))
        # The shell reaps the server so stop_server can wait for its exit.
        script = f"{command} & echo $! >/tmp/benchmark-server.pid; wait"
        server.run(
            f"nohup sh -c {shlex.quote(script)} "
            ">/tmp/benchmark-server.log 2>&1 </dev/null &",
            timeout=10,
        )

    def stop_server(self, server: SSHNode) -> None:
        # Give the server a second to finish closing the last connection and
        # log its statistics.
        server.run(
            "sleep 1; "
            "if [ -f /tmp/benchmark-server.pid ]; then "
            "pid=$(cat /tmp/benchmark-server.pid); "
            'kill "$pid" 2>/dev/null || true; '
            'timeout 10 tail --pid="$pid" -f /dev/null; exit_code=$?; '
            '[ "$exit_code" -eq 0 ] || kill -KILL "$pid" 2>/dev/null; '
            'rm -f /tmp/benchmark-server.pid; exit "$exit_code"; fi',
            capture_output=True,
            timeout=15,
        )
        log = server.run(
            ("cat", "/tmp/benchmark-server.log"),
            check=False,
            capture_output=True,
            timeout=30,
        )
        print("Server log:", log.stdout, sep="\n", file=sys.stderr, end="")
