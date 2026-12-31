#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.

"""
Unit tests for bookbagofholding.metadata_jobs module.

Tests cover:
- adding jobs, and joining one that is already queued
- the order jobs run in
- each way a job can end, and when it's tried again
- recovering after a restart
- the worker thread
"""

import json
import threading
import time
from unittest.mock import Mock, patch

import pytest

import bookbagofholding
from bookbagofholding import dbupgrade, gbquota, metadata_jobs as jobs
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata.record import State


@pytest.fixture
def queue(temp_db):
    """An empty queue, and a handler for the 'author' type that tests can program."""
    saved = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG['GB_API'] = 'test-key'
    dbupgrade.create_metadata_jobs(DBConnection())
    handler = Mock()
    with patch.dict(jobs.HANDLERS, {'author': handler}, clear=True):
        yield handler
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(saved)


def add(key='a1', **kwargs):
    return jobs.enqueue('author', key, 'Author %s' % key, **kwargs)


def get(jobid):
    return DBConnection().match('SELECT * FROM metadata_jobs WHERE JobID=?', (jobid,))


def set_job(jobid, **columns):
    DBConnection().upsert('metadata_jobs', columns, {'JobID': jobid})


def keys_run(handler):
    return [c.args[0]['key'] for c in handler.call_args_list]


class TestEnqueue:
    def test_new_job(self, queue):
        job = get(add(params={'x': 1}, requester='seth'))
        assert (job['Status'], job['Title'], job['Requester'], job['Attempts']) == ('Pending', 'Author a1', 'seth', 0)
        assert json.loads(job['Params']) == {'x': 1}

    def test_same_item_joins_the_existing_job(self, queue):
        first = add(params={'x': 1}, priority=jobs.PRIORITY_REFRESH)
        assert add(params={'y': 2}, priority=jobs.PRIORITY_USER) == first
        assert json.loads(get(first)['Params']) == {'x': 1, 'y': 2}
        assert get(first)['Priority'] == jobs.PRIORITY_USER
        add(priority=jobs.PRIORITY_REFRESH)
        assert get(first)['Priority'] == jobs.PRIORITY_USER  # never less urgent

    def test_first_person_to_join_is_the_requester(self, queue):
        jobid = add()
        for requester in ('', 'u1', 'u2'):
            add(requester=requester)
        assert get(jobid)['Requester'] == 'u1'

    def test_person_asking_again_skips_the_retry_delay(self, queue):
        jobid = add()
        set_job(jobid, Status=jobs.RETRYING, NextTry=int(time.time()) + 9999, Attempts=5)
        add(priority=jobs.PRIORITY_REFRESH)
        assert jobs.run_next() is False
        add(priority=jobs.PRIORITY_USER)
        assert jobs.run_next() is True

    def test_finished_job_is_replaced(self, queue):
        set_job(add(), Status=jobs.FAILED, Attempts=8)
        job = get(add())
        assert (job['Status'], job['Attempts']) == ('Pending', 0)
        assert DBConnection().match('SELECT count(*) AS n FROM metadata_jobs')['n'] == 1

    def test_joining_a_running_job_with_new_params_runs_it_again(self, queue):
        jobid = add(params={'audio': False})
        queue.side_effect = lambda params: params['audio'] or add(params={'audio': True})
        jobs.run_next()
        assert get(jobid)['Status'] == jobs.PENDING
        jobs.run_next()
        assert get(jobid)['Status'] == jobs.DONE
        assert queue.call_args.args[0] == {'audio': True}


class TestOrder:
    def test_people_before_bulk_before_refresh(self, queue):
        for key, priority in [('r', jobs.PRIORITY_REFRESH), ('b1', jobs.PRIORITY_BULK), ('u', jobs.PRIORITY_USER),
                              ('b2', jobs.PRIORITY_BULK)]:
            add(key, params={'key': key}, priority=priority)
        while jobs.run_next():
            pass
        assert keys_run(queue) == ['u', 'b1', 'b2', 'r']


    def test_a_delay_leaves_time_to_cancel(self, queue):
        jobid = add('later', delay=60)
        assert not jobs.run_next()
        set_job(jobid, NextTry=int(time.time()) - 1)
        assert jobs.run_next() and get(jobid)['Status'] == jobs.DONE

    def test_someone_else_does_not_wait_for_the_delay(self, queue):
        add('later', delay=60)
        add('later', priority=jobs.PRIORITY_BULK)
        assert jobs.run_next()


