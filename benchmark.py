"""
benchmark.py — Performance benchmarks for the search kitten.

Run with:
    python benchmark.py

Measures search speed, RAM usage, and incremental-search latency across
varying scrollback sizes.
"""

from __future__ import annotations

import gc
import random
import string
import sys
import time
import tracemalloc
import types
from typing import List


# ---------------------------------------------------------------------------
# Stub kitty before importing search.py
# ---------------------------------------------------------------------------

def _stub_kitty() -> None:
    kitty = types.ModuleType("kitty")
    kitty.boss = types.ModuleType("kitty.boss")          # type: ignore[attr-defined]
    kitty.boss.get_boss = lambda: None                    # type: ignore[attr-defined]
    kitty.key_encoding = types.ModuleType("kitty.key_encoding")  # type: ignore[attr-defined]
    kitty.key_encoding.KeyEvent = object                  # type: ignore[attr-defined]
    kitty.key_encoding.enter_key = None                   # type: ignore[attr-defined]
    kitty.utils = types.ModuleType("kitty.utils")         # type: ignore[attr-defined]
    kitty.utils.get_editor = lambda: "vi"                 # type: ignore[attr-defined]
    sys.modules["kitty"] = kitty
    sys.modules["kitty.boss"] = kitty.boss                # type: ignore[attr-defined]
    sys.modules["kitty.key_encoding"] = kitty.key_encoding  # type: ignore[attr-defined]
    sys.modules["kitty.utils"] = kitty.utils              # type: ignore[attr-defined]


_stub_kitty()
import search as s  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_ALPHABET = string.ascii_letters + string.digits + " "
_NEEDLE = "BENCHMARK_NEEDLE"


def _generate_lines(n: int, needle_every: int = 100) -> List[str]:
    """Generate *n* pseudo-random lines, inserting the needle phrase every
    *needle_every* lines so we have a predictable match set.

    Args:
        n: Total number of lines.
        needle_every: Insert needle every this many lines.

    Returns:
        List of strings.
    """
    rng = random.Random(42)
    lines: List[str] = []
    for i in range(n):
        length = rng.randint(40, 120)
        text = "".join(rng.choices(_ALPHABET, k=length))
        if i % needle_every == 0:
            pos = rng.randint(0, max(0, length - len(_NEEDLE)))
            text = text[:pos] + _NEEDLE + text[pos + len(_NEEDLE):]
        lines.append(text)
    return lines


# ---------------------------------------------------------------------------
# Benchmark suite
# ---------------------------------------------------------------------------

def bench_search_speed(sizes: List[int]) -> None:
    """Measure search speed for different scrollback sizes.

    Args:
        sizes: List of scrollback line counts to benchmark.
    """
    print("\n=== Search Speed ===")
    print(f"{'Lines':>10}  {'Time (ms)':>12}  {'Matches':>8}  {'Status':>10}")
    print("-" * 50)

    for n in sizes:
        lines = _generate_lines(n)
        engine = s.SearchEngine(lines)

        # Force garbage collection for a clean measurement.
        gc.collect()
        t0 = time.perf_counter()
        results = engine.search(_NEEDLE, s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        limit = 10.0 if n <= 10_000 else 50.0
        status = "✓ PASS" if elapsed_ms < limit else "✗ FAIL"
        print(f"{n:>10,}  {elapsed_ms:>12.2f}  {len(results):>8,}  {status:>10}")


def bench_incremental_search(n_lines: int = 10_000) -> None:
    """Simulate keystroke-by-keystroke incremental search.

    Measures time per keystroke with a growing pattern.

    Args:
        n_lines: Number of scrollback lines.
    """
    print(f"\n=== Incremental Search ({n_lines:,} lines) ===")
    lines = _generate_lines(n_lines)
    engine = s.SearchEngine(lines)

    pattern = ""
    timings: List[float] = []

    for ch in _NEEDLE:
        pattern += ch
        # Clear cache by slightly changing the pattern and restoring it to
        # ensure we are not just measuring cache lookups after the first char.
        engine._invalidate_cache()
        gc.collect()
        t0 = time.perf_counter()
        engine.search(pattern, s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        timings.append(elapsed_ms)

    avg = sum(timings) / len(timings)
    maximum = max(timings)
    limit = 5.0
    status = "✓ PASS" if maximum < limit else "✗ FAIL"
    print(f"  Average per keystroke : {avg:.2f} ms")
    print(f"  Max per keystroke     : {maximum:.2f} ms  (limit {limit} ms) {status}")


def bench_ram_usage(sizes: List[int]) -> None:
    """Measure peak RAM consumed for each scrollback size.

    Args:
        sizes: List of scrollback line counts.
    """
    print("\n=== RAM Usage ===")
    print(f"{'Lines':>10}  {'Peak RAM (MB)':>14}  {'Status':>10}")
    print("-" * 40)

    for n in sizes:
        gc.collect()
        tracemalloc.start()
        lines = _generate_lines(n)
        engine = s.SearchEngine(lines)
        _ = engine.search(_NEEDLE, s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        peak_mb = peak / (1024 * 1024)
        limit_mb = 50.0
        status = "✓ PASS" if peak_mb < limit_mb else "✗ FAIL"
        print(f"{n:>10,}  {peak_mb:>14.2f}  {status:>10}")
        del lines, engine


def bench_cache_speedup(n_lines: int = 100_000) -> None:
    """Show the cache speedup on repeated identical searches.

    Args:
        n_lines: Number of scrollback lines to use.
    """
    print(f"\n=== Cache Speedup ({n_lines:,} lines) ===")
    lines = _generate_lines(n_lines)
    engine = s.SearchEngine(lines)

    # Cold search.
    gc.collect()
    t0 = time.perf_counter()
    engine.search(_NEEDLE, s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE)
    cold_ms = (time.perf_counter() - t0) * 1000

    # Warm (cache hit).
    gc.collect()
    t0 = time.perf_counter()
    engine.search(_NEEDLE, s.SearchMode.LITERAL, s.CaseSensitivity.SENSITIVE)
    warm_ms = (time.perf_counter() - t0) * 1000

    print(f"  Cold search : {cold_ms:.3f} ms")
    print(f"  Warm search : {warm_ms:.3f} ms")
    if warm_ms > 0:
        print(f"  Speedup     : {cold_ms / warm_ms:.1f}×")


def bench_regex_vs_literal(n_lines: int = 50_000) -> None:
    """Compare regex and literal mode performance.

    Args:
        n_lines: Number of scrollback lines.
    """
    print(f"\n=== Regex vs Literal ({n_lines:,} lines) ===")
    lines = _generate_lines(n_lines)
    engine = s.SearchEngine(lines)

    for mode, label in [
        (s.SearchMode.LITERAL, "Literal"),
        (s.SearchMode.REGEX, "Regex  "),
    ]:
        engine._invalidate_cache()
        gc.collect()
        t0 = time.perf_counter()
        results = engine.search(_NEEDLE, mode, s.CaseSensitivity.SENSITIVE)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        print(f"  {label}: {elapsed_ms:>8.2f} ms  ({len(results)} matches)")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Run all benchmarks and print a summary."""
    print("=" * 60)
    print("  search.py Performance Benchmarks")
    print("  Python", sys.version.split()[0])
    print("=" * 60)

    SIZES = [1_000, 10_000, 50_000, 100_000]

    bench_search_speed(SIZES)
    bench_incremental_search(n_lines=10_000)
    bench_ram_usage(SIZES)
    bench_cache_speedup(n_lines=100_000)
    bench_regex_vs_literal(n_lines=50_000)

    print("\nDone.\n")


if __name__ == "__main__":
    main()