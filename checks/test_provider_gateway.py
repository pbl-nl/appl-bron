"""Real PostgreSQL admission and real SDK error contracts; no provider network."""
import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
from dotenv import load_dotenv
import httpx
from openai import APIConnectionError, RateLimitError

from backend.provider_gateway import (
    Budget, PostgresCapacity, ProviderDeferred, ProviderGateway,
    failure_kind, retry_seconds,
)

ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env.local')
DSN=os.environ.get('BRON_DATABASE_URL')


def error(status=429,code='rate_limit_exceeded',headers=None):
    response=httpx.Response(status,headers=headers or {},request=httpx.Request('POST','https://fixture.test/v1/chat/completions'))
    return RateLimitError('Synthetic provider response',response=response,body={'code':code})


class ProviderErrorContracts(unittest.IsolatedAsyncioTestCase):
    def test_retry_after_supports_seconds_milliseconds_and_http_date(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.assertEqual(retry_seconds({'retry-after':'3'},99),3)
        self.assertEqual(retry_seconds({'retry-after-ms':'250'},99),.25)
        self.assertEqual(retry_seconds({'retry-after':'Thu, 01 Jan 2026 00:00:04 GMT'},99,now),4)
        self.assertEqual(retry_seconds({'retry-after':'bad'},99),99)

    async def test_credit_and_uncertain_transport_are_not_automatically_retried(self):
        for exception in (error(code='insufficient_quota'),APIConnectionError(request=httpx.Request('POST','https://fixture.test'))):
            capacity=SimpleNamespace(reserve=AsyncMock(return_value=0),waiting=AsyncMock(),event=AsyncMock(),observe=AsyncMock())
            gateway=ProviderGateway(SimpleNamespace(settings=SimpleNamespace()),capacity=capacity,sleep=AsyncMock())
            send=AsyncMock(side_effect=exception)
            with self.assertRaises(type(exception)):
                await gateway.call('https://fixture.test','model',10,send)
            self.assertEqual(send.await_count,1)
            gateway.sleep.assert_not_awaited()
        self.assertEqual(failure_kind(exception),'uncertain')

    async def test_successful_response_survives_optional_telemetry_failure(self):
        capacity=SimpleNamespace(reserve=AsyncMock(return_value=0),waiting=AsyncMock(),event=AsyncMock(),
            observe=AsyncMock(side_effect=RuntimeError('Synthetic telemetry outage')))
        gateway=ProviderGateway(SimpleNamespace(settings=SimpleNamespace()),capacity=capacity)
        send=AsyncMock(return_value=({'id':'known-result','usage':{'prompt_tokens':3}}, {'x-request-id':'request-1'}))
        result=await gateway.call('https://fixture.test','model',10,send)
        self.assertEqual((result['id'],result['_request_id']),('known-result','request-1'))
        self.assertEqual(send.await_count,1)

    async def test_interactive_retries_have_one_bounded_owner(self):
        capacity=SimpleNamespace(reserve=AsyncMock(return_value=0),waiting=AsyncMock(),event=AsyncMock(),observe=AsyncMock())
        gateway=ProviderGateway(SimpleNamespace(settings=SimpleNamespace()),capacity=capacity,sleep=AsyncMock(),jitter=lambda:0)
        send=AsyncMock(side_effect=error())
        with self.assertRaises(ProviderDeferred):
            await gateway.call('https://fixture.test','model',10,send)
        self.assertEqual(send.await_count,3)
        self.assertEqual(gateway.sleep.await_count,2)


@unittest.skipUnless(DSN,'A disposable PostgreSQL test database is required.')
class SharedCapacityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database='bron_capacity_test_'+uuid4().hex[:10]
        admin=await asyncpg.connect(DSN.rsplit('/',1)[0]+'/postgres')
        try: await admin.execute('CREATE DATABASE '+self.database)
        finally: await admin.close()
        database_url=DSN.rsplit('/',1)[0]+'/'+self.database
        self.pools=[await asyncpg.create_pool(database_url,min_size=1,max_size=4) for _ in range(2)]
        # Use the actual additive migration, so a changed table contract fails here.
        await self.pools[0].execute((ROOT/'backend/schema.sql').read_text(encoding='utf-8'))
        self.settings=SimpleNamespace(provider_default_rpm=600,provider_default_tpm=1000000,
            provider_headroom=1.,provider_fair_wait=.1,provider_quota_rules=[])
        self.stores=[SimpleNamespace(settings=self.settings,pool=pool) for pool in self.pools]
        self.gateways=[ProviderGateway(store) for store in self.stores]

    async def asyncTearDown(self):
        for pool in self.pools: await pool.close()
        admin=await asyncpg.connect(DSN.rsplit('/',1)[0]+'/postgres')
        try: await admin.execute('DROP DATABASE '+self.database)
        finally: await admin.close()

    async def test_independent_connections_share_aggregate_dispatch_budget(self):
        dispatch=[]
        async def send():
            dispatch.append(time.monotonic())
            # No controller transaction/advisory lock is held during transport.
            async with self.pools[0].acquire() as db,db.transaction():
                bucket=self.gateways[0].budgets('https://fixture.test','shared')[0].bucket
                await asyncio.wait_for(db.execute('SELECT pg_advisory_xact_lock(hashtextextended($1,71280336))',bucket),1)
            return {},{}
        await asyncio.gather(*(self.gateways[i%2].call('https://fixture.test','shared',1,send) for i in range(6)))
        gaps=[right-left for left,right in zip(dispatch,dispatch[1:])]
        self.assertTrue(all(gap>=.075 for gap in gaps),gaps)
        self.assertEqual(await self.pools[0].fetchval('SELECT count(*) FROM provider_attempts'),6)

    async def test_explicit_shared_model_group_is_enforced_for_different_models(self):
        self.settings.provider_quota_rules=[dict(endpoint='https://fixture.test',group='shared-family',rpm=600,tpm=1000000)]
        dispatch=[]
        async def send():
            dispatch.append(time.monotonic())
            return {},{}
        await asyncio.gather(self.gateways[0].call('https://fixture.test','model-a',1,send),
                             self.gateways[1].call('https://fixture.test','model-b',1,send))
        self.assertGreaterEqual(dispatch[1]-dispatch[0],.075)
        self.assertEqual(await self.pools[0].fetchval('SELECT count(*) FROM provider_capacity'),1)

    async def test_multiple_quota_budgets_are_reserved_together(self):
        capacity=PostgresCapacity(self.stores[0])
        await self.pools[0].execute("INSERT INTO provider_capacity(bucket,cooldown_until) VALUES('model',now()+interval '5 seconds')")
        budgets=[Budget('organisation',600,1000000),Budget('model',600,1000000)]
        before=await self.pools[0].fetchval('SELECT now()')
        self.assertGreater(await capacity.reserve(uuid4(),budgets,'query',1,1.,1.),0)
        state=await self.pools[0].fetchrow("SELECT next_request_at,next_token_at FROM provider_capacity WHERE bucket='organisation'")
        # The insertion's transaction timestamp is near now; no 100ms debit was
        # applied to the organisation while its model budget could not dispatch.
        self.assertLess((state['next_request_at']-before).total_seconds(),.05)
        self.assertEqual(state['next_request_at'],state['next_token_at'])

    async def test_chat_priority_gives_way_to_an_aged_report(self):
        capacity=PostgresCapacity(self.stores[0])
        budget=[Budget('fairness',100000,1000000)]
        report,chat=uuid4(),uuid4()
        await self.pools[0].execute('INSERT INTO provider_capacity(bucket) VALUES($1)','fairness')
        await self.pools[0].execute("INSERT INTO provider_waiters(id,buckets,purpose,expires_at) VALUES($1,$2,'ingestion',now()+interval '5 minutes')",report,['fairness'])
        # Set age explicitly instead of letting a 100ms scheduling delay turn
        # the fresh report into an aged one before the first assertion.
        self.assertEqual(await capacity.reserve(chat,budget,'query',1,1.,60.),0)
        await self.pools[0].execute("UPDATE provider_waiters SET created_at=now()-interval '2 minutes' WHERE id=$1",report)
        self.assertGreater(await capacity.reserve(uuid4(),budget,'query',1,1.,60.),0)
        await asyncio.sleep(.002)
        self.assertEqual(await capacity.reserve(report,budget,'ingestion',1,1.,60.),0)

    async def test_throttling_defers_report_and_cooldown_reaches_other_process(self):
        rejected=AsyncMock(side_effect=error(headers={'retry-after':'.25'}))
        with self.assertRaises(ProviderDeferred) as caught:
            await self.gateways[0].call('https://fixture.test','model',1,rejected,purpose='ingestion',defer=True)
        self.assertEqual(caught.exception.reason,'provider_retry')
        self.assertEqual(rejected.await_count,1)
        start=time.monotonic()
        sent=AsyncMock(return_value=({},{}))
        await self.gateways[1].call('https://fixture.test','model',1,sent)
        self.assertGreaterEqual(time.monotonic()-start,.20)
        outcomes=await self.pools[0].fetch('SELECT outcome FROM provider_attempts ORDER BY created_at')
        self.assertEqual([row['outcome'] for row in outcomes],['rate_limit','deferred_retry','complete'])

    async def test_cancelled_waiter_does_not_strand_capacity(self):
        gateway=self.gateways[0]
        budget=gateway.budgets('https://fixture.test','model')[0]
        await self.pools[0].execute("INSERT INTO provider_capacity(bucket,cooldown_until) VALUES($1,now()+interval '10 seconds')",budget.bucket)
        send=AsyncMock(return_value=({},{}))
        task=asyncio.create_task(gateway.call('https://fixture.test','model',1,send))
        while not await self.pools[0].fetchval('SELECT count(*) FROM provider_waiters'):
            await asyncio.sleep(.005)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError) as cancelled: await task
        self.assertFalse(cancelled.exception.provider_dispatched)
        send.assert_not_awaited()
        self.assertEqual(await self.pools[0].fetchval('SELECT count(*) FROM provider_waiters WHERE expires_at>now()'),0)
        await self.pools[0].execute('UPDATE provider_capacity SET cooldown_until=now()')
        await self.gateways[1].call('https://fixture.test','model',1,send)
        self.assertEqual(send.await_count,1)

    async def test_oversized_reservation_fails_without_network_or_permanent_queue(self):
        send=AsyncMock()
        with self.assertRaisesRegex(ValueError,'token budget'):
            await self.gateways[0].call('https://fixture.test','model',1000001,send)
        send.assert_not_awaited()
        self.assertEqual(await self.pools[0].fetchval('SELECT count(*) FROM provider_waiters WHERE expires_at>now()'),0)

    async def test_exhausted_response_headers_pause_following_dispatch(self):
        send=AsyncMock(return_value=({},dict({'x-ratelimit-remaining-tokens':'0','x-ratelimit-reset-tokens':'200ms'})))
        await self.gateways[0].call('https://fixture.test','model',1,send)
        start=time.monotonic()
        await self.gateways[1].call('https://fixture.test','model',1,AsyncMock(return_value=({},{})))
        self.assertGreaterEqual(time.monotonic()-start,.16)


if __name__=='__main__': unittest.main()
