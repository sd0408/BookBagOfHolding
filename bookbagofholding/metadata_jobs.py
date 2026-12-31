#  This file is part of Bookbag of Holding.
#  Bookbag of Holding is free software':'you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.
"""
A queue of metadata lookups, saved in the metadata_jobs table.

Lookups go through the queue so that running out of quota, a source being down, or
a restart delays them and never loses them. One worker thread runs the jobs in order
of priority, and does nothing while none of the sources can be used.

Each type of job has a handler, a function that takes the job's params. It returns
when the work is done, or raises:
    NotFound       every source answered, and none of them know this author or book
    SourceError    a source didn't answer, so try again later
Any other exception is logged and tried again later too.

Columns of metadata_jobs:
    JobType, JobKey   what to do and to which item. Only one unfinished job for each
    Title             name of the author or book, for people to read
    Params            json dict passed to the handler
    Priority          lowest runs first
    Requester         UserID who asked, empty for scheduled jobs
    Status, Reason    see below, and why it's waiting or failed
    Attempts          how many times it failed. Waiting for quota doesn't count
    NextTry           unix time of the next try, if we know it
"""

import json
import threading
import time
import traceback

from bookbagofholding import logger, database, gbquota
from bookbagofholding.metadata import sources

PENDING = 'Pending'  # not started, or interrupted by a restart
RUNNING = 'Running'
WAITING = 'Waiting'  # for the source's rate limit
RETRYING = 'Retrying'  # failed, will try again at NextTry
ATTENTION = 'Needs attention'  # an admin has to fix the source's key
DONE = 'Done'
NOT_FOUND = 'Not found'
FAILED = 'Failed'
CANCELLED = 'Cancelled'

UNFINISHED = (PENDING, RUNNING, WAITING, RETRYING, ATTENTION)

# what the queue page can show
FILTERS = {
    'unfinished': UNFINISHED,
    'problems': (RETRYING, ATTENTION, NOT_FOUND, FAILED),
    'finished': (DONE, NOT_FOUND, FAILED, CANCELLED),
    'all': (),
}

PRIORITY_USER = 10  # someone asked for this one
PRIORITY_IMPORT = 15  # an import or scan can't continue without it
PRIORITY_BULK = 20  # one of many, and nothing is waiting for it
PRIORITY_REFRESH = 30  # scheduled

RETRY_DELAYS = (60, 5 * 60, 15 * 60, 60 * 60)  # seconds, and then
RETRY_LAST_DELAY = 6 * 60 * 60
ATTENTION_DELAY = 6 * 60 * 60  # in case it was fixed at the source, see also release()
MAX_ATTEMPTS = 8

KEEP_FINISHED = 30 * 24 * 60 * 60  # seconds before finished jobs are deleted
IDLE_WAIT = 30  # seconds between checks when there is nothing to do
SHORT_WAIT = 120  # seconds, wait() sits out a rate limit up to this long

THREAD_NAME = 'METADATAJOBS'

HANDLERS = {}  # job type: function(params)

_lock = threading.Lock()  # so nobody can join a job while it's being marked finished
_wake = threading.Event()
_stop = threading.Event()
_finished = threading.Condition()  # notified when any job finishes


class NotFound(Exception):
    pass


class SourceError(Exception):
    def __init__(self, message, state=None):
        """ state is the State of the source that the job needs """
        super().__init__(message)
        self.state = state


def _in(statuses):
    return 'Status IN (%s)' % ', '.join('"%s"' % status for status in statuses)


