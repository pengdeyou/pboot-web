"""Profile the ASGI hot path of pboot and dump the top cumulative costs."""

from __future__ import annotations

import asyncio
import cProfile
import pstats
import sys

sys.argv = ["x", "1"]
import importlib.util  # noqa: E402
from pathlib import Path  # noqa: E402

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("asgi_bench", here / "asgi_bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(
    bench
)  # runs nothing heavy; the module's main() is under __main__


async def main() -> None:
    await bench.lifespan_up()
    scope = bench.make_scope("GET", "/json-async")
    for _ in range(50):
        await bench.call(scope, b"")
    profiler = cProfile.Profile()
    profiler.enable()
    for _ in range(int(sys.argv[1]) if False else 300):
        await bench.call(scope, b"")
    profiler.disable()
    profiler.dump_stats("/tmp/pboot-hot.prof")
    stats = pstats.Stats(profiler)
    stats.sort_stats("tottime").print_stats(28)


asyncio.run(main())
