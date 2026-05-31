'''rpclat: a small JSON-RPC latency and block freshness probe.'''

from .endpoints import Endpoint, EndpointError, load_endpoints
from .probe import Report, Sample, probe, rank_reports

__all__ = [
    'Endpoint',
    'EndpointError',
    'Report',
    'Sample',
    'load_endpoints',
    'probe',
    'rank_reports',
]
__version__ = '0.2.0'
