'''Sampling, transport and freshness maths for JSON-RPC endpoints.'''

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from .endpoints import Endpoint

BLOCK_METHOD = 'eth_blockNumber'
Transport = Callable[[str, dict, float], dict]


@dataclass
class Sample:
    latency_ms: float
    block: int | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class Report:
    endpoint: Endpoint
    samples: list[Sample] = field(default_factory=list)
    lag: int | None = None

    @property
    def good(self) -> list[Sample]:
        return [s for s in self.samples if s.ok]

    @property
    def error_rate(self) -> float:
        if not self.samples:
            return 0.0
        return 1 - len(self.good) / len(self.samples)

    @property
    def head_block(self) -> int | None:
        blocks = [s.block for s in self.good if s.block is not None]
        return max(blocks) if blocks else None

    def summary(self) -> dict:
        latencies = sorted(s.latency_ms for s in self.good)
        return {
            'name': self.endpoint.name,
            'url': self.endpoint.url,
            'chain': self.endpoint.chain,
            'samples': len(self.samples),
            'ok': len(self.good),
            'errors': len(self.samples) - len(self.good),
            'min_ms': round(latencies[0], 1) if latencies else None,
            'median_ms': round(percentile(latencies, 50), 1) if latencies else None,
            'p95_ms': round(percentile(latencies, 95), 1) if latencies else None,
            'head_block': self.head_block,
            'lag': self.lag,
        }


def percentile(values: list[float], pct: float) -> float:
    '''Linear-interpolated percentile over an already sorted list.'''
    if not values:
        raise ValueError('percentile of an empty sample')
    if len(values) == 1:
        return values[0]
    rank = (len(values) - 1) * (pct / 100)
    low = int(rank)
    high = min(low + 1, len(values) - 1)
    weight = rank - low
    return values[low] * (1 - weight) + values[high] * weight


def http_transport(url: str, payload: dict, timeout: float) -> dict:
    body = json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(
        url,
        data=body,
        headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode('utf-8'))


def sample_once(endpoint: Endpoint, transport: Transport, timeout: float) -> Sample:
    payload = {'jsonrpc': '2.0', 'id': 1, 'method': BLOCK_METHOD, 'params': []}
    started = time.perf_counter()
    try:
        reply = transport(endpoint.url, payload, timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        elapsed = (time.perf_counter() - started) * 1000
        return Sample(latency_ms=elapsed, error=str(exc) or exc.__class__.__name__)
    elapsed = (time.perf_counter() - started) * 1000
    if 'error' in reply:
        message = reply['error'].get('message', 'rpc error')
        return Sample(latency_ms=elapsed, error=message)
    raw = reply.get('result')
    try:
        block = int(raw, 16) if isinstance(raw, str) else int(raw)
    except (TypeError, ValueError):
        return Sample(latency_ms=elapsed, error=f'bad block payload {raw!r}')
    return Sample(latency_ms=elapsed, block=block)


def probe(
    endpoint: Endpoint,
    samples: int,
    transport: Transport,
    timeout: float = 5.0,
    pause: float = 0.05,
) -> Report:
    report = Report(endpoint=endpoint)
    for index in range(samples):
        if index and pause:
            time.sleep(pause)
        report.samples.append(sample_once(endpoint, transport, timeout))
    return report


def apply_freshness(reports: list[Report]) -> int | None:
    '''Set lag relative to the best head seen in this run.'''
    heads = [r.head_block for r in reports if r.head_block is not None]
    if not heads:
        return None
    best = max(heads)
    for report in reports:
        head = report.head_block
        report.lag = None if head is None else best - head
    return best


def rank_reports(reports: list[Report]) -> list[Report]:
    '''Healthiest and fastest endpoints first.'''
    def key(report: Report):
        summary = report.summary()
        median = summary['median_ms']
        return (report.error_rate, median if median is not None else float('inf'))

    return sorted(reports, key=key)
