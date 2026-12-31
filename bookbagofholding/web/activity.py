#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Lists downloads, the history, blocked releases and lookups, and changes them, for the new pages. The handlers that use
this are in web/activity_data.py.

A row of the table wanted is a download: Snatched while it runs, then Processed or Failed. Aborted means that the
download app gave up, and that the post-processor has not seen that yet.
"""

import time

import bookbagofholding
from bookbagofholding import logger, metadata_jobs
from bookbagofholding.database import DBConnection, add_to_blacklist
from bookbagofholding.formatter import check_int, dispName
from bookbagofholding.importer import update_totals
from bookbagofholding.metadata import hardcover, sources
from bookbagofholding.postprocess import delete_task, getDownloadProgress
from bookbagofholding.searchbook import have_providers, search_now
from bookbagofholding.web import books

PAGE = 60
RUNNING_PAGE = 20  # the page asks the download app about each of these, again and again
PATIENCE = 10  # seconds for asking about progress. An app that is off can take long for each answer
WRONG = 'Marked as the wrong book'

_SOURCE = """ FROM (SELECT wanted.rowid AS id, wanted.*, BookName, BookSub, BookImg, books.AuthorID, AuthorName,
    books.BookID AS Ours, CASE AuxInfo WHEN 'AudioBook' THEN AudioStatus ELSE books.Status END AS State
    FROM wanted LEFT JOIN books ON books.BookID=wanted.BookID LEFT JOIN authors ON authors.AuthorID=books.AuthorID)
    WHERE ifnull(NZBprov, '') != ''"""
RESULTS = {
    'running': " AND Status='Snatched'",
    'failed': " AND Status IN ('Failed', 'Aborted')",
    'finished': " AND ifnull(Status, '') NOT IN ('Snatched', 'Failed', 'Aborted')",
}
ORDERS = {'title': 'ifnull(BookName, NZBtitle) COLLATE NOCASE', 'provider': 'NZBprov COLLATE NOCASE',
          'date': "ifnull(NZBdate, '')"}

FAILURES = ('Failed', 'TypeMismatch', 'UnsupportedFileType')
REASONS = {'UserBlacklisted': 'Blocked by someone', 'Failed': 'The download failed',
           'TypeMismatch': 'It had the wrong type of file', 'UnsupportedFileType': 'It had no file that Bookbag can use',
           'TitleMismatch': 'It was a different book', 'Cancelled': 'Someone cancelled it',
           'Processed': 'It was downloaded before'}


def _kind(row):
    return books.AUDIOBOOK if row['AuxInfo'] == 'AudioBook' else books.EBOOK


def _provider(row):
    return dispName((row['NZBprov'] or '').strip('/'))


def _about(row):
    """ What every list says about a download or a release """
    ours = bool(row['Ours'])
    return {'id': row['id'], 'bookId': row['Ours'] or '', 'author': (row['AuthorName'] or '') if ours else '',
            'title': books.title_of(row) if ours else (row['NZBtitle'] or 'Unknown').replace('.', ' '),
            'cover': books.cover_link(row['BookImg']), 'kind': _kind(row).name, 'release': row['NZBtitle'] or '',
            'provider': _provider(row)}


def _words(q, *columns):
    where, args = '', []
    for word in q.split():
        where += ' AND (%s)' % ' OR '.join("ifnull(%s, '') LIKE ? ESCAPE '\\'" % column for column in columns)
        args += [books.like(word)] * len(columns)
    return where, args


def _size(row):
    """ The table has megabytes """
    try:
        return int(float(row['NZBsize']) * 1048576)
    except (TypeError, ValueError):
        return 0


# DOWNLOADING ######################################################


def list_running(offset=0):
    rows = DBConnection().select('SELECT *' + _SOURCE + RESULTS['running'] + ' ORDER BY NZBdate DESC, id DESC '
                                 'LIMIT %s OFFSET ?' % RUNNING_PAGE, (max(0, check_int(offset, 0)),))
    return {'total': count_running(), 'providers': have_providers(),
            'downloads': [{**_about(row), 'app': row['Source'] or '', 'date': row['NZBdate'] or ''} for row in rows]}


def count_running():
    return DBConnection().match('SELECT count(*) AS n' + _SOURCE + RESULTS['running'])['n']


def progress(ids):
    """ How far some downloads are, in percent. None for one that we don't know """
    started, found = time.time(), {}
    for downloadid in ids[:100]:
        row = DBConnection().match("SELECT Source, DownloadID FROM wanted WHERE rowid=? AND Status='Snatched'", (downloadid,))
        if not row:
            continue
        done = -1
        if row['Source'] not in (None, '', 'BLACKHOLE') and row['DownloadID'] and time.time() - started < PATIENCE:
            done = check_int(getDownloadProgress(row['Source'], row['DownloadID']), -1)
        found[downloadid] = done if 0 <= done <= 100 else None
    return {'progress': found, 'total': count_running()}  # after asking, because an app can say that one failed