class TestOutcomes:
    def test_done(self, queue):
        jobid = add()
        assert jobs.run_next() is True
        assert get(jobid)['Status'] == jobs.DONE
        assert jobs.run_next() is False

    def test_not_found_is_kept_with_its_name(self, queue):
        jobid = add()
        queue.side_effect = jobs.NotFound('No books found')
        jobs.run_next()
        job = get(jobid)
        assert (job['Status'], job['Reason'], job['Title']) == ('Not found', 'No books found', 'Author a1')
        assert jobs.run_next() is False

    @pytest.mark.parametrize('seconds', [60, 36000])  # a per-minute limit, and a spent daily quota
    def test_rate_limit_waits_and_does_not_count_as_an_attempt(self, queue, seconds):
        jobid = add()
        waiting_behind = add('a2')

        def limited(params):
            gbquota.pause(seconds, 'Queries per day')
            raise jobs.SourceError('refused')

        queue.side_effect = limited
        jobs.run_next()
        job = get(jobid)
        assert (job['Status'], job['Attempts']) == (jobs.WAITING, 0)
        assert abs(job['NextTry'] - gbquota.paused_until()) <= 1
        assert 'daily limit' in job['Reason']
        assert jobs.run_next() is False  # nothing else is tried while google is paused
        assert get(waiting_behind)['Status'] == jobs.PENDING

        gbquota.clear()
        jobs.release()
        queue.side_effect = None
        while jobs.run_next():
            pass
        assert get(jobid)['Status'] == get(waiting_behind)['Status'] == jobs.DONE

    @pytest.mark.parametrize('error', [jobs.SourceError('Google Books did not answer'), RuntimeError('boom')])
    def test_failures_are_retried_with_growing_delays(self, queue, error):
        jobid = add()
        queue.side_effect = error
        delays = []
        for attempt in range(1, jobs.MAX_ATTEMPTS):
            assert jobs.run_next() is True
            job = get(jobid)
            assert (job['Status'], job['Attempts']) == (jobs.RETRYING, attempt)
            delays.append(round((job['NextTry'] - time.time()) / 60))
            assert jobs.run_next() is False  # not until NextTry
            set_job(jobid, NextTry=0)
        assert delays == [1, 5, 15, 60, 360, 360, 360]
        jobs.run_next()
        assert (get(jobid)['Status'], get(jobid)['Attempts']) == (jobs.FAILED, 8)
        assert jobs.run_next() is False

    def test_rejected_key_needs_attention_until_it_is_changed(self, queue):
        jobid = add()

        def rejected(params):
            gbquota.reject_key()
            raise jobs.SourceError('refused')

        queue.side_effect = rejected
        jobs.run_next()
        job = get(jobid)
        assert (job['Status'], job['Attempts']) == (jobs.ATTENTION, 0)
        assert 'rejected the API key' in job['Reason']
        assert jobs.run_next() is False

        bookbagofholding.CONFIG['GB_API'] = 'new-key'
        jobs.release()
        queue.side_effect = None
        jobs.run_next()
        assert get(jobid)['Status'] == jobs.DONE

    @pytest.mark.parametrize('state, status', [
        (State(problem='No token', message='No token'), jobs.ATTENTION),
        (State(paused_until=2 ** 31, message='Paused'), jobs.WAITING),
        (State(paused_until=2 ** 31, message='Down', outage=True), jobs.RETRYING)])
    def test_only_the_jobs_for_a_source_wait_for_it(self, queue, state, status):
        jobid, other = add(), add('a2')
        queue.side_effect = [jobs.SourceError('refused', state), None]
        assert jobs.run_next() and jobs.run_next()
        assert get(jobid)['Status'] == status
        assert get(jobid)['NextTry'] > time.time()
        assert get(other)['Status'] == jobs.DONE
        assert jobs.run_next() is False

    def test_only_jobs_that_can_wait_run_in_the_background(self, queue):
        bookbagofholding.CONFIG['GB_LIMIT'] = 1
        seen = []
        queue.side_effect = lambda params: seen.append(bool(gbquota.paused_until()))
        with patch.object(gbquota, 'calls_today', return_value=1):
            for priority in (jobs.PRIORITY_USER, jobs.PRIORITY_BULK):
                add(str(priority), priority=priority)
                jobs.run_next()
            assert seen == [False, True]
            assert not gbquota.paused_until()  # it's only for the worker, and only during the job

    def test_cancelled_while_running_stays_cancelled(self, queue):
        jobid = add()
        queue.side_effect = lambda params: set_job(jobid, Status=jobs.CANCELLED)
        jobs.run_next()
        assert get(jobid)['Status'] == jobs.CANCELLED

    def test_unknown_type_fails(self, queue):
        jobid = jobs.enqueue('mystery', 'x', 'X')
        jobs.run_next()
        assert get(jobid)['Status'] == jobs.FAILED


class TestRecover:
    def test_interrupted_job_goes_back_in_the_queue(self, queue):
        jobid = add()
        set_job(jobid, Status=jobs.RUNNING, Attempts=2)
        jobs.recover()
        assert (get(jobid)['Status'], get(jobid)['Attempts']) == (jobs.PENDING, 2)

    def test_only_old_finished_jobs_are_deleted(self, queue):
        old = int(time.time()) - jobs.KEEP_FINISHED - 1
        old_done, old_waiting, new_done = add('a'), add('b'), add('c')
        set_job(old_done, Status=jobs.DONE, Updated=old)
        set_job(old_waiting, Status=jobs.WAITING, Updated=old)
        set_job(new_done, Status=jobs.DONE)
        jobs.recover()
        assert not get(old_done)
        assert get(old_waiting) and get(new_done)