def enqueue(job_type, key, title, params=None, priority=PRIORITY_USER, requester='', delay=0):
    """ Add a job, or join the unfinished job for the same item. Returns the JobID.
        A new job starts after delay seconds, so that there is time to take it back
        Joining adds our params to the job's, and never makes it less urgent """
    myDB = database.DBConnection()
    now = int(time.time())
    with _lock:
        job = myDB.match('SELECT * FROM metadata_jobs WHERE JobType=? AND JobKey=? AND ' + _in(UNFINISHED),
                         (job_type, key))
        if job:
            jobid = job['JobID']
            params = dict(json.loads(job['Params']), **(params or {}))
            # don't touch Status, the worker may have changed it since we looked
            myDB.action('UPDATE metadata_jobs SET Params=?, Priority=min(Priority, ?), Updated=?, '
                        'Requester=CASE WHEN Requester="" THEN ? ELSE Requester END WHERE JobID=?',
                        (json.dumps(params, sort_keys=True), priority, now, requester, jobid))
            if not delay:
                myDB.action('UPDATE metadata_jobs SET NextTry=0 WHERE JobID=? AND Status=?', (jobid, PENDING))
            if priority <= PRIORITY_USER:
                # someone is asking again, so don't make them wait hours for the next try
                myDB.action('UPDATE metadata_jobs SET NextTry=0 WHERE JobID=? AND Status=?', (jobid, RETRYING))
        else:
            # the new job replaces any finished ones for the same item
            myDB.action('DELETE FROM metadata_jobs WHERE JobType=? AND JobKey=?', (job_type, key))
            jobid = myDB.action('INSERT INTO metadata_jobs (JobType, JobKey, Title, Params, Priority, Requester, '
                                'Status, Reason, Created, Updated, NextTry) VALUES (?, ?, ?, ?, ?, ?, ?, "", ?, ?, ?)',
                                (job_type, key, title, json.dumps(params or {}, sort_keys=True), priority,
                                 requester, PENDING, now, now, now + delay if delay else 0)).lastrowid
    _wake.set()
    return jobid


def recover():
    """ Put back jobs that were interrupted by a restart, and forget old finished ones """
    myDB = database.DBConnection()
    myDB.action('UPDATE metadata_jobs SET Status=? WHERE Status=?', (PENDING, RUNNING))
    myDB.action('DELETE FROM metadata_jobs WHERE Updated < ? AND NOT ' + _in(UNFINISHED),
                (int(time.time()) - KEEP_FINISHED,))


def _next_job(myDB):
    return myDB.match('SELECT * FROM metadata_jobs WHERE ' + _in((PENDING, WAITING, ATTENTION, RETRYING)) +
                      ' AND NextTry<=? ORDER BY Priority, JobID LIMIT 1', (int(time.time()),))


def release(everything=False):
    """ Try the jobs that were held up by a source again now, because its settings changed or its
        pause was cleared. Those that still can't run will wait again.
        everything also includes the jobs that failed and would be retried later """
    held_up = (WAITING, ATTENTION, RETRYING) if everything else (WAITING, ATTENTION)
    database.DBConnection().action('UPDATE metadata_jobs SET NextTry=0 WHERE ' + _in(held_up))
    _wake.set()


def _finish(myDB, job, status, reason='', attempts=0, next_try=0):
    """ Record how a job went, unless it was cancelled while it was running """
    with _lock:
        myDB.action('UPDATE metadata_jobs SET Status=?, Reason=?, Attempts=?, NextTry=?, Updated=? '
                    'WHERE JobID=? AND Status=?',
                    (status, reason, attempts, next_try, int(time.time()), job['JobID'], RUNNING))
        if status in (DONE, NOT_FOUND):
            # someone may have joined with different params after we started, so run it again with those
            myDB.action('UPDATE metadata_jobs SET Status=?, Attempts=0 WHERE JobID=? AND Status=? AND Params!=?',
                        (PENDING, job['JobID'], status, job['Params']))
    with _finished:
        _finished.notify_all()
    logger.debug('Metadata job %s for [%s]: %s %s' % (job['JobType'], job['Title'], status, reason))


def _failed(myDB, job, reason, attempts=None):
    if attempts is None:
        attempts = job['Attempts'] + 1
    if attempts >= MAX_ATTEMPTS:
        logger.warn('Giving up on %s for [%s] after %s attempts: %s' %
                    (job['JobType'], job['Title'], attempts, reason))
        _finish(myDB, job, FAILED, reason, attempts)
        return
    delay = RETRY_DELAYS[attempts - 1] if attempts <= len(RETRY_DELAYS) else RETRY_LAST_DELAY
    _finish(myDB, job, RETRYING, reason, attempts, int(time.time()) + delay)


