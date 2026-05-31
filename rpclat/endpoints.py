'''Parse the endpoint list used by the probe.'''

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_SCHEMES = ('http', 'https')


class EndpointError(ValueError):
    '''Raised when a line in the endpoint file cannot be understood.'''


@dataclass(frozen=True)
class Endpoint:
    name: str
    url: str
    chain: str = 'ethereum'
    tags: tuple = field(default_factory=tuple)

    @property
    def host(self) -> str:
        return urlparse(self.url).netloc


def parse_line(line: str, lineno: int = 0) -> Endpoint | None:
    stripped = line.strip()
    if not stripped or stripped.startswith('#'):
        return None
    parts = stripped.split()
    if len(parts) < 2:
        raise EndpointError(f'line {lineno}: expected name and url')
    name, url, *rest = parts
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES or not parsed.netloc:
        raise EndpointError(f'line {lineno}: unsupported url {url!r}')
    chain = rest[0] if rest else 'ethereum'
    return Endpoint(name=name, url=url, chain=chain, tags=tuple(rest[1:]))


def load_endpoints(path: Path) -> list[Endpoint]:
    endpoints: list[Endpoint] = []
    seen: set[str] = set()
    text = path.read_text(encoding='utf-8')
    for lineno, line in enumerate(text.splitlines(), start=1):
        endpoint = parse_line(line, lineno)
        if endpoint is None or endpoint.url in seen:
            continue
        seen.add(endpoint.url)
        endpoints.append(endpoint)
    return endpoints
