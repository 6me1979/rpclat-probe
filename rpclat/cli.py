'''Command line entry point for the latency probe.'''

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from .endpoints import EndpointError, load_endpoints
from .probe import Transport, apply_freshness, http_transport, probe, rank_reports

SCHEMA = (
    'CREATE TABLE IF NOT EXISTS samples ('
    ' run_at TEXT NOT NULL, endpoint TEXT NOT NULL, median_ms REAL,'
    ' p95_ms REAL, errors INTEGER NOT NULL, head_block INTEGER, lag INTEGER)'
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='rpclat',
        description='Measure JSON-RPC latency and block freshness.',
    )
    parser.add_argument('endpoints', type=Path, help='file with name url [chain] [tags...] lines')
    parser.add_argument('--samples', type=int, default=5, help='requests per endpoint (default 5)')
    parser.add_argument('--timeout', type=float, default=5.0, help='per-request timeout in seconds')
    parser.add_argument('--db', type=Path, help='sqlite file that keeps a run history')
    parser.add_argument('--json', action='store_true', help='print machine readable output')
    return parser


def store(db_path: Path, summaries: list[dict], run_at: str) -> None:
    rows = [
        (run_at, s['name'], s['median_ms'], s['p95_ms'], s['errors'], s['head_block'], s['lag'])
        for s in summaries
    ]
    with sqlite3.connect(db_path) as conn:
        conn.execute(SCHEMA)
        conn.executemany('INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?)', rows)


def print_table(summaries: list[dict]) -> None:
    header = 'endpoint          median    p95   err      head   lag'
    print(header)
    print('-' * len(header))
    for s in summaries:
        median = '-' if s['median_ms'] is None else str(s['median_ms'])
        p95 = '-' if s['p95_ms'] is None else str(s['p95_ms'])
        head = '-' if s['head_block'] is None else str(s['head_block'])
        lag = '-' if s['lag'] is None else str(s['lag'])
        print('{:<16}{:>8}{:>7}{:>6}{:>10}{:>6}'.format(s['name'], median, p95, s['errors'], head, lag))


def run(args: argparse.Namespace, transport: Transport = http_transport) -> int:
    try:
        endpoints = load_endpoints(args.endpoints)
    except OSError as exc:
        print(f'cannot read {args.endpoints}: {exc}', file=sys.stderr)
        return 2
    except EndpointError as exc:
        print(f'bad endpoint list: {exc}', file=sys.stderr)
        return 2
    if not endpoints:
        print('no endpoints found', file=sys.stderr)
        return 2
    if args.samples < 1:
        print('--samples must be at least 1', file=sys.stderr)
        return 2

    reports = [probe(endpoint, args.samples, transport, args.timeout) for endpoint in endpoints]
    head = apply_freshness(reports)
    summaries = [report.summary() for report in rank_reports(reports)]

    if args.db:
        store(args.db, summaries, datetime.now(timezone.utc).isoformat(timespec='seconds'))
    if args.json:
        print(json.dumps({'head_block': head, 'endpoints': summaries}, indent=2))
    else:
        print_table(summaries)

    silent = [s for s in summaries if s['errors'] == s['samples']]
    return 1 if silent else 0


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == '__main__':
    raise SystemExit(main())
