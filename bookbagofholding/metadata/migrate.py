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
Moving a library that was built from another source to the first source in our list.

1. The check asks the source for the books of every author, and records which of our books it knows. It
   changes nothing in the library.
2. An admin looks at the report, answers questions about uncertain matches, and starts the update.
3. The update makes a backup, and then saves the details of the matched books. It adds no books, and keeps
   what identity.py says is ours. When it's done, authors are refreshed from the new source from then on.
4. Undo puts the old details back from the backup, and leaves anything else that happened since alone.

Both the check and the update are one low priority job in the metadata queue that does an author at a time and
then queues itself again, so lookups that people ask for go first, and a restart or rate limit only pauses it.
"""

import os
import shutil
import sqlite3
import time

import bookbagofholding
from bookbagofholding import database, logger, metadata_jobs
from bookbagofholding.metadata import identity, library, sources

JOB = 'library'
MAX_TRIES = 3  # for one author, before we go on with the others

# what we are doing or have done
CHECK, CHECKED, UPDATE, UPDATED = 'check', 'checked', 'update', 'updated'
ACTIVE = {CHECK: CHECKED, UPDATE: UPDATED}  # and what comes next

QUEUED, FINISHED, FAILED = 'queued', 'finished', 'failed'  # status of an author
MATCHED, UNCERTAIN, UNMATCHED = 'matched', 'uncertain', 'unmatched'  # outcome for a book

# what an update can change
COLUMNS = ('BookSub', 'BookDesc', 'BookIsbn', 'BookPub', 'BookGenre', 'BookImg', 'BookLink', 'BookRate', 'BookPages',
           'BookDate', 'BookLang', 'SeriesDisplay', 'WorkPage')


# STATE ############################################################

def _state(myDB):
    row = myDB.match('SELECT * FROM library_update')
    return dict(row) if row else {'Step': '', 'Paused': 0, 'Source': '', 'Backup': '', 'Started': 0, 'Finished': 0}


def _set_state(myDB, **columns):
    myDB.upsert('library_update', columns, {'ID': 1})


def _source():
    """ The source we would move to """
    return sources.in_order()[0]


def _enqueue(params=None):
    # a job that joins itself only runs again if the params are different
    metadata_jobs.enqueue(JOB, JOB, 'Library update', dict(params or {}, at=time.time()),
                          metadata_jobs.PRIORITY_REFRESH)


def problem():
    """ Why we can't start, or empty string """
    source = _source()
    if source.name == 'google':
        return 'Google Books is the first source in Settings, so there is nothing to move to.'
    return source.state().problem


def start_check():
    """ Returns an error message, or empty string """
    myDB = database.DBConnection()
    state = _state(myDB)
    if state['Step'] == UPDATE or (state['Step'] == CHECK and not state['Paused']):
        return 'This is running already.'
    if problem():
        return problem()
    myDB.action('DELETE FROM library_check_books')
    myDB.action('DELETE FROM library_checks')
    myDB.action('INSERT INTO library_checks (AuthorID, Status, Tries) SELECT AuthorID, ?, 0 FROM authors WHERE '
                'AuthorID IN (SELECT AuthorID FROM books)', (QUEUED,))
    _set_state(myDB, Step=CHECK, Paused=0, Source=_source().name, Backup='', Started=int(time.time()), Finished=0)
    _enqueue()
    return ''


def start_update():
    """ Returns an error message, or empty string """
    myDB = database.DBConnection()
    state = _state(myDB)
    if state['Step'] != CHECKED:
        return 'Check the library first.'
    if state['Source'] != _source().name:
        return 'The first source has changed since the check. Check the library again.'
    if problem():
        return problem()
    try:
        backup = _backup(myDB)
    except (OSError, sqlite3.Error) as e:
        logger.error('Library update could not make a backup: %s %s' % (type(e).__name__, str(e)))
        return 'The backup could not be made, so nothing was changed. Check the log for details.'
    myDB.action('UPDATE library_checks SET Status=?, Tries=0 WHERE Status=?', (QUEUED, FINISHED))
    _set_state(myDB, Step=UPDATE, Paused=0, Backup=backup, Started=int(time.time()), Finished=0)
    _enqueue()
    return ''


