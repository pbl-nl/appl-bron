"""Real child-process ownership, restart and shutdown tests; no API or database."""
import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from backend.ingestion_worker import IngestionWorkers, ROOT, watch_control


@dataclass
class WorkerSettings:
    marker: str
    ingestion_workers: int = 2
    crash_once: bool = False


async def control_fixture():
    config = json.loads(sys.stdin.readline())
    root = Path(config['marker'])
    if config.get('crash_once') and not (root / 'crashed').exists():
        (root / 'crashed').write_text(str(os.getpid()))
        return 7
    stop, finished = asyncio.Event(), threading.Event()
    threading.Thread(target=watch_control,
                     args=(sys.stdin, asyncio.get_running_loop(), stop, finished), daemon=True).start()
    (root / f'{os.getpid()}.ready').write_text('ready')
    try:
        await stop.wait()
        (root / f'{os.getpid()}.stopped').write_text('stopped')
    finally:
        finished.set()
    return 0


class WorkerProcessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.children = []
        self.pool = None

    def spawn(self, command, **kwargs):
        # Exercise the production supervisor with a synthetic control-only child.
        command = [sys.executable, '-B', '-m', 'checks.test_ingestion_workers', '--fixture']
        process = subprocess.Popen(command, **kwargs, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.children.append(process)
        return process

    async def until(self, predicate):
        async def wait():
            while not predicate():
                await asyncio.sleep(.025)
        await asyncio.wait_for(wait(), timeout=10)

    async def asyncTearDown(self):
        if self.pool:
            await self.pool.close()
        for process in self.children:
            if process.poll() is None:
                if process.stdin:
                    process.stdin.close()
                await asyncio.to_thread(process.wait, timeout=5)
        self.temp.cleanup()

    async def test_two_owned_children_stop_cleanly_without_replacement(self):
        self.pool = IngestionWorkers(WorkerSettings(str(self.root)), popen=self.spawn, poll_interval=.025)
        self.pool.start()
        await self.until(lambda: len(list(self.root.glob('*.ready'))) == 2)
        self.assertEqual(len({p.pid for p in self.children}), 2)
        self.assertTrue(all(p.poll() is None for p in self.children))
        await self.pool.close()
        self.assertEqual(len(list(self.root.glob('*.stopped'))), 2)
        self.assertTrue(all(p.returncode == 0 for p in self.children))
        self.assertEqual(len(self.children), 2)
        self.assertFalse(self.pool.processes)

    async def test_crashed_child_is_replaced_and_replacement_is_owned(self):
        self.pool = IngestionWorkers(WorkerSettings(str(self.root), 1, True), popen=self.spawn,
                                     poll_interval=.025, restart_delay=.025)
        self.pool.start()
        await self.until(lambda: len(list(self.root.glob('*.ready'))) == 1)
        self.assertEqual(len(self.children), 2)
        self.assertEqual(self.children[0].returncode, 7)
        self.assertIsNone(self.children[1].poll())
        await self.pool.close()
        self.assertEqual(self.children[1].returncode, 0)
        self.assertEqual(len(list(self.root.glob('*.stopped'))), 1)

    async def test_lost_parent_pipe_stops_the_child_without_stop_command(self):
        process = self.spawn([], cwd=ROOT, stdin=subprocess.PIPE, text=True, encoding='utf-8',
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        process.stdin.write(json.dumps({'marker': str(self.root)}) + '\n')
        process.stdin.flush()
        await self.until(lambda: bool(list(self.root.glob('*.ready'))))
        process.stdin.close()  # Equivalent to the owning process disappearing.
        await asyncio.to_thread(process.wait, timeout=5)
        self.assertEqual(process.returncode, 0)
        # A Windows venv redirector has a different PID from its interpreter.
        ready = {path.stem for path in self.root.glob('*.ready')}
        self.assertEqual(ready, {path.stem for path in self.root.glob('*.stopped')})


if __name__ == '__main__':
    if sys.argv[1:] == ['--fixture']:
        raise SystemExit(asyncio.run(control_fixture()))
    unittest.main()
