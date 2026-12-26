import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from msquic import MsQuicImplementation
from msquic import _parse_result as parse_msquic_result
from quic_go import QuicGoImplementation
from quic_go import _parse_result as parse_quic_go_result
from quic_implementation import HandshakeResult, SSHNode, ThroughputResult
from run_benchmark import CIPHER_SUITE, KEY_EXCHANGE, main

ARGS = [
    "run_benchmark.py",
    "throughput",
    f"--identity-file={__file__}",
    "--server-host=server",
    "--client-host=client",
    "--server-implementation=quic-go",
    "--client-implementation=msquic",
]


class RunBenchmarkTest(unittest.TestCase):
    def test_large_msquic_download(self) -> None:
        client = Mock()
        client.run.return_value.stdout = (
            "Result: Download 20000000000 bytes @ 8000000 kbps (20000.000 ms)."
        )
        client.run.return_value.stderr = ""
        result = MsQuicImplementation().run_throughput_test(
            client, "server", 20_000_000_000
        )
        self.assertEqual(result.bytes, 20_000_000_000)
        self.assertIn("-down:20gb", client.run.call_args.args[0])
        with self.assertRaises(ValueError):
            MsQuicImplementation().run_throughput_test(client, "server", 20_000_000_001)

    def test_downloads(self) -> None:
        quic_go_output = (
            "progress log\n"
            '{"type":"final","downloadBytes":2000000,"timeSeconds":0.025,"downloadSeconds":0.02,'
            '"keyExchange":"X25519MLKEM768","cipherSuite":"TLS_AES_128_GCM_SHA256"}\n'
        )
        self.assertEqual(
            parse_quic_go_result(quic_go_output, "throughput"),
            ThroughputResult(2_000_000, 0.025, 640_000_000, KEY_EXCHANGE, CIPHER_SUITE),
        )
        self.assertEqual(
            parse_msquic_result(
                "Started!\nResult: Download 2000000 bytes @ 640000 kbps (25.000 ms).\n"
                "Connection TLS Info:\n"
                "  CipherSuite               0x1301\n",
                "throughput",
            ),
            ThroughputResult(2_000_000, 0.025, 640_000_000, cipher_suite=CIPHER_SUITE),
        )

    def test_failure_record(self) -> None:
        with (
            patch("sys.argv", ARGS),
            patch.object(SSHNode, "wait_for_ssh", side_effect=TimeoutError),
            redirect_stdout(io.StringIO()) as output,
            self.assertRaises(TimeoutError),
        ):
            main()

        record = json.loads(output.getvalue())
        self.assertEqual(record["status"], "failed")
        self.assertNotIn("measurements", record)
        self.assertEqual(record["parameters"]["download_bytes"], 3_000_000_000)

    def test_unexpected_key_exchange(self) -> None:
        result = ThroughputResult(3_000_000_000, 1, 1, cipher_suite=CIPHER_SUITE)
        with (
            patch("sys.argv", ARGS),
            patch("time.sleep"),
            patch.object(SSHNode, "run", return_value=Mock(stdout="{}", returncode=0)),
            patch.object(
                MsQuicImplementation, "run_throughput_test", return_value=result
            ),
            patch.object(
                QuicGoImplementation, "get_key_exchange", return_value="X25519"
            ),
            redirect_stdout(io.StringIO()) as output,
            self.assertRaisesRegex(ValueError, "expected X25519MLKEM768"),
        ):
            main()
        self.assertEqual(json.loads(output.getvalue())["status"], "failed")

    def test_handshakes(self) -> None:
        quic_go_output = (
            'log\n{"type":"intermediary"}\n'
            '{"type":"final","timeSeconds":2,"handshakes":200,"failedHandshakes":1,"incompleteHandshakes":3,"handshakesPerSecond":100}\n'
        )
        self.assertEqual(
            parse_quic_go_result(quic_go_output, "handshake"),
            HandshakeResult(100, 200, 1, 3),
        )
        self.assertEqual(
            parse_msquic_result("Started!\nResult: 100 HPS\n", "handshake"),
            HandshakeResult(100),
        )


if __name__ == "__main__":
    unittest.main()
