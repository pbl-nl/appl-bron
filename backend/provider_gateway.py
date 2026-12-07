"""Shared provider pacing. PostgreSQL owns capacity; network calls own no locks.

Quota rules are explicit administration, not guesses about an API key. Without
rules, all credentials conservatively share an endpoint/model bucket. Successful
responses and billing belong to the caller; this module stores only timings and
provider error categories, never prompts, responses or credentials.
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import logging
import math
import random
import re
import time
from uuid import UUID, uuid4

from openai import APIConnectionError, APITimeoutError


class ProviderDeferred(Exception):
    def __init__(self, retry_after, reason='capacity'):
        # LightRAG may reconstruct an exception with only a prefixed message.
        # Its original signal is retained by ingestion; never parse that text.
        try: self.retry_after = max(.1, float(retry_after))
        except (TypeError,ValueError): self.retry_after=2.
        self.reason = reason
        self.next_run_at = datetime.now(timezone.utc) + timedelta(seconds=self.retry_after)
        super().__init__('Provider capacity is temporarily unavailable.')


class InvalidProviderResult(ValueError):
    def __init__(self,response,message='Provider returned an unusable response.'):
        self.response=response if isinstance(response,dict) else {}
        super().__init__(message)


def validate_response(endpoint,body,response):
    """Only structurally usable paid results may become reusable checkpoints."""
    if endpoint=='/embeddings':
        rows=response.get('data') or []
        dimensions=body.get('dimensions',1536)
        try:
            valid=(len(rows)==len(body['input'])
                and sorted(row['index'] for row in rows)==list(range(len(rows)))
                and all(len(row['embedding'])==dimensions and all(
                    isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
                    for value in row['embedding']) for row in rows))
        except (KeyError,TypeError,ValueError): valid=False
        if not valid:
            raise InvalidProviderResult(response,'Embedding API returned incompatible vectors; BRON requires 1536 finite dimensions per input.')
    elif endpoint=='/chat/completions':
        try: answer=response['choices'][0]['message']['content']
        except (KeyError,IndexError,TypeError): answer=None
        if not isinstance(answer,str) or not answer.strip():
            raise InvalidProviderResult(response,'Provider returned no answer.')


def failure_kind(error):
    code = getattr(error, 'code', None)
    kind = getattr(error, 'type', None)
    if not isinstance(code,str): code=None
    if not isinstance(kind,str): kind=None
    status = getattr(error, 'status_code', None)
    if code in {'insufficient_quota', 'credit_balance_exhausted',
                'organization_usage_limit_exceeded', 'organization_spend_limit_exceeded',
                'project_spend_limit_exceeded'} or kind == 'insufficient_quota':
        return 'quota'
    if status in {401, 403}: return 'authentication'
    if status == 429: return 'rate_limit'
    if status is not None and status >= 500: return 'transient'
    if isinstance(error, (APIConnectionError, APITimeoutError, TimeoutError)):
        return 'uncertain'
    if status is not None and 400 <= status < 500: return 'invalid_request'
    return 'unknown'


def retry_seconds(headers, fallback, now=None):
    """Respect both standard Retry-After forms and the SDK's millisecond header."""
    headers = headers or {}
    try:
        if headers.get('retry-after-ms') is not None:
            return max(0., float(headers['retry-after-ms']) / 1000)
        value = headers.get('retry-after')
        if value is not None:
            try: return max(0., float(value))
            except ValueError:
                instant = parsedate_to_datetime(value)
                return max(0., (instant - (now or datetime.now(timezone.utc))).total_seconds())
    except (ValueError, TypeError, OverflowError):
        pass
    return fallback


def reset_seconds(value):
    """Provider duration headers use values such as 250ms, 1s or 1m2s."""
    parts=re.findall(r'(\d+(?:\.\d+)?)(ms|s|m|h)',str(value or ''))
    return sum(float(amount)*{'ms':.001,'s':1,'m':60,'h':3600}[unit] for amount,unit in parts)


@dataclass(frozen=True)
class Budget:
    bucket: str
    rpm: int
    tpm: int
    explicit: bool = False


