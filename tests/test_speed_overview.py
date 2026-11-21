"""T-083: the agents load without freezing the server, and the ADK session store on Neon reuses its connections."""
import asyncio
import threading
import time
import unittest
from unittest import mock

from backend import analysis_service


class LoadOffTheLoopTest(unittest.TestCase):
    def test_loading_the_agents_never_blocks_the_event_loop(self):
        def slow_import():  # stands in for importing google-adk and litellm, which takes 10 s or more
            time.sleep(0.6)
            return "run_manager"

        async def scenario():
            ticks = 0

            async def ticker():  # what the live socket and the API need: the loop keeps turning
                nonlocal ticks
                while True:
                    await asyncio.sleep(0.05)
                    ticks += 1

            beat = asyncio.create_task(ticker())
            loaded = await analysis_service.load_runner()
            beat.cancel()
            return loaded, ticks

        with mock.patch.object(analysis_service, "_load_runner", side_effect=slow_import):
            loaded, ticks = asyncio.run(scenario())
        self.assertEqual(loaded, "run_manager")
        self.assertGreaterEqual(ticks, 5)  # negative: done on the loop itself, the ticker would not have run at all

    def test_the_warm_up_loads_the_agents_in_a_background_thread(self):
        seen = threading.Event()
        where = []

        def load():
            where.append(threading.current_thread().name)
            seen.set()

        with mock.patch.object(analysis_service, "_load_runner", side_effect=load):
            analysis_service.warm_up()
            self.assertTrue(seen.wait(5))
        self.assertEqual(where, ["agents-warm-up"])

    def test_negative_a_failed_warm_up_is_logged_and_not_raised(self):
        done = threading.Event()

        def broken():
            done.set()
            raise analysis_service.AgentUnavailable("Analysis Agent is unavailable: ImportError: x")

        with mock.patch.object(analysis_service, "_load_runner", side_effect=broken), \
                self.assertLogs("backend.analysis_service", level="WARNING") as logs:
            analysis_service.warm_up()
            self.assertTrue(done.wait(5))
            for _ in range(50):  # the warning is written just after the call returns
                if logs.records:
                    break
                time.sleep(0.02)
        self.assertIn("Analysis Agent is unavailable", logs.output[0])


class PooledSessionStoreTest(unittest.TestCase):
    def test_the_neon_session_store_keeps_a_small_pool_replaced_before_neon_suspends(self):
        from sqlalchemy.pool import NullPool, QueuePool

        from agents import runner
        # creating the engine opens no connection, so this never reaches a database
        service = runner.session_service("postgresql://u:p@example.invalid/db?sslmode=require")
        pool = service.db_engine.sync_engine.pool
        self.assertIsInstance(pool, QueuePool)
        self.assertNotIsInstance(pool, NullPool)  # negative: a new SSL connection per read was the ~30 s per run
        self.assertEqual((pool.size(), pool._max_overflow, pool._recycle), (2, 3, 240))
        self.assertLess(pool._recycle, 300)  # Neon suspends an idle database after 5 minutes and drops its connections
        asyncio.run(service.db_engine.dispose())

    def test_a_connection_left_idle_is_replaced_instead_of_trusted(self):
        from sqlalchemy import event, exc

        from agents import runner
        service = runner.session_service("postgresql://u:p@example.invalid/db?sslmode=require")
        self.assertTrue(event.contains(service.db_engine.sync_engine, "checkout", runner.refuse_if_idle))
        self.assertTrue(event.contains(service.db_engine.sync_engine, "checkin", runner.mark_idle))
        record = mock.Mock(info={})
        runner.refuse_if_idle(None, record, None)  # a new connection: nothing to check
        runner.mark_idle(None, record)
        runner.refuse_if_idle(None, record, None)  # used again at once within a run: kept, no ping
        record.info["idle_since"] = time.monotonic() - runner.IDLE_MAX - 1
        with self.assertRaises(exc.DisconnectionError):  # negative: after a pause it may be gone, so the pool replaces it
            runner.refuse_if_idle(None, record, None)
        asyncio.run(service.db_engine.dispose())


class TwoLoadersTest(unittest.TestCase):
    def test_two_first_analyses_at_once_set_up_the_session_store_once(self):
        from agents import runner
        calls = []
        saved = analysis_service._sessions_ready
        analysis_service._sessions_ready = False
        try:
            with mock.patch.object(runner, "use_database", side_effect=lambda url: (time.sleep(0.2), calls.append(url))):
                threads = [threading.Thread(target=analysis_service._load_runner) for _ in range(2)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(10)
        finally:
            analysis_service._sessions_ready = saved
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
