import hashlib
import logging
import threading
from collections import OrderedDict
from pathlib import Path

import tiktoken
from tiktoken.load import load_tiktoken_bpe

logger = logging.getLogger(__name__)

# #168: bundle the cl100k_base BPE ranks so encoder construction never touches
# the network. tiktoken.get_encoding() lazily downloads the ranks blob from
# openaipublic.blob.core.windows.net on first use with no timeout — on hosts
# where the blob is unreachable the first artifact.create hung until the RPC
# 30s timeout fired with no hint of the real cause. The bundled file is the
# exact blob tiktoken pins (sha256 223921b76ee99bde995b7ff738513eef100fb51d1
# 8c93597a113bcffe865b2a7, pinned by a test).
_BUNDLED_BLOB = Path(__file__).parent / "tokenizer" / "cl100k_base.tiktoken"
_CL100K_PAT_STR = r"""'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s"""
# Mirrors the tiktoken 0.12+ registry definition of cl100k_base (the legacy
# tiktoken_ext.openai_public plugin maps ENDOFTEXT to the empty string, which
# the registry dropped — an empty special token matches everywhere and makes
# every encode() raise "disallowed special token ''").
_CL100K_ENDOFTEXT = "<|endof" + "text|>"
_CL100K_SPECIAL_TOKENS = {
    _CL100K_ENDOFTEXT: 100257,
    "<|fim_prefix|>": 100258,
    "<|fim_middle|>": 100259,
    "<|fim_suffix|>": 100260,
    "<|endofprompt|>": 100276,
}

_encoder = None

# H6: token count cache. Version content is immutable (never modified after create), so repeated counts of the
# same content hit the cache and skip the tiktoken BPE tokenization cost. LRU + cap prevents unbounded memory
# growth. Short texts (<256B) skip the cache — cache overhead could exceed the tokenization savings.
_TOKEN_CACHE: "OrderedDict[str, int]" = OrderedDict()
_TOKEN_CACHE_LOCK = threading.Lock()
_TOKEN_CACHE_MAX = 2048
_TOKEN_CACHE_MIN_BYTES = 256


def _get_encoder():
    global _encoder
    if _encoder is None:
        if _BUNDLED_BLOB.is_file():
            ranks = load_tiktoken_bpe(str(_BUNDLED_BLOB))
            _encoder = tiktoken.Encoding(
                name="cl100k_base",
                pat_str=_CL100K_PAT_STR,
                mergeable_ranks=ranks,
                special_tokens=_CL100K_SPECIAL_TOKENS,
            )
            logger.info("tiktoken encoder built from bundled cl100k_base blob")
        else:
            # Fallback for exotic installs without the package-data blob:
            # legacy behavior, may download from openaipublic (no timeout).
            logger.warning(
                "bundled cl100k_base blob missing at %s, falling back to "
                "tiktoken.get_encoding (may require network access)",
                _BUNDLED_BLOB,
            )
            _encoder = tiktoken.get_encoding("cl100k_base")
    return _encoder


def _cache_key(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8"), digest_size=16).hexdigest()


def count_tokens(text: str) -> int:
    if not text:
        return 0
    # H6: short texts are not cached (cache overhead > tokenization savings)
    cacheable = len(text) >= _TOKEN_CACHE_MIN_BYTES
    if cacheable:
        key = _cache_key(text)
        with _TOKEN_CACHE_LOCK:
            cached = _TOKEN_CACHE.get(key)
            if cached is not None:
                _TOKEN_CACHE.move_to_end(key)
                return cached
    try:
        n = len(_get_encoder().encode(text))
    except Exception:  # noqa: BLE001
        # L-18: CJK fallback. Chinese tokens ≈ char count * 0.6~1.0; utf-8 bytes /3 is closer to reality
        # and far better than the English heuristic chars/4 (which underestimates Chinese by 4-8x)
        byte_len = len(text.encode("utf-8"))
        n = max(0, byte_len // 3)
        logger.warning(
            "tiktoken encode failed, falling back to utf8-bytes/3 estimate: %d", n
        )
        # Do not cache on encode failure (content may trigger repeated warnings, but avoids caching a wrong estimate)
        return n
    if cacheable:
        with _TOKEN_CACHE_LOCK:
            _TOKEN_CACHE[key] = n
            _TOKEN_CACHE.move_to_end(key)
            if len(_TOKEN_CACHE) > _TOKEN_CACHE_MAX:
                _TOKEN_CACHE.popitem(last=False)
    return n


def estimate_tokens(text: str) -> int:
    # F3: cheap estimate, only for compactor to skip full tiktoken encoding of content that is clearly over budget.
    # No upper/lower bound guaranteed — the final within-budget decision is validated precisely by count_tokens.
    if not text:
        return 0
    char_len = len(text)
    byte_len = len(text.encode("utf-8"))
    if byte_len > char_len * 1.5:
        return max(1, byte_len // 3)
    return max(1, char_len // 4)


def clear_token_cache() -> None:
    # H6: cache clear for tests/ops
    with _TOKEN_CACHE_LOCK:
        _TOKEN_CACHE.clear()