def find(rowid):
    return DBConnection().match('SELECT *' + _SOURCE + ' AND id=?', (rowid,)) or None


def _set_wanted(row):
    DBConnection().action('UPDATE books SET %s=? WHERE BookID=?' % _kind(row).status, ('Wanted', row['Ours']))


def _release_book(row):
    """ Puts a book back on the Wanted list if none of its downloads are left. Returns whether it is there """
    if not row['Ours'] or row['State'] not in ('Snatched', 'Wanted'):
        return False
    if books.on_its_way(DBConnection(), {'BookID': row['Ours'], _kind(row).status: 'Snatched'}, _kind(row)):
        return False
    _set_wanted(row)
    return True


def _block(row):
    """ Never takes this release for this book again. This works with every setting, unlike the other reasons """
    if row['NZBurl']:
        add_to_blacklist(row['NZBurl'], row['NZBtitle'], row['NZBprov'], row['BookID'], _kind(row).library, 'UserBlacklisted')


def _search(rows):
    """ Looks for other releases right away. Returns whether it does """
    if not rows or not have_providers():
        return False
    for kind in (books.EBOOK, books.AUDIOBOOK):
        ids = [row['Ours'] for row in rows if _kind(row) is kind]
        if ids:
            search_now(ids, kind.library)
    return True


def running():
    return DBConnection().select('SELECT *' + _SOURCE + RESULTS['running'])


def cancel(user, rows, then, search):
    """ Cancels downloads. then is "other" to look for another release, "wanted" or "skipped" """
    free, silent = [], []
    for row in rows:
        if then == 'other':
            _block(row)
        if not books.cancel_download(row):
            silent.append(row['Source'])
        if _release_book(row):
            free.append(row)
            if then == 'skipped':
                books.set_state(user, [row['Ours']], [_kind(row)], 'skipped')
    return {'count': len(rows), 'searching': then == 'other' and search and _search(free),
            'silent': sorted(set(silent))}


# HISTORY ##########################################################


def list_history(q='', result='', provider='', sort='date', direction='desc', offset=0):
    myDB = DBConnection()
    where, args = _words(q, 'NZBtitle', 'BookName', 'AuthorName')
    where = RESULTS.get(result, '') + where
    if provider:
        where += ' AND NZBprov=?'
        args.append(provider)
    rows = myDB.select('SELECT *%s%s ORDER BY %s %s, id DESC LIMIT %s OFFSET ?' % (
        _SOURCE, where, ORDERS.get(sort, ORDERS['date']), 'ASC' if direction == 'asc' else 'DESC', PAGE),
        args + [max(0, check_int(offset, 0))])
    names = myDB.select("SELECT DISTINCT NZBprov FROM wanted WHERE ifnull(NZBprov, '') != ''")
    return {
        'total': myDB.match('SELECT count(*) AS n' + _SOURCE + where, args)['n'],
        'providers': sorted(({'id': row['NZBprov'], 'name': _provider(row)} for row in names),
                            key=lambda p: p['name'].casefold()),
        'downloads': [{
            **_about(row), 'app': row['Source'] or '', 'date': row['NZBdate'] or '', 'size': _size(row),
            'result': _result(row), 'note': row['DLResult'] or '', 'again': not why_not_again(row)} for row in rows]}


def _result(row):
    return {'Snatched': 'running', 'Failed': 'failed', 'Aborted': 'failed'}.get(row['Status'], 'finished')


def why_not_again(row):
    """ Why someone can't try another release instead of this one. Empty if they can """
    if not row['Ours']:
        return 'Bookbag does not have this book any more.'
    if row['Status'] == 'Snatched' or books.on_its_way(
            DBConnection(), {'BookID': row['Ours'], _kind(row).status: 'Snatched'}, _kind(row)):
        return 'This book is downloading now.'
    if _result(row) == 'failed' and row['State'] in ('Open', 'Have'):
        return 'This book is in the library already.'
    return ''


def try_another(row, search):
    """ Blocks the release for this book, and looks for another one. Also for a finished download with the wrong book """
    myDB = DBConnection()
    _block(row)
    if row['Status'] == 'Aborted' and row['DownloadID']:
        delete_task(row['Source'], row['DownloadID'], True)
    if _result(row) == 'finished':
        myDB.action("UPDATE wanted SET Status='Failed', DLResult=? WHERE rowid=?", (WRONG, row['id']))
        logger.info('%s was the wrong book, or damaged' % row['NZBtitle'])
    else:
        myDB.action("UPDATE wanted SET Status='Failed' WHERE rowid=?", (row['id'],))
    _set_wanted(row)
    update_totals(row['AuthorID'])
    return {'searching': search and _search([row])}


def forget(row):
    """ Removes an entry from the history """
    if row['Status'] == 'Aborted':  # the post-processor would have put the book back on the Wanted list
        books.cancel_download(row)
        _release_book(row)
    else:
        DBConnection().action('DELETE FROM wanted WHERE rowid=?', (row['id'],))


