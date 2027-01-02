import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from msquic import MsQuicImplementation
from quic_go import QuicGoImplementation
from quic_implementation import QuicImplementation, SSHNode

TLS = {"key_exchange": "X25519MLKEM768", "cipher_suite": "TLS_AES_128_GCM_SHA256"}
CERTIFICATE = "ECDSA P-384"


def _check_tls(
    implementation: QuicImplementation, client: SSHNode, server_address: str
) -> None:
    # MsQuic doesn't report the key exchange. Capture the ServerHello of another
    # connection instead. A capture during the benchmark would affect the result.
    client.run(("rm", "-f", "/tmp/tls.pcap"), timeout=10)
    client.run(
        "dumpcap -q -p -i any -f 'udp port 4433' -a duration:5 -w /tmp/tls.pcap "
        ">/dev/null 2>&1 </dev/null & "
        # dumpcap creates the file once it's capturing
        "until [ -e /tmp/tls.pcap ]; do sleep 0.1; done",
        timeout=30,
    )
    implementation.run_throughput_test(client, server_address, 1_000)
    client.run("pidwait dumpcap", check=False, timeout=10)  # fails if it has exited
    tshark = (
        "tshark",
        "-r", "/tmp/tls.pcap",
        "-d", "udp.port==4433,quic",
        "-Y", "tls.handshake.type==2",  # ServerHello
        "-T", "fields",
        "-e", "tls.handshake.extensions_key_share_group",
        "-e", "tls.handshake.ciphersuite",
    )  # fmt: skip
    output = client.run(tshark, capture_output=True, timeout=60).stdout
    # The IANA code points of the values in TLS. Packets can be captured repeatedly.
    if set(output.splitlines()) != {"4588\t0x1301"}:
        raise ValueError(f"expected {TLS}, got {output!r}")
    # The certificate is encrypted, but it doesn't depend on the client.
    output = client.run(
        f"openssl s_client -quic -alpn perf -connect {server_address}:4433 </dev/null",
        capture_output=True,
        timeout=30,
    ).stdout
    if "Peer signature type: ecdsa_secp384r1_sha384\n" not in output:
        raise ValueError(f"expected an {CERTIFICATE} certificate, got {output!r}")


def _positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _port(value: str) -> int:
    number = int(value)
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one QUIC benchmark")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--identity-file", required=True, type=Path)
    common.add_argument("--server-host", required=True)
    common.add_argument("--server-ssh-port", default=22, type=_port)
    common.add_argument("--client-host", required=True)
    common.add_argument("--client-ssh-port", default=22, type=_port)
    common.add_argument(
        "--server-address",
        help="the server's address on a private network with the client (defaults to --server-host)",
    )
    common.add_argument("--user", default="perf")
    choices = ("quic-go", "quic-go-connect-ip", "msquic")
    common.add_argument("--server-implementation", choices=choices, required=True)
    common.add_argument("--client-implementation", choices=choices, required=True)
    common.add_argument("--quic-go-variant", default="master")
    commands = parser.add_subparsers(dest="test", required=True)
    throughput = commands.add_parser("throughput", parents=[common])
    throughput.add_argument(
        "--download-bytes", default=3_000_000_000, type=_positive_int
    )
    handshake = commands.add_parser("handshake", parents=[common])
    handshake.add_argument("--concurrency", required=True, type=_positive_int)
    handshake.add_argument("--duration-seconds", default=12, type=_positive_int)
    args = parser.parse_args()

    identity_file = args.identity_file.expanduser()
    if not identity_file.is_file():
        parser.error(f"SSH identity file does not exist: {identity_file}")

    qlog_dir = os.environ.get("QLOGDIR")
    implementations = {
        "quic-go": QuicGoImplementation(args.quic_go_variant),
        "quic-go-connect-ip": QuicGoImplementation("connect-ip"),
        "msquic": MsQuicImplementation(),
    }
    server_implementation = implementations[args.server_implementation]
    client_implementation = implementations[args.client_implementation]

    match args.test:
        case "throughput":
            parameters = {"download_bytes": args.download_bytes}
        case "handshake":
            parameters = {
                "concurrency": args.concurrency,
                "duration_seconds": args.duration_seconds,
                "certificate": CERTIFICATE,  # doesn't affect the throughput
            }
        case _:
            raise ValueError(f"unsupported benchmark: {args.test}")
    parameters["network"] = "private" if args.server_address else "public"

    record = {
        "test": args.test,
        "client_implementation": args.client_implementation,
        "server_implementation": args.server_implementation,
        "quic_go_variant": args.quic_go_variant,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "failed",
        "parameters": parameters | TLS,
        "qlog": bool(qlog_dir),
        "build_info": {},
    }
    with tempfile.TemporaryDirectory(prefix="quic-perf-") as temporary_directory:
        known_hosts_file = Path(temporary_directory) / "known_hosts"
        server = SSHNode(
            args.server_host,
            args.server_ssh_port,
            args.user,
            identity_file,
            known_hosts_file,
        )
        client = SSHNode(
            args.client_host,
            args.client_ssh_port,
            args.user,
            identity_file,
            known_hosts_file,
        )
        try:
            server.wait_for_ssh()
            client.wait_for_ssh()
            for role, node in (("server", server), ("client", client)):
                metadata = node.run(
                    ("cat", "/home/perf/build-info.json"),
                    capture_output=True,
                    timeout=10,
                )
                record["build_info"][role] = json.loads(metadata.stdout)
            try:
                server_implementation.start_server(server, args.test)
                time.sleep(3)
                address = args.server_address or args.server_host
                match args.test:
                    case "throughput":
                        result = client_implementation.run_throughput_test(
                            client, address, args.download_bytes
                        )
                        if result.bytes != args.download_bytes:
                            raise ValueError(
                                f"expected {args.download_bytes} downloaded bytes, got {result.bytes}"
                            )
                    case "handshake":
                        result = client_implementation.run_handshake_test(
                            client, address, args.concurrency, args.duration_seconds
                        )
                    case _:
                        raise ValueError(f"unsupported benchmark: {args.test}")
                _check_tls(client_implementation, client, address)
            finally:
                server_implementation.stop_server(server)
                if qlog_dir:
                    qlogs = Path(qlog_dir)
                    qlogs.mkdir(parents=True, exist_ok=True)
                    client_implementation.collect_qlog(client, qlogs / "client.tar.zst")
                    server_implementation.collect_qlog(server, qlogs / "server.tar.zst")
            record["measurements"] = {
                key: value for key, value in asdict(result).items() if value is not None
            }
            record["status"] = "success"
        finally:
            print(json.dumps(record, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        TimeoutError,
        ValueError,
    ) as error:
        print(error, file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError):
            print(error.stdout or "", file=sys.stderr, end="")
            print(error.stderr or "", file=sys.stderr, end="")
        raise SystemExit(1)
