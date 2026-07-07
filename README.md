# rpclat-probe

`rpclat` sends the same `eth_blockNumber` call to every endpoint in a list and
reports latency percentiles plus how far each node lags behind the best head
seen during the run. Pure stdlib: no web3 library, no node, just an HTTP POST
and a stopwatch.

## Quick start

```
python -m rpclat endpoints.txt --samples 5
```

The endpoint file holds one entry per line, `name url [chain] [tags...]`:

```
# name   url                        chain     tags
local    http://localhost:8545       ethereum  local
primary  https://rpc.internal/main   ethereum  paid
archive  https://rpc.internal/arch   ethereum  archive,slow
```

A sample run:

```
$ python -m rpclat endpoints.txt --samples 5
endpoint          median    p95   err      head   lag
-------------------------------------------------------
local               12.4   18.9     0  21884412     0
primary             88.1  143.2     0  21884412     0
archive            310.7  455.0     1  21884390    22
```

## Flags

| flag | default | what it does |
| --- | --- | --- |
| `endpoints` | required | path to the endpoint list |
| `--samples N` | `5` | requests per endpoint, issued one after another |
| `--timeout S` | `5.0` | per-request socket timeout in seconds |
| `--db PATH` | off | append one summary row per endpoint to a sqlite file |
| `--json` | off | emit JSON instead of the table |

Exit codes: `0` every endpoint answered at least once, `1` at least one
endpoint failed all of its samples, `2` bad arguments or an unreadable list.

## Notes

Samples are sequential with a 50 ms pause so a shared rate limit does not
skew the percentiles. `lag` is measured against the highest block seen in the
same run, not against a public reference head. A stalled endpoint can delay
the whole run by up to `--timeout` seconds.

## Tests

```
python -m unittest discover -s tests
```
