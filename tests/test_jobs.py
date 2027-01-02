"""Check the worker pool: every job once, crashes survived, memory respected."""
from contextlib import contextmanager
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'skills/export-viewer/scripts'))
import jobs

class JobTests(unittest.TestCase):
    def run_pool(self, work, count=20, limit=3, **options):
        done, lock, sessions = [], threading.Lock(), []
        @contextmanager
        def session():
            sessions.append(1)
            def do(job):
                work(job,len(sessions))
                with lock:
                    done.append(job)
            yield do
        with patch.object(jobs,'memory',lambda: (8e9,16e9)):
            failed = jobs.run_jobs(range(count),session,limit,**options)
        return sorted(done),failed,len(sessions)

    def test_every_job_runs_once(self):
        gate = threading.Event()
        # Hold the work until three sessions exist, to prove that they run side by side.
        def work(job, sessions):
            if sessions>=3:
                gate.set()
            if job:
                self.assertTrue(gate.wait(20))
        done,failed,sessions = self.run_pool(work)
        self.assertEqual((done,failed,sessions),(list(range(20)),{},3))

    def test_a_crash_gives_the_job_back(self):
        crashed = set()
        def work(job, sessions):
            if job in (4,11) and job not in crashed:
                crashed.add(job)
                raise RuntimeError('browser closed')
        done,failed,_ = self.run_pool(work)
        self.assertEqual((done,failed,crashed),(list(range(20)),{},{4,11}))

    def test_a_job_that_comes_back_last_is_not_lost(self):
        # One worker runs out of jobs and is closing while the other crashes on the last one,
        # and memory is too short at that moment to start a third.
        leaving, crashed, done = threading.Event(), [], []
        @contextmanager
        def session():
            yield do
            if not crashed:
                leaving.set()
                threading.Event().wait(1)
        def do(job):
            if job==3 and not crashed:
                self.assertTrue(leaving.wait(20))
                crashed.append(job)
                raise RuntimeError('browser closed')
            threading.Event().wait(.6 if job==0 else .1)
            done.append(job)
        with patch.object(jobs,'memory',lambda: (1e9 if leaving.is_set() else 8e9,16e9)):
            self.assertEqual(jobs.run_jobs(range(4),session,2),{})
        self.assertEqual(sorted(done),[0,1,2,3])

    def test_a_bad_job_stops_a_film_but_not_a_batch(self):
        def work(job, sessions):
            if job==2:
                raise RuntimeError('broken asset')
        with self.assertRaisesRegex(ValueError,'broken asset'):
            self.run_pool(work,limit=1)
        done,failed,_ = self.run_pool(work,limit=1,attempts=2,all_or_nothing=False)
        self.assertEqual(done,[i for i in range(20) if i!=2])
        self.assertEqual(failed,{2:'broken asset'})

    def test_a_rejected_request_is_not_repeated(self):
        tries = []
        def work(job, sessions):
            tries.append(job)
            raise jobs.Rejected('no such camera')
        with self.assertRaisesRegex(ValueError,'no such camera'):
            self.run_pool(work)
        self.assertEqual(tries,[0])

    def test_gives_up_when_nothing_works(self):
        tries = []
        def work(job, sessions):
            tries.append(job)
            raise RuntimeError('no graphics')
        with self.assertRaisesRegex(ValueError,'no graphics'):
            self.run_pool(work,all_or_nothing=False,attempts=2,limit=2)
        self.assertLess(len(tries),8)

    def test_low_memory_keeps_one_worker(self):
        sessions = []
        @contextmanager
        def session():
            sessions.append(1)
            yield lambda job: threading.Event().wait(.03)
        # The first session takes 3 GB and leaves 1, so a second would not fit.
        with patch.object(jobs,'memory',lambda: (4e9 if not sessions else 1e9,8e9)):
            self.assertEqual(jobs.run_jobs(range(60),session,4),{})
        self.assertEqual(len(sessions),1)

    def test_worker_numbers(self):
        self.assertEqual(jobs.worker_limit('3'),3)
        self.assertGreaterEqual(jobs.worker_limit('auto'),1)
        for bad in ('0','-1','many','65'):
            with self.assertRaises(ValueError):
                jobs.worker_limit(bad)

if __name__=='__main__':
    unittest.main()
