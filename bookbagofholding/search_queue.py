#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Searches for the wanted books one at a time, so slowly that the indexers don't lock us out.

Every wanted book has a row in the table search_queue for each format, with the moment of its next search. After a search
that moment is a random number of days away, so that the searches spread out by themselves. A search for all books
doesn't change that: it only takes the books that were never searched first.

A book that the indexers don't have after SEARCH_TRIES searches is stopped. It stays wanted, and an rss feed can still
bring it, but Bookbag never searches for it by itself again. People can always search for it by hand. An admin can also
stop all books that were searched for without a result, see stop_searched().

Books with Held were searched for by an older version, without a result. They wait until an admin stops them or not.

How fast this goes depends on what the indexers allow, see indexers.py. If someone asks for a few books, those don't
wait here, see searchbook.search_now().
"""

import random
import threading
import time
import traceback

import bookbagofholding
from bookbagofholding import indexers, logger
from bookbagofholding.database import DBConnection, db_lock
from bookbagofholding.formatter import check_int, plural

THREAD_NAME = 'BOOKSEARCHES'
DAY = 24 * 3600
LIBRARIES = {'eBook': 'Status', 'AudioBook': 'AudioStatus'}
PAUSE = (10, 20)  # seconds between two books, so that we don't send many requests in one minute
IDLE_WAIT = 60  # seconds
SYNC_EVERY = 600  # seconds
FEW = 50  # when no more books than this became wanted, they don't have to wait
AGAIN = 6 * 3600  # seconds until the next try, when no indexer could answer

# How urgent a search is
SCHEDULED, ALL, CHOSEN = 0, 1, 2

NOW = {}  # the book that we are searching for
_lock = threading.Lock()
_wake = threading.Event()
_stop = threading.Event()


def _days(key):
    return max(0, check_int(bookbagofholding.CONFIG[key], check_int(bookbagofholding.CONFIG_DEFINITIONS[key][2], 0)))


def wait_after(failures=0):
    """ A random time until the next search of a book, in seconds """
    least = max(1, _days('SEARCH_MINDAYS'))
    wait = random.uniform(least, max(least, _days('SEARCH_MAXDAYS'))) * DAY
    return int(wait * (failures + 1) if bookbagofholding.CONFIG['DELAYSEARCH'] else wait)


def paused():
    return bool(bookbagofholding.CONFIG['SEARCH_PAUSED'])


def scheduled():
    """ Whether Bookbag searches by itself, and not only after someone asked for it """
    return check_int(bookbagofholding.CONFIG['SEARCH_BOOKINTERVAL'], 0) > 0


def libraries():
    return [name for name in LIBRARIES if name == 'eBook' or bookbagofholding.SHOW_AUDIO]


def have_providers():
    """ Rss feeds are not among these, because searchrss.py compares them with every wanted book at once """
    return bool(bookbagofholding.USE_NZB() or bookbagofholding.USE_TOR() or bookbagofholding.USE_DIRECT())


# THE LIST #########################################################


def _many(myDB, query, rows):
    """ One transaction, because a library can have 40,000 wanted books """
    if rows:
        with db_lock:
            myDB.connection.executemany(query, rows)
            myDB.connection.commit()


def _wanted(library):
    return "SELECT 1 FROM books WHERE books.BookID=search_queue.BookID AND books.%s='Wanted'" % LIBRARIES[library]


def sync():
    """ Adds the books that became wanted, and forgets the others. A stopped one is remembered, in case it becomes
        wanted again """
    with _lock:
        myDB, now, new = DBConnection(), int(time.time()), []
        for library, status in LIBRARIES.items():
            myDB.action('DELETE FROM search_queue WHERE Library=? AND Stopped=0 AND NOT EXISTS (%s)' % _wanted(library),
                        (library,))
            new += myDB.select(
                "SELECT books.BookID, ? AS Library, Time, Result FROM books LEFT JOIN book_searches AS last ON "
                "last.BookID=books.BookID AND last.Library=? WHERE books.%s='Wanted' AND NOT EXISTS "
                "(SELECT 1 FROM search_queue AS q WHERE q.BookID=books.BookID AND q.Library=?)" % status, (library,) * 3)
        spread = _days('SEARCH_MAXDAYS') * DAY if len(new) > FEW else 0
        rows = []
        for row in new:
            if row['Time'] and row['Result'] in ('nothing', 'rejected'):
                due = max(now, row['Time'] + wait_after())
            else:
                due = now + int(random.uniform(0, spread))
            rows.append((row['BookID'], row['Library'], due))
        _many(myDB, 'INSERT OR IGNORE INTO search_queue (BookID, Library, Due) VALUES (?, ?, ?)', rows)
        indexers.forget_old()
    _wake.set()


def search_all(library=None):
    """ Takes every wanted book that was never searched as soon as the indexers allow. The others keep their date """
    sync()
    now, myDB = int(time.time()), DBConnection()
    chosen = [name for name in LIBRARIES if library in (None, name)]
    marks = ', '.join('?' * len(chosen))
    with _lock:
        started = myDB.action(
            'UPDATE search_queue SET Urgent=max(Urgent, ?), Due=min(Due, ?) WHERE Stopped=0 AND Held=0 AND Library IN (%s) AND '
            '(Due<=? OR NOT EXISTS (SELECT 1 FROM book_searches AS last WHERE last.BookID=search_queue.BookID AND '
            'last.Library=search_queue.Library))' % marks, [ALL, now] + chosen + [now]).rowcount
        total = myDB.match('SELECT count(*) AS n FROM search_queue WHERE Urgent=?', (ALL,))['n']
        myDB.action('DELETE FROM search_run')
        if total:
            myDB.action('INSERT INTO search_run (Started, Total) VALUES (?, ?)', (now, total))
    waiting = myDB.match('SELECT count(*) AS n FROM search_queue WHERE Stopped=0 AND Urgent=0 AND (Held=1 OR Due>?) AND Library IN (%s)'
                         % marks, [now] + chosen)['n']
    logger.info('Searching for %s wanted book%s. %s more were searched not long ago, and wait for their next date' %
                (started, plural(started), waiting))
    _wake.set()
    return {'started': started, 'waiting': waiting}


def add(bookids, library):
    """ Searches for many books that someone chose, as soon as the indexers allow. Also for the stopped ones, but only
        this time """
    sync()
    now = int(time.time())
    with _lock:
        _many(DBConnection(), 'UPDATE search_queue SET Urgent=?, Due=? WHERE BookID=? AND Library=?',
              [(CHOSEN, now, bookid, library) for bookid in bookids])
    _wake.set()


def finished(bookid, library, result, answered, missed):
    """ Decides when to search for a book again, after a search in any way """
    myDB, now = DBConnection(), int(time.time())
    if result == 'downloaded':
        myDB.action('DELETE FROM search_queue WHERE BookID=? AND Library=?', (bookid, library))
        return
    with _lock:
        myDB.action('INSERT OR IGNORE INTO search_queue (BookID, Library, Due) SELECT BookID, ?, ? FROM books WHERE BookID=?',
                    (library, now, bookid))
        row = myDB.match('SELECT * FROM search_queue WHERE BookID=? AND Library=?', (bookid, library))
        if not row:
            return
        failures, stopped, urgent = row['Failures'], row['Stopped'], SCHEDULED
        if not answered:  # nobody looked, so this says nothing about the book
            due, urgent = now + AGAIN, row['Urgent']
        elif result == 'failed':  # the download app has a problem
            due = now + DAY
        else:
            failures += not missed
            tries = _days('SEARCH_TRIES')
            if tries and failures >= tries and not stopped:
                stopped = now
                logger.info('Bookbag stops searching for %s %s, because %s searches found nothing' % (library, bookid, failures))
            due = now + wait_after(failures - 1 if failures else 0)
        myDB.action('UPDATE search_queue SET Due=?, Urgent=?, Failures=?, Stopped=? WHERE BookID=? AND Library=?',
                    (due, urgent, failures, stopped, bookid, library))


# BOOKS THAT WERE SEARCHED FOR ALREADY #############################

# Something found nothing suitable, and as far as we know all indexers answered. What was found since doesn't count
_SEARCHED = (
    "FROM search_queue AS q LEFT JOIN book_searches AS last USING (BookID, Library) JOIN books USING (BookID) "
    "WHERE q.Library=? AND q.Stopped=0 AND CASE q.Library WHEN 'AudioBook' THEN books.AudioStatus ELSE books.Status END='Wanted'")
_WITHOUT_RESULT = (
    "(ifnull(last.Result, 'nothing') IN ('nothing', 'rejected') AND (q.Held=1 OR q.Failures>0 OR "
    "(last.Result IS NOT NULL AND ifnull(last.Complete, 1)=1) OR "
    "EXISTS (SELECT 1 FROM failedsearch AS f WHERE f.BookID=q.BookID AND f.Library=q.Library)))")


def searched(library):
    """ How many books of this kind stop_searched() would stop, and what we know about them """
    sync()
    row = DBConnection().match(
        "SELECT ifnull(sum(hit), 0) AS count, ifnull(sum(hit AND Result='rejected'), 0) AS rejected, "
        "ifnull(sum(hit AND old), 0) AS old, ifnull(sum(NOT hit), 0) AS others FROM (SELECT %s AS hit, last.Result AS Result, "
        "(last.Complete IS NULL AND q.Failures=0) AS old %s)" % (_WITHOUT_RESULT, _SEARCHED), (library,))
    return dict(row)


def stop_searched(library):
    """ Stops every wanted book of this kind that was searched for without a result, for good. Returns how many """
    sync()
    with _lock:
        count = DBConnection().action(
            'UPDATE search_queue SET Stopped=?, Held=0 WHERE rowid IN (SELECT q.rowid %s AND %s)' % (_SEARCHED, _WITHOUT_RESULT),
            (int(time.time()), library)).rowcount
    logger.info('Bookbag stops searching for %s %s%s that it searched for before' % (count, library, plural(count)))
    return count


def release_held():
    """ Searches again for the books that an older version did not find, each on its own day """
    with _lock:
        myDB = DBConnection()
        myDB.action('UPDATE search_queue SET Held=0 WHERE Urgent=?', (CHOSEN,))
        count = myDB.action('DELETE FROM search_queue WHERE Held=1 AND Stopped=0').rowcount
    sync()
    return count


# SEARCHING ########################################################


def hold(library):
    """ Until when we can't search for this kind of book, and 0 if we can """
    from bookbagofholding.providers import blocked_entry
    found = indexers.for_library(library)
    if not found:
        return 0  # only sites without a limit
    now, moments = time.time(), []
    for provider in found:
        blocked = blocked_entry(provider['HOST'])
        moments.append(max(indexers.back_at(provider['HOST']), blocked['resume'] if blocked else 0))
    return 0 if min(moments) <= now + 1 else min(moments)


