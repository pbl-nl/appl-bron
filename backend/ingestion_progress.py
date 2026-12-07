"""Bounded per-job progress, without retaining source text or upstream messages.

LightRAG's global pipeline log is not a user-facing API. Only recognized numeric
events from this job's task context are projected into its authorized job row.
The heartbeat is intentionally separate: a renewed lease is not proof of work.
"""
import asyncio
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
import logging
import re


PHASES = frozenset({'reading', 'extracting', 'entities', 'relations', 'embedding', 'saving', 'complete', 'failed'})
UNITS = frozenset({'fragments', 'entities', 'relations', 'vectors'})
MAX_EVENTS = 12
MAX_COUNT = 10_000_000
_ORDER = {phase: index for index, phase in enumerate(
    ('reading', 'extracting', 'entities', 'relations', 'embedding', 'saving', 'complete', 'failed'))}
_current = ContextVar('bron_ingestion_progress', default=None)
_CHUNK = re.compile(r'^Chunk (\d+) of (\d+) extracted \d+ Ent \+ \d+ Rel [^\r\n]+$')
_MERGE = re.compile(r'^Phase ([12]): Processing (\d+) (entities|relations) from [^\r\n]+ \(async: \d+\)$')


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.isoformat() if parsed.tzinfo is not None else None
    except ValueError:
        return None


def _number(value):
    return value if type(value) is int and 0 <= value <= MAX_COUNT else None


def _counts(value, phase):
    total, current = _number(value.get('total')), _number(value.get('current'))
    unit = {'extracting': 'fragments', 'entities': 'entities', 'relations': 'relations', 'embedding': 'vectors'}.get(phase)
    # Only fragment extraction and our vector flush report completed counts.
    # Merge events report a total; never infer percentages for those phases.
    if phase not in {'extracting', 'embedding'} or total is None or current is None or current > total:
        current = None
    if unit is None:
        total = None
    return {'current': current, 'total': total, 'unit': unit}


def public_progress(value):
    """Allowlist every nested field before a stored job reaches regular users."""
    if not isinstance(value, dict) or type(value.get('version')) is not int or value.get('version') != 1:
        return {}
    phase = value.get('phase')
    if not isinstance(phase, str) or phase not in PHASES or not (started := _timestamp(value.get('started_at'))):
        return {}
    events = []
    raw_events = value.get('events')
    if isinstance(raw_events, list):
        for event in raw_events[-MAX_EVENTS:]:
            if (not isinstance(event, dict) or not isinstance(event.get('phase'), str)
                    or event.get('phase') not in PHASES):
                continue
            if at := _timestamp(event.get('at')):
                events.append({'phase': event['phase'], 'at': at, **_counts(event, event['phase'])})
    return {'version': 1, 'phase': phase, **_counts(value, phase),
            'started_at': started, 'last_activity_at': _timestamp(value.get('last_activity_at')),
            'finished_at': _timestamp(value.get('finished_at')) if phase in {'complete', 'failed'} else None,
            'events': events}


def note_activity():
    """Call only after actual ingestion work, e.g. a completed provider request."""
    if recorder := _current.get():
        recorder.activity()


class _ProgressHandler(logging.Handler):
    def __init__(self, recorder):
        super().__init__(level=logging.INFO)
        self.recorder = recorder

    def emit(self, record):
        if _current.get() is not self.recorder:
            return
        # Parse transiently. Neither the raw message nor any of its names,
        # paths, prompts or error strings are retained in the progress data.
        try:
            self.recorder.observe(record.getMessage())
        except Exception:
            pass  # Optional progress reporting must never stop ingestion.