def _backup(myDB, reason='before-update'):
    """ Copy the database to a file next to it, and return its name """
    name = '%s.%s-%s' % (bookbagofholding.DBFILE, reason, time.strftime('%Y%m%d-%H%M%S'))
    size = os.path.getsize(bookbagofholding.DBFILE)
    if shutil.disk_usage(os.path.dirname(os.path.abspath(name))).free < 2 * size:
        raise OSError('There is not enough disk space for a copy of the database')
    copy = sqlite3.connect(name)
    try:
        os.chmod(name, os.stat(bookbagofholding.DBFILE).st_mode & 0o777)  # it has the user accounts as well
        myDB.connection.backup(copy)
        if copy.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise OSError('The copy of the database is damaged')
    finally:
        copy.close()
    logger.info('Saved a backup of the database as %s' % name)
    return name


def pause():
    myDB = database.DBConnection()
    if _state(myDB)['Step'] not in ACTIVE:
        return 'This is not running.'
    _set_state(myDB, Paused=1)
    job = metadata_jobs.find_job(JOB, JOB)
    if job:
        metadata_jobs.cancel(job['JobID'])
    return ''


def resume():
    """ After a pause, or if the job failed """
    myDB = database.DBConnection()
    state = _state(myDB)
    if state['Step'] not in ACTIVE:
        return 'This is not running.'
    if state['Source'] != _source().name:
        return 'The first source has changed. Put it back in Settings to go on.'
    _set_state(myDB, Paused=0)
    _enqueue()
    return ''


# THE JOB ##########################################################

def _job(params):
    """ Metadata job for the next author """
    myDB = database.DBConnection()
    state = _state(myDB)
    if state['Step'] not in ACTIVE or state['Paused'] or state['Source'] != _source().name:
        return
    author = myDB.match('SELECT authors.AuthorID, AuthorName, Tries FROM library_checks, authors WHERE '
                        'library_checks.AuthorID=authors.AuthorID AND library_checks.Status=? '
                        'ORDER BY AuthorName COLLATE NOCASE LIMIT 1', (QUEUED,))
    if author:
        update = state['Step'] == UPDATE
        error = _do_author(myDB, author, state['Source'], update)
        status = FINISHED
        if error:
            tries = author['Tries'] + 1
            status = FAILED if tries >= MAX_TRIES else QUEUED
            myDB.upsert('library_checks', {'Tries': tries}, {'AuthorID': author['AuthorID']})
            logger.warn('Library update: %s failed. %s' % (author['AuthorName'], error))
        myDB.upsert('library_checks', {'Status': status, 'Reason': error}, {'AuthorID': author['AuthorID']})
        _enqueue()
    else:
        _finish(myDB, state)


def _do_author(myDB, author, source, update):
    """ Returns an error message if it's this author's fault, or raises SourceError if we should wait """
    authorid = author['AuthorID']
    rows = [row['BookID'] for row in myDB.select('SELECT BookID FROM books WHERE AuthorID=?', (authorid,))]
    known = {row['BookID'] for row in myDB.select(
        'SELECT books.BookID FROM books, book_ids WHERE books.BookID=book_ids.BookID AND AuthorID=? AND Source=?',
        (authorid, source))}
    if not update and known.issuperset(rows):
        _record(myDB, authorid, {bookid: (MATCHED, '', '') for bookid in rows})
        return ''
    if update and not myDB.match('SELECT BookID FROM library_check_books WHERE AuthorID=? AND Outcome!=?',
                                 (authorid, UNMATCHED)):
        return ''  # the check found nothing, so don't ask again

    answer = sources.author_books(author['AuthorName'], True, source, identity.author_ids(myDB, authorid))
    if answer.error:
        # it's only about this author if the source can still be used
        if (answer.state or sources.source_named(source).state()).message:
            raise metadata_jobs.SourceError(answer.error, answer.state)
        return answer.error
    if answer.authorid:
        identity.remember_author(myDB, authorid, source, answer.authorid, checked=False)
    matches = identity.match(myDB, authorid, answer.books)
    outcomes = {}
    for book in answer.books:
        match = matches[book.id]
        for bookid in match.bookids:
            outcomes[bookid] = (MATCHED, book.id, book.title)
        if match.doubt:
            outcomes.setdefault(match.doubt, (UNCERTAIN, book.id, book.title))
            identity.ask(myDB, book, authorid, match.doubt, match.reason)
    if update:
        library.update_matched(myDB, authorid, answer.books, matches)
    _record(myDB, authorid, {bookid: outcomes.get(bookid, (UNMATCHED, '', '')) for bookid in rows})
    return ''


def _record(myDB, authorid, outcomes):
    myDB.action('DELETE FROM library_check_books WHERE AuthorID=?', (authorid,))
    for bookid, (outcome, sourceid, title) in outcomes.items():
        myDB.upsert('library_check_books', {'AuthorID': authorid, 'Outcome': outcome, 'SourceID': sourceid,
                                            'SourceTitle': title}, {'BookID': bookid})