def _next(myDB):
    ready = [library for library in libraries() if not hold(library)]
    if not ready:
        return None
    # an urgent one can be stopped, because people may search for those
    return myDB.match(
        'SELECT * FROM search_queue WHERE Due<=? AND Library IN (%s) AND (Urgent=? OR (Stopped=0 AND Held=0 AND (Urgent>0 OR ?))) '
        'ORDER BY Urgent DESC, Due LIMIT 1' % ', '.join('?' * len(ready)),
        [int(time.time())] + ready + [CHOSEN, scheduled()])


def run_next():
    """ Searches for the next book. Returns False if there is nothing to do """
    from bookbagofholding import searchbook
    if paused() or not have_providers():
        return False
    myDB = DBConnection()
    row = _next(myDB)
    if not row:
        return False
    book = (row['BookID'], row['Library'])
    if searchbook.claim(book):
        try:
            NOW.update({'book': book, 'time': int(time.time())})
            searchbook.search_books([{'bookid': row['BookID']}], row['Library'], force=True, background=True)
        finally:
            NOW.clear()
            searchbook.SEARCHING.discard(book)
    # one that we could not search, for example because it is on its way already, must not come back at once
    myDB.action('UPDATE search_queue SET Due=?, Urgent=0 WHERE BookID=? AND Library=? AND Due=?',
                (int(time.time()) + DAY, *book, row['Due']))
    return True


