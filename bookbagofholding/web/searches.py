#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Lists the searches for wanted books, and changes their pace, for the page Searches. The handlers that use this are in
web/activity_data.py, and the searches themselves are in search_queue.py and indexers.py.
"""

import time

import bookbagofholding
from bookbagofholding import indexers, logger, search_queue
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import check_int
from bookbagofholding.searchbook import SEARCHING, have_providers
from bookbagofholding.web import books

PAGE = 60

# What each list has. Someone can ask for a book that is stopped, and then it is in line once more
LISTS = {
    'next': ('Urgent=2 OR (Stopped=0 AND Held=0 AND Due<=:now)', 'Urgent DESC, Due, id'),
    'later': ('Urgent<2 AND Stopped=0 AND (Held=1 OR Due>:now)', 'Held DESC, Due, id'),
    'stopped': ('Stopped>0', 'Stopped DESC, id'),
    'done': ('Time IS NOT NULL', 'Time DESC, id'),
}
_BOOK = 'SELECT books.BookID, BookName, BookSub, BookImg, AuthorName, books.Status, books.AudioStatus'
_JOIN = ' JOIN books USING (BookID) JOIN authors ON authors.AuthorID=books.AuthorID'
_WANTED = " WHERE CASE q.Library WHEN 'AudioBook' THEN books.AudioStatus ELSE books.Status END = 'Wanted'"
_QUEUE = (_BOOK + ', q.rowid AS id, q.Library, Due, Urgent, Failures, Stopped, Held, last.Time, last.Result, last.Found '
          'FROM search_queue AS q LEFT JOIN book_searches AS last USING (BookID, Library)' + _JOIN + _WANTED)
_DONE = (_BOOK + ', last.rowid AS id, last.Library, 0 AS Due, 0 AS Urgent, 0 AS Failures, 0 AS Stopped, '
         '0 AS Held, Time, Result, Found FROM book_searches AS last' + _JOIN + ' WHERE 1=1')


def _query(show, q):
    where, order = LISTS[show]
    values = {'now': int(time.time())}
    text = ' FROM (%s) WHERE (%s) AND Library IN (%s)' % (
        _DONE if show == 'done' else _QUEUE, where, ', '.join("'%s'" % name for name in search_queue.libraries()))
    for number, word in enumerate(q.split()):
        text += " AND (BookName LIKE :w%s ESCAPE '\\' OR AuthorName LIKE :w%s ESCAPE '\\')" % (number, number)
        values['w%s' % number] = books.like(word)
    return text, order, values


def _kind(row):
    return books.AUDIOBOOK if row['Library'] == 'AudioBook' else books.EBOOK


def _about(row):
    return {'id': row['id'], 'bookId': row['BookID'], 'title': books.title_of(row), 'author': row['AuthorName'],
            'cover': books.cover_link(row['BookImg']), 'kind': _kind(row).name}


def list_searches(show='next', q='', offset=0):
    text, order, values = _query(show, q)
    myDB = DBConnection()
    rows = myDB.select('SELECT *%s ORDER BY %s LIMIT %s OFFSET :offset' % (text, order, PAGE),
                       {**values, 'offset': max(0, check_int(offset, 0))})
    return {
        'total': _count(show, q),
        'searches': [{
            **_about(row), 'due': row['Due'], 'asked': row['Urgent'] == search_queue.CHOSEN, 'failures': row['Failures'],
            'held': bool(row['Held'] and not row['Stopped']),
            'searching': (row['BookID'], row['Library']) in SEARCHING,
            'lastSearch': {'time': row['Time'], 'result': row['Result'], 'found': row['Found']} if row['Time'] else None}
            for row in rows]}


def _count(show, q=''):
    text, _, values = _query(show, q)
    return DBConnection().match('SELECT count(*) AS n' + text, values)['n']


def _now():
    found, myDB = [], DBConnection()
    for bookid, library in sorted(tuple(SEARCHING)):
        row = myDB.match(_BOOK + ", ? AS id, ? AS Library FROM books JOIN authors ON authors.AuthorID=books.AuthorID "
                         "WHERE books.BookID=?", ('%s %s' % (library, bookid), library, bookid))
        if row:
            found.append(_about(row))
    return found


def _why_nothing(due):
    """ Why no search runs, and until when. The page has nothing to say while they run """
    if not have_providers():
        return 'none', 0
    if search_queue.paused():
        return 'paused', 0
    if not search_queue.have_providers():
        return 'feeds', 0
    holds = [search_queue.hold(library) for library in search_queue.libraries()]
    if due and all(holds):
        return 'limits', min(holds)
    asked = DBConnection().match('SELECT 1 AS n FROM search_queue WHERE Urgent>0 AND (Stopped=0 OR Urgent=2) LIMIT 1')
    return ('' if asked or search_queue.scheduled() else 'off'), 0


def _held():
    return ' FROM (%s) WHERE Held=1 AND Stopped=0 AND Library IN (%s)' % (
        _QUEUE, ', '.join("'%s'" % name for name in search_queue.libraries()))


def searched_books():
    """ What stop_searched() would do, for each kind of book """
    return {kind.name: search_queue.searched(library) for library, kind in _kinds().items()}


def _kinds():
    return {library: _kind({'Library': library}) for library in search_queue.libraries()}


def stop_searched(kinds):
    """ Stops with the books of these kinds that were searched for without a result. Returns how many """
    return sum(search_queue.stop_searched(library) for library, kind in _kinds().items() if kind.name in kinds)


def status():
    """ How far the searches are, and what the indexers still allow """
    counts = {show: _count(show) for show in LISTS}
    why, until = _why_nothing(counts['next'])
    today = DBConnection().match('SELECT count(*) AS n, ifnull(sum(Result=?), 0) AS found FROM book_searches WHERE Time>?',
                                 ('downloaded', int(time.time()) - indexers.DAY))
    config = bookbagofholding.CONFIG
    return {
        'now': _now(), 'run': search_queue.progress(), 'counts': counts, 'why': why, 'until': until,
        'today': today['n'], 'foundToday': today['found'], 'aDay': search_queue.books_a_day(),
        'indexers': indexers.report(), 'held': DBConnection().match('SELECT count(*) AS n' + _held())['n'],
        'pace': {name: check_int(config[key], 0) for name, key in PACE.items()}}


PACE = {'share': 'SEARCH_SHARE', 'assumed': 'SEARCH_ASSUMED', 'min': 'SEARCH_MINDAYS', 'max': 'SEARCH_MAXDAYS',
        'tries': 'SEARCH_TRIES'}
RANGES = {'share': (1, 100, 'The share of the limits'), 'assumed': (1, 1000000, 'The limit to assume'),
          'min': (1, 365, 'The shortest wait'), 'max': (1, 365, 'The longest wait'), 'tries': (0, 100, 'The number of searches')}


def pause(on):
    bookbagofholding.CONFIG['SEARCH_PAUSED'] = int(on)
    bookbagofholding.config_write('SearchScan')
    logger.info('Someone %s the searches for wanted books' % ('paused' if on else 'continued'))
    search_queue.wake()


def set_pace(values):
    """ Saves the pace, and the limits of the indexers. Returns what is wrong with them, or an empty string """
    found = {}
    for name, (least, most, title) in RANGES.items():
        found[name] = check_int(values.get(name), -1)
        if not least <= found[name] <= most:
            return '%s must be a number from %s to %s.' % (title, least, most)
    if found['min'] > found['max']:
        return 'The shortest wait can not be longer than the longest one.'
    limits = {}
    for provider in indexers.providers():
        for setting, name in (('APILIMIT', 'limit'), ('DLLIMIT', 'downloads')):
            text = values.get('%s_%s' % (name, provider['NAME']))
            if text is not None:
                number = check_int(text or 0, -1)
                if number < 0:
                    return 'The limits must be numbers, or empty.'
                limits[provider['NAME'], setting] = number
    for name, key in PACE.items():
        bookbagofholding.CONFIG[key] = found[name]
    for provider in indexers.providers():
        for setting in ('APILIMIT', 'DLLIMIT'):
            provider[setting] = limits.get((provider['NAME'], setting), provider.get(setting, 0))
    bookbagofholding.config_write()
    search_queue.wake()
    return ''