def _finish(myDB, state):
    _set_state(myDB, Step=ACTIVE[state['Step']], Finished=int(time.time()))
    if state['Step'] == UPDATE:
        bookbagofholding.CONFIG['SWITCH_SOURCE'] = 1
        bookbagofholding.config_write('API')
    logger.info('Library update: the %s is finished' % state['Step'])


metadata_jobs.HANDLERS[JOB] = _job


# UNDO #############################################################

def undo():
    """ Put back the details that the update changed. Returns an error message, or empty string """
    myDB = database.DBConnection()
    state = _state(myDB)
    if state['Step'] not in (UPDATED, UPDATE) or (state['Step'] == UPDATE and not state['Paused']):
        return 'There is no finished or paused update to undo.'
    if not os.path.isfile(state['Backup'] or ''):
        return 'The backup is gone, so this can not be undone.'
    source = state['Source']
    bookbagofholding.CONFIG['SWITCH_SOURCE'] = 0
    bookbagofholding.config_write('API')
    myDB.action('ATTACH DATABASE ? AS before', (state['Backup'],))
    try:
        # the books that were matched since, or that an admin matched just before
        changed = ('SELECT now.BookID FROM main.book_ids AS now, before.books AS old WHERE now.Source=? '
                   'AND now.BookID != now.SourceID AND old.BookID=now.BookID AND NOT EXISTS (SELECT 1 FROM '
                   'before.book_ids AS was WHERE was.BookID=now.BookID AND was.SourceID=now.SourceID AND '
                   'was.Fingerprint IS NOT NULL)')
        myDB.action('CREATE TEMP TABLE undo_books AS ' + changed, (source,))
        myDB.action('CREATE INDEX temp.undo_books_index ON undo_books (BookID)')
        # the update only changed the series of books that were edited by hand
        for names, which in ((', '.join(COLUMNS), 'CAST(ifnull(Manual, 0) AS INTEGER) = 0'),
                             ('SeriesDisplay', 'CAST(ifnull(Manual, 0) AS INTEGER) != 0')):
            myDB.action('UPDATE main.books SET (%s) = (SELECT %s FROM before.books AS old WHERE old.BookID='
                        'main.books.BookID) WHERE %s AND BookID IN (SELECT BookID FROM undo_books)' %
                        (names, names, which))
        myDB.action('DELETE FROM main.member WHERE BookID IN (SELECT BookID FROM undo_books)')
        myDB.action('INSERT INTO main.member SELECT * FROM before.member WHERE BookID IN (SELECT BookID FROM '
                    'undo_books) AND SeriesID IN (SELECT SeriesID FROM main.series)')
        myDB.action('DELETE FROM main.series WHERE SeriesID NOT IN (SELECT SeriesID FROM main.member)')
        myDB.action('DELETE FROM main.seriesauthors WHERE SeriesID NOT IN (SELECT SeriesID FROM main.series)')
        # authors go back to the source they had
        myDB.action('UPDATE main.author_ids SET Checked=0 WHERE Source=? AND AuthorID IN (SELECT AuthorID FROM '
                    'before.authors) AND AuthorID NOT IN (SELECT AuthorID FROM before.author_ids WHERE Source=? AND '
                    'Checked > 0)', (source, source))
        # this is last, because it's how we know which books to put back if we have to start again
        myDB.action('UPDATE main.book_ids SET Fingerprint=NULL WHERE Source=? AND How="admin" AND BookID IN (SELECT '
                    'BookID FROM undo_books)', (source,))
        myDB.action('DELETE FROM main.book_ids WHERE Source=? AND How != "admin" AND BookID != SourceID AND '
                    'BookID IN (SELECT BookID FROM undo_books)', (source,))
        count = myDB.match('SELECT count(DISTINCT BookID) AS n FROM undo_books')['n']
        myDB.action('DROP TABLE undo_books')
    finally:
        myDB.action('DETACH DATABASE before')
    myDB.action('UPDATE library_checks SET Status=? WHERE Status=?', (FINISHED, QUEUED))
    _set_state(myDB, Step=CHECKED, Paused=0, Finished=int(time.time()))
    logger.info('Library update: undone for %s books' % count)
    return ''


# THE REPORT #######################################################

# answers that an admin has given since the check count as well
_OUTCOME = ('CASE WHEN Outcome="matched" OR EXISTS (SELECT 1 FROM book_ids WHERE book_ids.BookID=books.BookID AND '
            'Source=?) THEN "matched" WHEN EXISTS (SELECT 1 FROM book_reviews WHERE book_reviews.BookID=books.BookID '
            'AND Decision IS NULL) THEN "uncertain" ELSE "unmatched" END')