# ABOUT THE LIST ###################################################


def progress():
    """ How far the last search for all books is, or None if it is finished """
    myDB = DBConnection()
    run = myDB.match('SELECT * FROM search_run')
    left = myDB.match('SELECT count(*) AS n FROM search_queue WHERE Urgent=? AND Stopped=0', (ALL,))['n']
    if not run or not left:
        return None
    return {'started': run['Started'], 'total': max(run['Total'], left), 'done': max(0, run['Total'] - left)}


def books_a_day():
    """ About how many books the limits allow in a day. A book that isn't there takes two requests at an indexer """
    found = [provider for provider in indexers.report() if any(
        provider['id'] == p['NAME'] for library in libraries() for p in indexers.for_library(library))]
    fastest = DAY // (sum(PAUSE) // 2)
    return min(fastest, max((provider['may'] // 2 for provider in found), default=fastest))


# THE THREAD #######################################################


def _worker():
    from bookbagofholding.dbupgrade import upgrade_needed
    synced, ready = 0, False
    while not _stop.is_set():
        _wake.clear()  # before looking, so that we don't miss a book that someone adds in the meantime
        ran = False
        # noinspection PyBroadException
        try:
            ready = ready or not upgrade_needed()
            if ready:
                if time.time() - synced > SYNC_EVERY:
                    sync()
                    _wake.clear()
                    synced = time.time()
                ran = run_next()
        except Exception:
            logger.error('Unhandled exception in the search queue: %s' % traceback.format_exc())
        if ran:
            _stop.wait(random.uniform(*PAUSE))
        else:
            _wake.wait(IDLE_WAIT)


def start():
    if not any(thread.name == THREAD_NAME for thread in threading.enumerate()):
        _stop.clear()
        threading.Thread(target=_worker, name=THREAD_NAME, daemon=True).start()


def stop():
    _stop.set()
    _wake.set()


def wake():
    _wake.set()