class PostgresCapacity:
    def __init__(self, store): self.store = store

    async def reserve(self, identifier, budgets, purpose, tokens, headroom, fairness):
        """Admit immediately or return a delay. Never reserve while sleeping."""
        budgets=sorted(budgets,key=lambda budget:budget.bucket)
        buckets = [budget.bucket for budget in budgets]
        async with self.store.pool.acquire() as db, db.transaction():
            for bucket in buckets:
                await db.execute('SELECT pg_advisory_xact_lock(hashtextextended($1,71280336))', bucket)
                await db.execute('INSERT INTO provider_capacity(bucket) VALUES($1) ON CONFLICT DO NOTHING', bucket)
            await db.execute('''INSERT INTO provider_waiters(id,buckets,purpose,expires_at)
                VALUES($1,$2,$3,clock_timestamp()+interval '3 seconds') ON CONFLICT(id)
                DO UPDATE SET expires_at=excluded.expires_at,buckets=excluded.buckets''', identifier, buckets, purpose)
            # Transaction now() may predate time spent acquiring another
            # process's lock; admission must use the clock after those locks.
            now = await db.fetchval('SELECT clock_timestamp()')
            wait = 0.
            rates = []
            for budget in budgets:
                row = await db.fetchrow('SELECT * FROM provider_capacity WHERE bucket=$1', budget.bucket)
                first = await db.fetchval('''SELECT id FROM provider_waiters
                    WHERE $1=ANY(buckets) AND expires_at>clock_timestamp()
                    ORDER BY CASE WHEN purpose='ingestion' AND created_at<=clock_timestamp()-$2*interval '1 second' THEN 0
                        WHEN purpose<>'ingestion' THEN 1 ELSE 2 END,created_at,id LIMIT 1''', budget.bucket, fairness)
                if first != identifier: wait = max(wait, .2)
                wait = max(wait, (max(row['next_request_at'], row['next_token_at'], row['cooldown_until']) - now).total_seconds())
                rpm = row['observed_rpm'] or budget.rpm
                tpm = row['observed_tpm'] or budget.tpm
                if budget.explicit: rpm, tpm = min(rpm, budget.rpm), min(tpm, budget.tpm)
                if tokens > tpm:
                    raise ValueError('This request exceeds the configured provider token budget.')
                rates.append((budget.bucket, 60 / (rpm * headroom), 60 * tokens / (tpm * headroom)))
            if wait > 0: return wait
            for bucket, requests, token_time in rates:
                await db.execute('''UPDATE provider_capacity SET next_request_at=clock_timestamp()+$2*interval '1 second',
                    next_token_at=clock_timestamp()+$3*interval '1 second' WHERE bucket=$1''', bucket, requests, token_time)
            await db.execute('DELETE FROM provider_waiters WHERE id=$1', identifier)
            return 0.

    async def waiting(self, identifier):
        # Keep the age of a deferred report for fairness, without a sleeping or
        # stopped worker blocking active callers. Dead entries are housekeeping.
        await self.store.pool.execute('UPDATE provider_waiters SET expires_at=now() WHERE id=$1', identifier)
        await self.store.pool.execute("DELETE FROM provider_waiters WHERE expires_at<now()-interval '1 day'")

    async def observe(self, budgets, headers, cooldown=0.):
        def positive(name):
            try:
                value = int(headers.get(name, 0))
                return value if value > 0 else None
            except (ValueError, TypeError): return None
        rpm, tpm = positive('x-ratelimit-limit-requests'), positive('x-ratelimit-limit-tokens')
        for unit in ('requests','tokens'):
            if str(headers.get('x-ratelimit-remaining-'+unit))=='0':
                cooldown=max(cooldown,reset_seconds(headers.get('x-ratelimit-reset-'+unit)))
        async with self.store.pool.acquire() as db, db.transaction():
            for budget in budgets:
                await db.execute('''UPDATE provider_capacity SET
                    cooldown_until=greatest(cooldown_until,now()+$2*interval '1 second'),
                    observed_rpm=LEAST($3,observed_rpm),observed_tpm=LEAST($4,observed_tpm)
                    WHERE bucket=$1''', budget.bucket, cooldown, rpm, tpm)

    async def event(self, **values):
        await self.store.pool.execute('''INSERT INTO provider_attempts
            (id,operation_id,endpoint,model,purpose,stage,outcome,request_id,queue_ms,provider_ms,estimated_tokens)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)''', uuid4(), values['operation'],
            values['endpoint'], values['model'], values['purpose'], values['stage'], values['outcome'],
            values.get('request_id'), round(values['queue_seconds'] * 1000),
            round(values['provider_seconds'] * 1000), values['tokens'])


