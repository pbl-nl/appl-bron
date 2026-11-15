"""Warm-process LightRAG overlap measurement with synthetic provider latency.

Run ``python -B -m checks.benchmark_ingestion_workers``. No network/database
calls. This measures process isolation and available concurrency, not provider
throughput, user chat latency or production cost.
"""
import argparse
import asyncio
import json
import logging
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'BRON_BENCHMARK '


def emit(value):
    print(PREFIX + json.dumps(value), flush=True)


def receive(process):
    for line in process.stdout:
        if line.startswith(PREFIX):
            return json.loads(line[len(PREFIX):])
    raise RuntimeError('Synthetic ingestion worker exited without a result.')


def worker():
    # LightRAG parses process arguments during import.
    sys.argv = ['synthetic-ingestion-worker']
    from checks.benchmark_ingestion import run_ingestion
    logging.getLogger('lightrag').setLevel(logging.CRITICAL)

    async def run():
        await run_ingestion(entities=2, latency=0)
        emit({'ready': True})
        for line in sys.stdin:
            config = json.loads(line)
            started = perf_counter()
            result = await run_ingestion(**config)
            result.pop('progress', None)
            emit({'started': started, 'finished': perf_counter(), **result})
    asyncio.run(run())


def measure(count, entities, latency):
    processes = []
    try:
        for _ in range(count):
            processes.append(subprocess.Popen(
                [sys.executable, '-B', '-m', 'checks.benchmark_ingestion_workers', '--worker'],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding='utf-8',
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)))
        for process in processes:
            if receive(process) != {'ready': True}:
                raise RuntimeError('Synthetic worker did not initialize.')
        payload = json.dumps({'entities': entities, 'latency': latency}) + '\n'
        started = perf_counter()
        results = []
        if count == 1:
            for _ in range(2):
                processes[0].stdin.write(payload); processes[0].stdin.flush()
                results.append(receive(processes[0]))
        else:
            for process in processes:
                process.stdin.write(payload); process.stdin.flush()
            results = [receive(process) for process in processes]
        elapsed = perf_counter() - started
        if any(result.get('status', [None])[0] != 'complete' for result in results):
            raise RuntimeError('A synthetic report failed to produce a complete index.')
        overlap = max(0, min(result['finished'] for result in results)
                      - max(result['started'] for result in results))
        return {'seconds': round(elapsed, 3), 'overlap_seconds': round(overlap, 3),
                'reports': results}
    finally:
        from backend.ingestion_worker import stop_process
        for process in processes:
            stop_process(process)
            process.stdout.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entities', type=int, default=96)
    parser.add_argument('--latency', type=float, default=.2)
    args = parser.parse_args()
    if not 2 <= args.entities <= 2000 or not 0 <= args.latency <= 1:
        parser.error('Use 2..2000 entities and 0..1 seconds of simulated latency.')
    sequential = measure(1, args.entities, args.latency)
    parallel = measure(2, args.entities, args.latency)
    fingerprints = {row['fingerprint'] for arm in (sequential, parallel) for row in arm['reports']}
    if len(fingerprints) != 1 or parallel['overlap_seconds'] <= 0:
        raise SystemExit('Parallel processing failed isolation or equivalent-index checks.')
    print(json.dumps({'evidence': 'offline synthetic latency; warm processes',
                      'sequential': sequential, 'parallel': parallel,
                      'same_index': True,
                      'speed_ratio': round(sequential['seconds'] / parallel['seconds'], 2)}, indent=2))


if __name__ == '__main__':
    if sys.argv[1:] == ['--worker']:
        worker()
    else:
        main()