def status():
    """ Everything the page needs to know, as a dict """
    myDB = database.DBConnection()
    state = _state(myDB)
    authors = {row['Status']: row['n'] for row in
               myDB.select('SELECT Status, count(*) AS n FROM library_checks GROUP BY Status')}
    books = {row['Outcome']: row['n'] for row in
             myDB.select('SELECT %s AS Outcome, count(*) AS n FROM library_check_books, books WHERE '
                         'books.BookID=library_check_books.BookID GROUP BY 1' % _OUTCOME, (state['Source'],))}
    total = myDB.match('SELECT count(DISTINCT AuthorID) AS authors, count(*) AS books FROM books')
    job = metadata_jobs.find_job(JOB, JOB)
    running = state['Step'] in ACTIVE and not state['Paused']
    stopped = running and (not job or job['Status'] not in metadata_jobs.UNFINISHED)
    label = (sources.source_named(state['Source']) or _source()).label
    left = authors.get(QUEUED, 0)
    hold = _source().state()
    waiting = running and bool(job) and job['Status'] in (metadata_jobs.WAITING, metadata_jobs.ATTENTION)
    reason = job['Reason'] if job and state['Step'] in ACTIVE else ''
    return {
        'step': state['Step'], 'paused': bool(state['Paused']) or stopped, 'source': label,
        'problem': problem(), 'reason': reason or ('' if hold.problem else hold.message),
        'held': waiting or bool(hold.message and not hold.unset),
        'backup': os.path.basename(state['Backup'] or ''),
        'authors': sum(authors.values()), 'done': sum(authors.values()) - left, 'failed': authors.get(FAILED, 0),
        'books': {name: books.get(name, 0) for name in (MATCHED, UNCERTAIN, UNMATCHED)},
        'library': dict(total), 'estimate': _estimate(total['authors'])
    }


def progress():
    """ Only what we are doing and how far it is, because status() has to count every book """
    myDB = database.DBConnection()
    state = _state(myDB)
    count = myDB.match('SELECT count(*) AS total, sum(Status!=?) AS done FROM library_checks', (QUEUED,))
    return {'step': state['Step'], 'paused': bool(state['Paused']), 'done': count['done'] or 0, 'total': count['total']}


def _estimate(authors):
    """ How long the check takes. That's at most two requests for each author """
    source = _source()
    requests = 2 * authors
    msg = 'The check needs up to {:,} requests to {}'.format(requests, source.label)
    limit = getattr(source, 'daily_limit', None)
    if limit and requests > limit:
        return msg + ', which allows {:,} a day, so it takes about {} days.'.format(limit, -(-requests // limit))
    minutes = max(1, round(requests * 1.5 / 60))
    if minutes < 90:
        return msg + ', and takes about {} minute{}.'.format(minutes, '' if minutes == 1 else 's')
    return msg + ', and takes about {} hours.'.format(round(minutes / 60))


def report(show=UNMATCHED, search='', start=0, limit=50):
    """ A page of the books with this outcome, or of the authors that failed. Returns (list of dicts, total) """
    myDB = database.DBConnection()
    args = []
    if show == FAILED:
        query = (' FROM library_checks, authors WHERE library_checks.AuthorID=authors.AuthorID AND '
                 'library_checks.Status=?')
        args.append(FAILED)
        columns, names = 'authors.AuthorID, AuthorName, Reason', 'AuthorName'
    else:
        query = (' FROM library_check_books, books, authors WHERE books.BookID=library_check_books.BookID AND '
                 'authors.AuthorID=books.AuthorID AND %s=?' % _OUTCOME)
        args += [_state(myDB)['Source'], show]
        columns = 'authors.AuthorID, AuthorName, books.BookID, BookName, books.Status, AudioStatus, SourceID, SourceTitle'
        names = 'AuthorName || " " || BookName'
    if search:
        query += ' AND %s LIKE ?' % names
        args.append('%' + search + '%')
    total = myDB.match('SELECT count(*) AS n' + query, args)['n']
    order = ' ORDER BY ' + (identity.OWNED + ' DESC, ' if show == UNCERTAIN else '') + 'AuthorName COLLATE NOCASE' + ('' if show == FAILED else ', BookName COLLATE NOCASE')
    rows = myDB.select('SELECT ' + columns + query + order + ' LIMIT ? OFFSET ?', args + [limit, start])
    rows = [dict(row) for row in rows]
    if show == UNCERTAIN:
        for row in rows:
            row.update(identity.question(myDB, row['BookID'], row['SourceID']))
    return rows, total
