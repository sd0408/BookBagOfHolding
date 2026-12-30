#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Lists what friends asked for, and stops a request, for the new pages. bookrequests.py remembers them, and the handlers
that use this are in web/search_data.py.
"""

from bookbagofholding import bookrequests, metadata_jobs
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import check_int
from bookbagofholding.searchbook import SEARCHING, have_providers
from bookbagofholding.web import books

LIBRARIES = {kind.library: kind for kind in (books.EBOOK, books.AUDIOBOOK)}
PAGE = 60

# State is the status of the book, or that of the lookup if the book isn't in the library yet
_SOURCE = """ FROM (SELECT book_requests.*, books.BookName, BookSub, BookImg, books.AuthorID, AuthorName, users.UserName,
    ifnull(CASE Library WHEN 'AudioBook' THEN AudioStatus ELSE books.Status END, '') AS State,
    ifnull((SELECT max(Status IN (%s)) FROM metadata_jobs WHERE JobType='book' AND JobKey=book_requests.BookID), 0)
        AS Lookup, books.BookID AS Ours
    FROM book_requests JOIN users ON users.UserID=book_requests.UserID
    LEFT JOIN books ON books.BookID=book_requests.BookID
    LEFT JOIN authors ON authors.AuthorID=books.AuthorID) AS asked
    LEFT JOIN book_searches AS last ON last.BookID=asked.BookID AND last.Library=asked.Library
    WHERE 1=1""" % ', '.join("'%s'" % status for status in metadata_jobs.UNFINISHED)
_OPEN = " AND (State='Snatched' OR (Stopped='' AND (State='Wanted' OR (Ours IS NULL AND Lookup))))"
VIEWS = {'all': '', 'open': _OPEN, 'ready': " AND State IN ('Open', 'Have')"}


def _whose(user):
    """ Friends see their own requests, and the people who look after the library everyone's """
    return (' AND UserID=?', [user['UserID']]) if bookrequests.is_friend(user) else ('', [])


def count_open(user):
    where, args = _whose(user)
    return DBConnection().match('SELECT count(*) AS n' + _SOURCE + _OPEN + where, args)['n']


def _state(row):
    if row['State'] in ('Open', 'Have'):
        return 'ready'
    if row['State'] == 'Snatched':
        return 'downloading'
    if row['Stopped']:
        return 'stopped'
    if not row['Ours']:
        return 'lookup' if row['Lookup'] else 'unknown'
    if row['State'] != 'Wanted':
        return 'stopped'  # someone changed the book itself
    return 'searching' if (row['BookID'], row['Library']) in SEARCHING else 'wanted'


def list_requests(user, view='all', offset=0):
    where, args = _whose(user)
    where = VIEWS.get(view, '') + where
    myDB = DBConnection()
    rows = myDB.select('SELECT asked.*, last.Time AS Searched, Result, Found' + _SOURCE + where +
                       ' ORDER BY asked.Time DESC, RequestID DESC LIMIT %s OFFSET ?' % PAGE,
                       args + [max(0, check_int(offset, 0))])
    return {
        'total': myDB.match('SELECT count(*) AS n' + _SOURCE + where, args)['n'], 'providers': have_providers(),
        'requests': [{
            'id': row['RequestID'], 'bookId': row['Ours'] or '', 'title': books.title_of(row) if row['Ours'] else row['Title'],
            'author': row['AuthorName'] or '', 'cover': books.cover_link(row['BookImg']),
            'kind': LIBRARIES[row['Library']].name, 'state': _state(row), 'time': row['Time'], 'by': row['UserName'],
            'lastSearch': {'time': row['Searched'], 'result': row['Result'], 'found': row['Found']}
            if row['Searched'] else None} for row in rows]}


def find(user, requestid):
    """ A request that this person may stop, or None """
    where, args = _whose(user)
    return DBConnection().match('SELECT asked.*' + _SOURCE + ' AND RequestID=?' + where, [requestid] + args) or None


def take_back(user, row):
    """ A friend doesn't want a book any more. It stays on the Wanted list if somebody else does """
    myDB, asked = DBConnection(), (row['BookID'], row['Library'])
    myDB.action('DELETE FROM book_requests WHERE RequestID=?', (row['RequestID'],))
    if not row['Made']:
        return
    other = myDB.match("SELECT RequestID FROM book_requests WHERE BookID=? AND Library=? AND Stopped=''", asked)
    if other:
        myDB.action('UPDATE book_requests SET Made=1 WHERE RequestID=?', (other['RequestID'],))
    elif row['State'] == 'Wanted':
        books.set_state(user, [row['BookID']], [LIBRARIES[row['Library']]], 'skipped')


def stop(user, row):
    """ Stops looking for a book that friends asked for, whoever asked, and cancels its download """
    kind = LIBRARIES[row['Library']]
    DBConnection().action('UPDATE book_requests SET Stopped=?, Made=0 WHERE BookID=? AND Library=?',
                          (user['UserName'], row['BookID'], row['Library']))
    if row['Ours'] and row['State'] in ('Wanted', 'Snatched'):
        books.cancel_downloads(row, kind)
        books.set_state(user, [row['BookID']], [kind], 'skipped')
