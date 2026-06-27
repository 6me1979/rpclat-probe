import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rpclat import cli
from rpclat.endpoints import Endpoint, EndpointError, load_endpoints, parse_line
from rpclat.probe import apply_freshness, percentile, probe, rank_reports


def fake_transport(blocks, fail=()):
    calls = {'n': 0}

    def transport(url, payload, timeout):
        index = calls['n']
        calls['n'] += 1
        if index in fail:
            raise OSError('connection reset')
        return {'jsonrpc': '2.0', 'id': 1, 'result': hex(blocks[index % len(blocks)])}

    return transport


class EndpointParsingTest(unittest.TestCase):
    def test_comments_and_blank_lines_are_skipped(self):
        self.assertIsNone(parse_line('  # local node', 1))
        self.assertIsNone(parse_line('', 2))

    def test_line_needs_a_url(self):
        with self.assertRaises(EndpointError):
            parse_line('local', 3)

    def test_unsupported_scheme_is_rejected(self):
        with self.assertRaises(EndpointError):
            parse_line('local ftp://localhost:8545', 4)

    def test_load_dedupes_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'endpoints.txt'
            path.write_text('a https://rpc.one\na2 https://rpc.one\nb http://localhost:8545\n', encoding='utf-8')
            endpoints = load_endpoints(path)
        self.assertEqual([e.name for e in endpoints], ['a', 'b'])
        self.assertEqual(endpoints[1].host, 'localhost:8545')


class StatsTest(unittest.TestCase):
    def test_percentile_edges(self):
        values = [1.0, 2.0, 3.0, 4.0]
        self.assertEqual(percentile(values, 0), 1.0)
        self.assertEqual(percentile(values, 100), 4.0)

    def test_summary_counts_errors(self):
        endpoint = Endpoint(name='node', url='http://localhost:8545')
        report = probe(endpoint, 3, fake_transport([10, 11, 12], fail={1}), pause=0)
        summary = report.summary()
        self.assertEqual(summary['ok'], 2)
        self.assertEqual(summary['errors'], 1)
        self.assertEqual(summary['head_block'], 12)

    def test_rpc_error_payload_is_recorded(self):
        def transport(url, payload, timeout):
            return {'jsonrpc': '2.0', 'id': 1, 'error': {'message': 'method not found'}}

        endpoint = Endpoint(name='odd', url='http://localhost:8545')
        sample = probe(endpoint, 1, transport, pause=0).samples[0]
        self.assertFalse(sample.ok)
        self.assertIn('method not found', sample.error)


class FreshnessTest(unittest.TestCase):
    def test_lag_is_relative_to_best_head(self):
        fast = Endpoint(name='fast', url='http://localhost:8545')
        slow = Endpoint(name='slow', url='http://localhost:8546')
        reports = [
            probe(fast, 2, fake_transport([100]), pause=0),
            probe(slow, 2, fake_transport([95]), pause=0),
        ]
        self.assertEqual(apply_freshness(reports), 100)
        self.assertEqual([r.lag for r in reports], [0, 5])

    def test_no_heads_means_no_lag(self):
        endpoint = Endpoint(name='dead', url='http://localhost:8545')
        reports = [probe(endpoint, 2, fake_transport([1], fail={0, 1}), pause=0)]
        self.assertIsNone(apply_freshness(reports))
        self.assertIsNone(reports[0].lag)

    def test_ranking_prefers_healthy_endpoints(self):
        good = probe(Endpoint(name='good', url='http://localhost:8545'), 2, fake_transport([1]), pause=0)
        bad = probe(Endpoint(name='bad', url='http://localhost:8546'), 2, fake_transport([1], fail={0, 1}), pause=0)
        self.assertEqual(rank_reports([bad, good])[0].endpoint.name, 'good')


class CliTest(unittest.TestCase):
    def test_bad_samples_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'endpoints.txt'
            path.write_text('a http://localhost:8545\n', encoding='utf-8')
            code = cli.run(cli.build_parser().parse_args([str(path), '--samples', '0']))
        self.assertEqual(code, 2)

    def test_json_output_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'endpoints.txt'
            path.write_text('a http://localhost:8545\n', encoding='utf-8')
            args = cli.build_parser().parse_args([str(path), '--samples', '2', '--json'])
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = cli.run(args, transport=fake_transport([7]))
        payload = json.loads(buffer.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload['head_block'], 7)
        self.assertEqual(payload['endpoints'][0]['lag'], 0)

    def test_sqlite_history_is_appended(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'endpoints.txt'
            path.write_text('a http://localhost:8545\n', encoding='utf-8')
            db = Path(tmp) / 'runs.db'
            args = cli.build_parser().parse_args([str(path), '--samples', '1', '--db', str(db)])
            with contextlib.redirect_stdout(io.StringIO()):
                cli.run(args, transport=fake_transport([9]))
            import sqlite3

            with sqlite3.connect(db) as conn:
                rows = conn.execute('SELECT endpoint, head_block FROM samples').fetchall()
        self.assertEqual(rows, [('a', 9)])
