"""Isolated ingestion workers owned by the API process, including on Windows."""
import asyncio
from dataclasses import asdict
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger(__name__)


def stop_process(process, timeout=15):
    """Close the ownership pipe first; kill only this child tree if it hangs."""
    if process.stdin:
        try:
            process.stdin.close()
        except OSError:
            pass
    try:
        process.wait(timeout=timeout)
        return
    except subprocess.TimeoutExpired:
        pass
    if os.name == 'nt':
        # Python's Windows venv executable may redirect to another interpreter.
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=10)
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


class IngestionWorkers:
    """A bounded process pool; PostgreSQL remains the job/lease authority."""
    def __init__(self, settings, *, popen=None, restart_delay=1, poll_interval=.5):
        self.settings = settings
        self._popen = popen or subprocess.Popen
        self._restart_delay = restart_delay
        self._poll_interval = poll_interval
        self._stop = asyncio.Event()
        self.tasks = []
        self.processes = {}

    def start(self):
        if self.tasks:
            raise RuntimeError('Ingestion workers already started.')
        count = self.settings.ingestion_workers
        if not isinstance(count, int) or not 1 <= count <= 8:
            raise ValueError('Invalid ingestion process count.')
        self.tasks = [asyncio.create_task(self._run(index)) for index in range(count)]

    async def _pause(self, seconds):
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    async def _run(self, index):
        delay = self._restart_delay
        while not self._stop.is_set():
            process = None
            started = time.monotonic()
            try:
                process = self._popen(
                    [sys.executable, '-B', '-m', 'backend.ingestion_worker'], cwd=ROOT,
                    stdin=subprocess.PIPE, text=True, encoding='utf-8',
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                self.processes[index] = process
                # Configuration/credentials never appear in arguments or files.
                process.stdin.write(json.dumps(asdict(self.settings), default=str) + '\n')
                process.stdin.flush()
                while process.poll() is None and not self._stop.is_set():
                    await self._pause(self._poll_interval)
                if not self._stop.is_set():
                    LOG.warning('Ingestion process %s exited; restarting.', index + 1)
            except Exception as exc:
                LOG.warning('Ingestion process %s unavailable: %s', index + 1, type(exc).__name__)
            finally:
                if process is not None:
                    await asyncio.to_thread(stop_process, process)
                self.processes.pop(index, None)
            if time.monotonic() - started > 60:
                delay = self._restart_delay
            await self._pause(delay)
            delay = min(30, max(self._restart_delay, delay * 2))

    async def close(self):
        self._stop.set()
        await asyncio.gather(*self.tasks)
        self.tasks.clear()


def watch_control(control, loop, stop, finished):
    """EOF also means a crashed parent; never leave an unowned worker alive."""
    try:
        for command in control:
            if command.strip() == 'stop':
                break
    finally:
        try:
            loop.call_soon_threadsafe(stop.set)
        except RuntimeError:
            return  # The event loop already completed shutdown.
        # A blocked provider/storage must not strand an orphan after parent loss.
        if not finished.wait(20):
            os._exit(1)


async def serve(settings, control):
    from .store import Store
    from .ingestion import Ingestion
    from lightrag.kg.shared_storage import initialize_share_data, initialize_pipeline_status

    stop, finished = asyncio.Event(), threading.Event()
    watcher = threading.Thread(target=watch_control,
                               args=(control, asyncio.get_running_loop(), stop, finished), daemon=True)
    watcher.start()
    store = Store(settings)
    ingestion = Ingestion(store)
    try:
        await store.open(pool_size=4, migrate=False)
        initialize_share_data()
        await initialize_pipeline_status()
        if not stop.is_set():
            ingestion.start(workers=1)
            await stop.wait()
    finally:
        try:
            await ingestion.close()
            await store.close()
        finally:
            finished.set()


def main():
    from .config import Settings
    try:
        line = sys.stdin.readline(1_000_001)
        if not line or len(line) > 1_000_000:
            raise ValueError('Missing worker configuration.')
        values = json.loads(line)
        values['data_dir'] = Path(values['data_dir'])
        asyncio.run(serve(Settings(**values), sys.stdin))
    except Exception as exc:
        # Raw configuration and provider exceptions can contain credentials.
        LOG.error('Ingestion worker stopped: %s', type(exc).__name__)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