class TestWorker:
    @pytest.fixture
    def worker(self, queue):
        yield queue
        jobs.stop()
        for thread in threading.enumerate():
            if thread.name == jobs.THREAD_NAME:
                thread.join(5)

    def test_runs_a_job_as_soon_as_it_is_added(self, worker):
        ran = threading.Event()
        worker.side_effect = lambda params: ran.set()
        with patch.object(dbupgrade, 'upgrade_needed', return_value=0), \
                patch('bookbagofholding.importer.queue_unloaded_authors'):
            jobs.start()
            jobs.start()
            assert sum(t.name == jobs.THREAD_NAME for t in threading.enumerate()) == 1
            time.sleep(0.2)  # long enough to find nothing and go idle
            add()
            assert ran.wait(5)

    def test_waits_for_the_database_upgrade(self, worker):
        with patch.object(dbupgrade, 'upgrade_needed', return_value=53), \
                patch.object(jobs, 'recover') as recover:
            jobs.start()
            add()
            time.sleep(0.2)
        recover.assert_not_called()
        worker.assert_not_called()


class TestQueuePage:
    """Listing and managing jobs, for the queue page and the API"""

    @pytest.fixture(autouse=True)
    def user(self, queue):
        DBConnection().action('INSERT INTO users (UserID, UserName) VALUES ("u1", "seth")')

    def names(self, *args, **kwargs):
        return [job['JobKey'] for job in jobs.list_jobs(*args, **kwargs)[0]]

    def test_order_filters_and_pages(self):
        ids = {key: add(key, priority=priority, requester='u1' if key == 'user' else '')
               for key, priority in [('refresh', 30), ('user', 10), ('bulk', 20), ('old', 10), ('new', 10), ('bad', 10)]}
        set_job(ids['old'], Status=jobs.DONE, Updated=100)
        set_job(ids['new'], Status=jobs.CANCELLED, Updated=200)
        set_job(ids['bad'], Status=jobs.FAILED, Updated=50, Reason='No answer')
        assert self.names() == ['user', 'bulk', 'refresh']
        assert self.names('all') == ['user', 'bulk', 'refresh', 'new', 'old', 'bad']
        assert self.names('finished') == ['new', 'old', 'bad']
        assert self.names('problems') == ['bad']
        assert self.names('all', start=2, limit=2) == ['refresh', 'new']
        assert jobs.list_jobs('all', limit=2)[1] == 6
        assert self.names('all', search='no answer') == ['bad']
        assert self.names(search='SETH') == ['user']
        assert jobs.list_jobs()[0][0]['Requester'] == 'seth'
        assert jobs.count_unfinished() == 3
        assert jobs.count_unfinished(jobs.PRIORITY_BULK) == 2

    def test_running_job_is_first(self):
        add('first')
        set_job(add('last', priority=30), Status=jobs.RUNNING)
        assert self.names() == ['last', 'first']

    @pytest.mark.parametrize('status, retry, cancel, front', [
        (jobs.PENDING, False, True, True), (jobs.RUNNING, False, True, False), (jobs.WAITING, False, True, True),
        (jobs.RETRYING, True, True, True), (jobs.ATTENTION, True, True, True), (jobs.DONE, False, False, False),
        (jobs.NOT_FOUND, True, False, False), (jobs.FAILED, True, False, False), (jobs.CANCELLED, True, False, False)])
    def test_what_each_status_allows(self, status, retry, cancel, front):
        jobid = add()
        for action, allowed in [(jobs.retry, retry), (jobs.cancel, cancel), (jobs.move_to_front, front)]:
            set_job(jobid, Status=status)
            assert action(jobid) is allowed

    def test_retry_starts_afresh(self):
        jobid = add()
        set_job(jobid, Status=jobs.FAILED, Attempts=8, NextTry=99, Reason='No answer')
        jobs.retry(jobid)
        job = get(jobid)
        assert (job['Status'], job['Attempts'], job['NextTry'], job['Reason']) == (jobs.PENDING, 0, 0, '')

    def test_moved_job_runs_next(self, queue):
        queue.side_effect = lambda params: None
        for key in 'abc':
            jobs.enqueue('author', key, key, {'key': key})
        jobid = jobs.enqueue('author', 'd', 'd', {'key': 'd'}, jobs.PRIORITY_REFRESH)
        set_job(jobid, Status=jobs.RETRYING, NextTry=int(time.time()) + 999)
        assert jobs.move_to_front(jobid)
        jobs.run_next()
        assert keys_run(queue) == ['d']

    def test_unknown_job(self):
        assert not any(action('nope') for action in jobs.ACTIONS.values())