class IngestionProgress:
    def __init__(self, store, job, *, interval=1.0, clock=None):
        self.store, self.job = store, job
        self.interval = interval
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.data = {}
        self.revision = self.persisted = 0
        self.accepting = False
        self.handler = _ProgressHandler(self)
        self.flush_lock = asyncio.Lock()
        self.task = None
        self.token = None
        self.warned = False
        self.resuming = False

    def now(self):
        return self.clock().isoformat()

    def _dispatch(self, callback, *args):
        if not self.accepting:
            return
        try:
            same_loop = asyncio.get_running_loop() is self.loop
        except RuntimeError:
            same_loop = False
        if same_loop:
            callback(*args)
        else:
            self.loop.call_soon_threadsafe(callback, *args)

    def activity(self):
        self._dispatch(self._activity)

    def _activity(self):
        if self.accepting and self.data.get('phase') not in {'complete', 'failed'}:
            self.data['last_activity_at'] = self.now()
            self.revision += 1

    def set_phase(self, phase, current=None, total=None):
        if phase not in PHASES:
            raise ValueError('Unknown ingestion progress phase.')
        self._dispatch(self._phase, phase, current, total)

    def _phase(self, phase, current, total):
        if not self.accepting or self.data.get('phase') in {'complete', 'failed'}:
            return
        if self.resuming and _ORDER[phase] < _ORDER.get(self.data.get('phase'), 0):
            return
        at = self.now()
        values = _counts({'current': current, 'total': total}, phase)
        # Completed chunk/vector events can arrive from parallel tasks. A delayed
        # event must not move the visible counter backwards.
        if phase == self.data.get('phase') and phase in {'extracting', 'embedding'} and values['current'] is not None:
            if (self.data.get('total') == values['total'] and self.data.get('current') is not None
                    and values['current'] < self.data['current']):
                return
        self.data.update(phase=phase, **values, last_activity_at=at)
        event = {'phase': phase, 'at': at, **values}
        events = self.data['events']
        if events and events[-1]['phase'] == phase:
            events[-1] = event
        else:
            events.append(event)
        self.data['events'] = events[-MAX_EVENTS:]
        self.revision += 1

    def observe(self, message):
        if len(message) > 16_384:
            return
        if match := _CHUNK.fullmatch(message):
            self.set_phase('extracting', int(match[1]), int(match[2]))
        elif match := _MERGE.fullmatch(message):
            if (match[1], match[3]) in {('1', 'entities'), ('2', 'relations')}:
                self.set_phase(match[3], total=int(match[2]))

    def finish(self, phase):
        if phase not in {'complete', 'failed'}:
            raise ValueError('Invalid terminal ingestion phase.')
        if self.data.get('phase') in {'complete', 'failed'}:
            return
        self.set_phase(phase)
        if self.accepting:
            self.data['finished_at'] = self.now()
            self.revision += 1

    def pause(self):
        # A cancellation is resumable; no false completion or activity event.
        self.accepting = False

    async def flush(self):
        async with self.flush_lock:
            if self.persisted == self.revision:
                return
            revision, payload = self.revision, public_progress(deepcopy(self.data))
            try:
                await asyncio.wait_for(self.store.pool.execute(
                    "UPDATE jobs SET progress=$3::jsonb,phase=$4 WHERE id=$1 AND worker_id=$2 "
                    "AND status IN ('processing','complete','failed')",
                    self.job['id'], self.job['worker_id'], payload, payload.get('phase')), timeout=3)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not self.warned:
                    logging.getLogger(__name__).warning('Ingestion progress write unavailable: %s', type(exc).__name__)
                    self.warned = True
            else:
                self.persisted = revision

    async def _persist(self):
        while True:
            await asyncio.sleep(self.interval)
            await self.flush()

    async def __aenter__(self):
        self.loop = asyncio.get_running_loop()
        self.accepting = True
        previous = public_progress(self.job.get('progress'))
        self.resuming = bool(previous and previous['phase'] not in {'complete', 'failed'})
        self.data = previous if self.resuming else {
            'version': 1, 'started_at': self.now(), 'last_activity_at': None,
            'finished_at': None, 'events': []}
        self.token = _current.set(self)
        logging.getLogger('lightrag').addHandler(self.handler)
        try:
            if not self.resuming: self.set_phase('reading')
            await self.flush()
            self.task = asyncio.create_task(self._persist())
        except BaseException:
            self.accepting = False
            logging.getLogger('lightrag').removeHandler(self.handler)
            _current.reset(self.token)
            raise
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        self.accepting = False
        logging.getLogger('lightrag').removeHandler(self.handler)
        if self.token is not None:
            _current.reset(self.token)
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self.flush()