def clear(user, results):
    myDB, count = DBConnection(), 0
    for result in results:
        rows = myDB.select('SELECT *' + _SOURCE + RESULTS[result])
        count += len(rows)
        if result == 'running':
            cancel(user, rows, 'wanted', False)
        for row in rows if result != 'running' else ():
            forget(row)
    logger.info('Cleared %s entries from the history' % count)
    return count


# BLOCKED ##########################################################


def _works(reason):
    """ Whether the settings let this reason block a release """
    config = bookbagofholding.CONFIG
    return reason == 'UserBlacklisted' or bool(config['BLACKLIST_PROCESSED']) or (
        reason in FAILURES and bool(config['BLACKLIST_FAILED']))


_BLOCKED = """ FROM (SELECT blacklist.rowid AS id, blacklist.*, BookName, BookSub, BookImg, AuthorName, books.BookID AS Ours
    FROM blacklist LEFT JOIN books ON books.BookID=blacklist.BookID LEFT JOIN authors ON authors.AuthorID=books.AuthorID)
    WHERE 1=1"""


def list_blocked(q='', reason='', offset=0):
    myDB = DBConnection()
    where, args = _words(q, 'NZBtitle', 'BookName', 'AuthorName')
    if reason:
        where += ' AND Reason=?'
        args.append(reason)
    rows = myDB.select('SELECT *%s%s ORDER BY DateAdded DESC, id DESC LIMIT %s OFFSET ?' % (_BLOCKED, where, PAGE),
                       args + [max(0, check_int(offset, 0))])
    return {
        'total': myDB.match('SELECT count(*) AS n' + _BLOCKED + where, args)['n'],
        'reasons': [{'id': row['Reason'], 'name': REASONS.get(row['Reason'], row['Reason'])} for row in
                    myDB.select("SELECT DISTINCT Reason FROM blacklist WHERE ifnull(Reason, '') != '' ORDER BY Reason")],
        'releases': [{**_about(row), 'date': row['DateAdded'] or '', 'reason': REASONS.get(row['Reason'], row['Reason'] or ''),
                      'onlyThisBook': row['Reason'] == 'UserBlacklisted', 'works': _works(row['Reason'])}
                     for row in rows]}


def unblock(rowid):
    return DBConnection().action('DELETE FROM blacklist WHERE rowid=?', (rowid,)).rowcount


def unblock_all(reason=''):
    logger.info('Cleared the list of blocked releases' + (' where the reason is %s' % reason if reason else ''))
    if reason:
        return DBConnection().action('DELETE FROM blacklist WHERE Reason=?', (reason,)).rowcount
    return DBConnection().action('DELETE FROM blacklist').rowcount


# LOOKUPS ##########################################################

JOBS = {'author': 'Author', 'book': 'Book', 'csv': 'Book from a CSV file', 'library': 'Admin task'}
CAN_RETRY = (metadata_jobs.RETRYING, metadata_jobs.ATTENTION, metadata_jobs.NOT_FOUND, metadata_jobs.FAILED,
             metadata_jobs.CANCELLED)


def hold():
    """ Why the lookups wait, and whether an admin can end that """
    notices, later = ' '.join(sources.notices()), metadata_jobs.count_held()
    message = notices or metadata_jobs.held()
    if later and not message:  # the source is available again, but these don't know that
        message = '%s lookup%s waiting until later.' % (later, ' is' if later == 1 else 's are')
    return message, bool(notices or later)


def list_lookups(show='unfinished', q='', offset=0):
    jobs, total = metadata_jobs.list_jobs(show if show in metadata_jobs.FILTERS else 'unfinished', q,
                                          max(0, check_int(offset, 0)), PAGE)
    myDB, now = DBConnection(), time.time()
    message, can_end = hold()
    found = []
    for job in jobs:
        table = {'author': ('authors', 'AuthorID'), 'book': ('books', 'BookID')}.get(job['JobType'])
        known = table and myDB.match('SELECT 1 AS known FROM %s WHERE %s=?' % table, (job['JobKey'],))
        waits = job['Status'] in metadata_jobs.UNFINISHED and job['Status'] != metadata_jobs.RUNNING
        found.append({
            'id': job['JobID'], 'type': job['JobType'], 'what': JOBS.get(job['JobType'], job['JobType']),
            'title': job['Title'] or job['JobKey'], 'key': job['JobKey'] if known else '',
            'by': job['Requester'] or '', 'status': job['Status'], 'reason': job['Reason'] or '',
            'tries': job['Attempts'], 'next': job['NextTry'] if waits and job['NextTry'] > now else 0,
            'retry': job['Status'] in CAN_RETRY, 'front': waits, 'cancel': job['Status'] in metadata_jobs.UNFINISHED})
    return {'total': total, 'lookups': found, 'hold': message, 'canEndHold': can_end,
            'hardcoverLeft': hardcover.requests_left()}