class ProviderGateway:
    def __init__(self, store, *, capacity=None, sleep=asyncio.sleep,
                 clock=time.monotonic, jitter=random.random):
        self.settings = store.settings
        self.capacity = capacity if capacity is not None else PostgresCapacity(store)
        self.sleep, self.clock, self.jitter = sleep, clock, jitter

    def budgets(self, base, model):
        base = base.rstrip('/')
        selected = {}
        for rule in getattr(self.settings, 'provider_quota_rules', []):
            if rule.get('endpoint', base).rstrip('/') != base or rule.get('model', '*') not in {'*', model}:
                continue
            name = 'configured:' + str(rule['group'])
            budget = Budget(name, int(rule['rpm']), int(rule['tpm']), True)
            previous = selected.get(name)
            if previous: budget = Budget(name, min(previous.rpm, budget.rpm), min(previous.tpm, budget.tpm), True)
            selected[name] = budget
        if not selected:
            name = hashlib.sha256((base + '\n' + model).encode()).hexdigest()
            selected[name] = Budget(name, getattr(self.settings, 'provider_default_rpm', 120),
                                    getattr(self.settings, 'provider_default_tpm', 300000))
        return sorted(selected.values(), key=lambda budget: budget.bucket)

    async def call(self, base, model, tokens, send, *, operation=None,
                   purpose='query', stage='llm', request_id=None, defer=False):
        budgets = self.budgets(base, model)
        identifier = request_id or uuid4()
        if not isinstance(identifier, UUID): identifier = UUID(str(identifier))
        headroom = getattr(self.settings, 'provider_headroom', .9)
        fairness = getattr(self.settings, 'provider_fair_wait', 5.)
        start = self.clock()
        queue_time = 0.
        attempts = 0
        async def event(outcome,elapsed=0.,response_id=None):
            try:
                async with asyncio.timeout(2):
                    await self.capacity.event(operation=operation,endpoint=base,model=model,purpose=purpose,
                        stage=stage,outcome=outcome,request_id=response_id,queue_seconds=queue_time,
                        provider_seconds=elapsed,tokens=tokens)
            except Exception as metrics_error:
                logging.getLogger(__name__).warning('Provider timing unavailable: %s',type(metrics_error).__name__)
        while True:
            queued = self.clock()
            try:
                while True:
                    delay = await self.capacity.reserve(identifier, budgets, purpose, tokens, headroom, fairness)
                    if delay <= 0: break
                    if defer and delay > 2:
                        raise ProviderDeferred(delay)
                    if self.clock() + delay - start > 45:
                        raise ProviderDeferred(delay)
                    await self.sleep(min(delay, .5))
            except BaseException as error:
                error.provider_dispatched=False
                queue_time+=self.clock()-queued
                if isinstance(error,ProviderDeferred): await event('deferred_capacity')
                try: await asyncio.shield(self.capacity.waiting(identifier))
                except Exception as cleanup_error:
                    logging.getLogger(__name__).warning('Provider waiter cleanup unavailable: %s',type(cleanup_error).__name__)
                raise
            queue_time += self.clock() - queued
            sent = self.clock()
            attempts += 1
            try:
                # A reservation is consumed on dispatch. Never refund a request
                # whose provider outcome might be unknown, even after cancellation.
                response, headers = await send()
            except BaseException as error:
                if getattr(error,'provider_dispatched',None) is None: error.provider_dispatched=True
                headers = getattr(getattr(error, 'response', None), 'headers', {})
                kind = 'cancelled' if isinstance(error, asyncio.CancelledError) else failure_kind(error)
                await asyncio.shield(event(kind,self.clock()-sent,headers.get('x-request-id')))
                # Timeouts/connection loss may already have cost money: preserve
                # that uncertainty and let explicit recovery decide, never retry it.
                if kind not in {'rate_limit', 'transient'}: raise
                delay = retry_seconds(headers, min(30., 2 ** attempts + self.jitter()))
                try: await self.capacity.observe(budgets, headers, delay)
                except Exception as metrics_error:
                    logging.getLogger(__name__).warning('Provider cooldown update unavailable: %s',type(metrics_error).__name__)
                if defer or attempts >= 3 or self.clock() + delay - start > 45:
                    await event('deferred_retry')
                    raise ProviderDeferred(delay, 'provider_retry') from error
                await self.sleep(delay)
                continue
            elapsed = self.clock() - sent
            response['_request_id'] = headers.get('x-request-id')
            response['_bron'] = {'queue_seconds': queue_time, 'provider_seconds': elapsed, 'attempts': attempts}
            try:
                async with asyncio.timeout(2):
                    await self.capacity.observe(budgets, headers)
                    await event('complete',elapsed,headers.get('x-request-id'))
            except asyncio.CancelledError:
                # Let the caller persist a known response before honoring stop.
                response['_bron']['cancel_requested']=True
            except Exception as metrics_error:
                logging.getLogger(__name__).warning('Provider timing unavailable: %s',type(metrics_error).__name__)
            return response
