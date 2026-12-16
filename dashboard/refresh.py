"""Session-owned analysis refresh; polling live prices does not create stored runs."""

import json
from time import monotonic

from dashboard.client import APIError


def analysis_for(api, cache, payload, benchmark_version, ttl=300):
    key = json.dumps([payload, benchmark_version], sort_keys=True)
    now = monotonic()
    entry = cache.get(key)
    if entry and now - entry["attempt"] < (ttl if not entry.get("error") else 30):
        if entry.get("output"):
            return entry["output"], entry.get("error")
        raise APIError(entry["error"])
    try:
        output = api.request("POST", "analysis-runs", dict(payload, force_refresh=True))
    except APIError as error:
        entry = dict(entry or {}, attempt=now, error=str(error))
        cache[key] = entry
        if entry.get("output"):
            return entry["output"], str(error)
        raise
    cache[key] = {"output": output, "attempt": now}
    while len(cache) > 30:
        del cache[next(iter(cache))]
    return output, None