def run_next():
    """ Run the next job that is ready. Returns False if there wasn't one """
    if held():
        return False
    myDB = database.DBConnection()
    job = _next_job(myDB)
    if not job:
        return False
    claimed = myDB.action('UPDATE metadata_jobs SET Status=?, Reason="", Updated=? WHERE JobID=? AND Status=?',
                          (RUNNING, int(time.time()), job['JobID'], job['Status']))
    if not claimed.rowcount:  # cancelled since we looked
        return True

    # noinspection PyBroadException
    try:
        handler = HANDLERS.get(job['JobType'])
        if not handler:
            _finish(myDB, job, FAILED, 'Unknown type of job', job['Attempts'])
            return True
        gbquota.set_background(job['Priority'] > PRIORITY_IMPORT)
        handler(json.loads(job['Params']))
    except NotFound as e:
        _finish(myDB, job, NOT_FOUND, str(e), job['Attempts'])
    except SourceError as e:
        state = e.state or sources.state()
        if state.problem:
            _finish(myDB, job, ATTENTION, state.message, job['Attempts'], int(time.time()) + ATTENTION_DELAY)
        elif state.paused_until and not state.outage:
            _finish(myDB, job, WAITING, state.message, job['Attempts'], state.paused_until)
        else:
            _failed(myDB, job, str(e))
    except Exception:
        logger.error('Unhandled exception in metadata job %s for [%s]: %s' %
                     (job['JobType'], job['Title'], traceback.format_exc()))
        _failed(myDB, job, 'Something went wrong, check the log for details.')
    else:
        _finish(myDB, job, DONE, '', job['Attempts'])
    finally:
        gbquota.set_background(False)
    return True


def get_job(jobid):
    return database.DBConnection().match('SELECT * FROM metadata_jobs WHERE JobID=?', (jobid,))


def find_job(job_type, key):
    """ The latest job for an item, there's never more than one that's unfinished """
    return database.DBConnection().match('SELECT * FROM metadata_jobs WHERE JobType=? AND JobKey=? '
                                         'ORDER BY JobID DESC LIMIT 1', (job_type, key))


def count_unfinished(priority=PRIORITY_REFRESH):
    """ How many jobs are waiting that are at least this urgent """
    return database.DBConnection().match('SELECT count(*) AS n FROM metadata_jobs WHERE Priority<=? AND ' +
                                         _in(UNFINISHED), (priority,))['n']


def list_jobs(show='unfinished', search='', start=0, limit=-1):
    """ One page of the queue as (list of dicts, number of matching jobs). Unfinished jobs
        are first, in the order they will run, then the most recently finished """
    where = _in(FILTERS[show]) if FILTERS[show] else '1'
    args = []
    if search:
        where += ' AND (Title LIKE ? OR Reason LIKE ? OR UserName LIKE ?)'
        args = ['%' + search + '%'] * 3
    query = ' FROM metadata_jobs LEFT JOIN users ON users.UserID=metadata_jobs.Requester WHERE ' + where
    myDB = database.DBConnection()
    total = myDB.match('SELECT count(*) AS n' + query, args)['n']
    done = 'NOT ' + _in(UNFINISHED)
    rows = myDB.select('SELECT metadata_jobs.*, users.UserName' + query +
                       ' ORDER BY %s, CASE WHEN %s THEN -Updated ELSE 0 END, Status!="%s", Priority, JobID '
                       'LIMIT ? OFFSET ?' % (done, done, RUNNING), args + [limit, start])
    jobs = []
    for row in rows:
        job = dict(row)
        del job['Params']
        job['Requester'] = job.pop('UserName') or job['Requester']
        jobs.append(job)
    return jobs, total


