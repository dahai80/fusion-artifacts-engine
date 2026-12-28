import logging
import os

logger = logging.getLogger(__name__)

# macOS exposes a system-level HTTP proxy via System Configuration, which
# urllib.request.getproxies() (and therefore httpx >= 0.28 with trust_env)
# picks up even when no proxy env vars are set. Loopback test servers on
# 127.0.0.1 then get routed through the external proxy and fail with 502 /
# timeouts. Extend NO_PROXY (merging with any user-provided value) so all
# localhost traffic in tests stays direct.
_no_proxy = os.environ.get("NO_PROXY", "")
_existing = {h.strip() for h in _no_proxy.split(",") if h.strip()}
_missing = sorted({"127.0.0.1", "localhost"} - _existing)

if _missing:
    _merged = ",".join(filter(None, [_no_proxy, *_missing]))
    os.environ["NO_PROXY"] = _merged
    os.environ["no_proxy"] = _merged
    logger.info(
        "tests/conftest extended NO_PROXY with %s so loopback httpx traffic bypasses the system proxy",
        ",".join(_missing),
    )
