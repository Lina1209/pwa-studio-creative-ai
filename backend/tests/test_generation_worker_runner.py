import threading
import unittest

from app.services.generation_worker_runner import GenerationWorkerRunner


class FakeWorker:
    def __init__(self, results=None):
        self.results = list(results or [])
        self.calls = 0

    def run_once(self):
        self.calls += 1
        if self.results:
            return self.results.pop(0)
        return type("Batch", (), {
            "claimed": 0, "delivered": 0, "retried": 0,
            "unknown": 0, "failed_before_submit": 0,
        })()


class GenerationWorkerRunnerTests(unittest.TestCase):
    def test_disabled_runner_never_calls_worker(self):
        worker = FakeWorker()
        runner = GenerationWorkerRunner(worker)
        result = runner.run(threading.Event())
        self.assertEqual(worker.calls, 0)
        self.assertEqual(result.batches, 0)
        self.assertTrue(result.stopped)

    def test_enabled_runner_is_serial_and_stops_after_bounded_batches(self):
        worker = FakeWorker()
        waits = []
        runner = GenerationWorkerRunner(
            worker, enabled=True, max_batches=3,
            wait=lambda seconds: waits.append(seconds) or False,
        )
        result = runner.run(threading.Event())
        self.assertEqual(worker.calls, 3)
        self.assertEqual(result.batches, 3)
        self.assertEqual(len(waits), 2)
        self.assertTrue(result.stopped)

    def test_stop_requested_during_wait_prevents_next_batch(self):
        worker = FakeWorker()
        stop = threading.Event()

        def wait(_seconds):
            stop.set()
            return True

        runner = GenerationWorkerRunner(worker, enabled=True, wait=wait)
        result = runner.run(stop)
        self.assertEqual(worker.calls, 1)
        self.assertEqual(result.batches, 1)
        self.assertTrue(result.stopped)

    def test_invalid_bounds_are_rejected(self):
        worker = FakeWorker()
        with self.assertRaises(ValueError):
            GenerationWorkerRunner(worker, poll_interval_seconds=0)
        with self.assertRaises(ValueError):
            GenerationWorkerRunner(worker, max_batches=0)

    def test_worker_exception_propagates_to_process_supervisor(self):
        class BrokenWorker:
            def run_once(self):
                raise RuntimeError("database unavailable")

        runner = GenerationWorkerRunner(BrokenWorker(), enabled=True)
        with self.assertRaisesRegex(RuntimeError, "database unavailable"):
            runner.run(threading.Event())


if __name__ == "__main__":
    unittest.main()