def retry(jobid):
    """ Run a job again as soon as possible, with a fresh set of attempts. Returns True if we could """
    with _lock:
        res = database.DBConnection().action(
            'UPDATE metadata_jobs SET Status=?, Reason="", Attempts=0, NextTry=0, Updated=? WHERE JobID=? AND ' +
            _in((RETRYING, ATTENTION, NOT_FOUND, FAILED, CANCELLED)), (PENDING, int(time.time()), jobid))
    _wake.set()
    return res.rowcount > 0


def cancel(jobid):
    """ Returns True if we could. One that's running carries on, but isn't tried again """
    with _lock:
        res = database.DBConnection().action('UPDATE metadata_jobs SET Status=?, Reason="", Updated=? WHERE JobID=? '
                                             'AND ' + _in(UNFINISHED), (CANCELLED, int(time.time()), jobid))
    with _finished:
        _finished.notify_all()
    return res.rowcount > 0


def move_to_front(jobid):
    """ Make this the next job to run. Returns True if we could """
    with _lock:
        res = database.DBConnection().action(
            'UPDATE metadata_jobs SET NextTry=0, Updated=?, '
            'Priority=(SELECT min(Priority) FROM metadata_jobs WHERE ' + _in(UNFINISHED) + ')-1 WHERE JobID=? AND ' +
            _in((PENDING, WAITING, RETRYING, ATTENTION)), (int(time.time()), jobid))
    _wake.set()
    return res.rowcount > 0


ACTIONS = {'retry': retry, 'cancel': cancel, 'front': move_to_front}


def held():
    """ Why no jobs are running, to show to the user. Empty string if they are """
    return sources.state().message


def count_held():
    """ How many jobs won't be tried until later, because of a source. This can outlast the
        source's own pause, which is forgotten in a restart """
    return database.DBConnection().match('SELECT count(*) AS n FROM metadata_jobs WHERE NextTry>? AND ' +
                                         _in((WAITING, ATTENTION)), (int(time.time()),))['n']


def _worker_thread():
    for thread in threading.enumerate():
        if thread.name == THREAD_NAME:
            return thread
    return None


def wait(jobid, timeout=None):
    """ Wait for a job to finish, for callers that need the result. Returns the job.
        Check its Status, as we don't wait for one that will take a long time: it has
        failed and will be retried, or the queue is held for more than a few minutes.
        The worker never waits, because it would be waiting for itself """
    started = time.time()
    while True:
        job = get_job(jobid)
        if not job or job['Status'] not in (PENDING, RUNNING, WAITING):
            return job
        if job['Status'] == WAITING and job['NextTry'] - time.time() > SHORT_WAIT:
            return job
        state = sources.state()
        if job['Status'] != RUNNING and (state.problem or state.paused_until - time.time() > SHORT_WAIT):
            return job
        if _stop.is_set() or _worker_thread() in (None, threading.current_thread()):
            return job
        if timeout is not None and time.time() - started >= timeout:
            return job
        with _finished:
            _finished.wait(1)


def _worker():
    # these import modules that use the queue
    from bookbagofholding.dbupgrade import upgrade_needed
    from bookbagofholding.importer import queue_unloaded_authors
    import bookbagofholding.metadata.migrate  # noqa: F401, as it adds a handler
    ready = False
    while not _stop.is_set():
        _wake.clear()  # before looking for jobs, so we can't miss one that's added while we look
        ran = False
        # noinspection PyBroadException
        try:
            if not ready and not upgrade_needed():  # the table may not exist until the upgrade is done
                recover()
                queue_unloaded_authors()
                ready = True
            if ready:
                ran = run_next()
        except Exception:
            logger.error('Unhandled exception in metadata jobs: %s' % traceback.format_exc())
        if not ran:
            _wake.wait(IDLE_WAIT)


def start():
    """ Start the worker, if it isn't running already """
    if _worker_thread():
        return
    _stop.clear()
    threading.Thread(target=_worker, name=THREAD_NAME, daemon=True).start()


def stop():
    """ Tell the worker to stop after the current job. If the app exits first, recover()
        puts that job back in the queue next time """
    _stop.set()
    _wake.set()
