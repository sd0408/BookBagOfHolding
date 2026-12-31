#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Finds and changes authors and series for the new pages. The handlers that use this are in web/author_data.py, and
web/adding.py is about authors and books that we don't have yet.
"""

import datetime
import os

import bookbagofholding
from bookbagofholding import logger, metadata_jobs
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import check_int
from bookbagofholding.importer import addAuthorToDB, author_notice, never_loaded
from bookbagofholding.web import books
from bookbagofholding.web.books import EBOOK, PAGE, connect

HAVE = "('Open', 'Have')"
WANTED = "('Wanted', 'Snatched')"
# What there is nothing to do for when someone wants every missing book
LEAVE = "('Open', 'Have', 'Snatched', 'Ignored')"
# What the pages call the values of Status. Loading is not one, because that passes
STATES = {'following': 'Active', 'paused': 'Paused', 'ignored': 'Ignored'}
STATE_OF = {'Paused': 'paused', 'Ignored': 'ignored', 'Skipped': 'paused'}
IGNORED = "authors.Status='Ignored'"
PAUSED = "authors.Status IN ('Paused', 'Skipped')"
LOADING = ("AuthorID IN (SELECT JobKey FROM metadata_jobs WHERE JobType='author' AND Status IN (%s))"
           % ', '.join("'%s'" % status for status in metadata_jobs.UNFINISHED))
NEW = {'ebook': 'NewBooks', 'audiobook': 'NewAudio'}  # the column with the status for new books
SETTING = {'ebook': 'NEWBOOK_STATUS', 'audiobook': 'NEWAUDIO_STATUS'}


def portrait(image):
    return '' if 'nophoto' in (image or 'nophoto') else books.cover_link(image)


def _counted(kinds):
    """ Every author with their numbers of books """
    both = ' AND '.join("ifnull(%s, '')='Ignored'" % kind.status for kind in kinds) or '0'
    sums = ''.join(", sum({0} IN {2}) AS {1}Have, sum({0} IN {3}) AS {1}Wanted, sum(ifnull({0}, '') NOT IN {4}) AS "
                   "{1}Missing".format(kind.status, kind.name, HAVE, WANTED, LEAVE) for kind in kinds)
    have = ' + '.join('ifnull(%sHave, 0)' % kind.name for kind in kinds) or '0'
    return ('(SELECT authors.*, author_key(AuthorName) AS Name, ifnull(Known, 0) AS Books, %s AS Files%s FROM authors '
            'LEFT JOIN (SELECT AuthorID AS ID, sum(NOT (%s)) AS Known%s FROM books GROUP BY AuthorID) ON ID=AuthorID) '
            'AS authors' % (have, ''.join(', ifnull(%s%s, 0) AS %s%s' % (k.name, n, k.name, n)
                                          for k in kinds for n in ('Have', 'Wanted', 'Missing')), both, sums))


VIEWS = {
    'following': 'NOT (%s OR %s)' % (PAUSED, IGNORED), 'paused': PAUSED, 'ignored': IGNORED,
    'nothing': 'NOT %s AND Files=0' % IGNORED, 'all': 'NOT ' + IGNORED,
}


def list_authors(user, view='following', q='', letter='', sort='name', direction='asc', offset=0):
    kinds = books.kinds_for(user)
    myDB, source = connect(), _counted(kinds)
    where, args = [VIEWS.get(view, VIEWS['all'])], []
    for word in q.split()[:10]:
        where.append("AuthorName LIKE ? ESCAPE '\\'")
        args.append(books._like(word))
    if letter == '#':
        where.append("NOT substr(Name, 1, 1) BETWEEN 'a' AND 'z'")
    elif letter:
        where.append('substr(Name, 1, 1)=?')
        args.append(letter[:1].casefold())
    columns = {'name': 'Name', 'books': 'Books', 'added': "ifnull(DateAdded, '')", 'latest': "ifnull(LastDate, '')"}
    if kinds:
        columns['wanted'] = ' + '.join(kind.name + 'Wanted' for kind in kinds)
    columns.update({kind.name: kind.name + 'Have' for kind in kinds})
    way = 'DESC' if direction == 'desc' else 'ASC'
    where = ' WHERE ' + ' AND '.join('(%s)' % part for part in where)
    rows = myDB.select('SELECT *, %s AS Busy FROM %s%s ORDER BY %s %s, Name, AuthorID LIMIT %s OFFSET ?'
                       % (LOADING, source, where, columns.get(sort, 'Name'), way, PAGE),
                       args + [max(0, check_int(offset, 0))])
    counts = myDB.match('SELECT count(*) AS total, %s FROM %s' % (
        ', '.join('ifnull(sum(%s), 0) AS "%s"' % (part, name) for name, part in VIEWS.items()), source))
    return {
        'total': myDB.match('SELECT count(*) AS n FROM ' + source + where, args)['n'],
        'counts': {name: counts[name] for name in VIEWS},
        'authors': [{
            'id': row['AuthorID'], 'name': row['AuthorName'], 'image': portrait(row['AuthorImg']),
            'state': STATE_OF.get(row['Status'], 'following'), 'loading': bool(row['Busy']), 'books': row['Books'],
            'kinds': {k.name: {'have': row[k.name + 'Have'], 'wanted': row[k.name + 'Wanted'],
                               'missing': row[k.name + 'Missing']} for k in kinds},
        } for row in rows]}


# ONE AUTHOR #######################################################


def find(authorid):
    return DBConnection().match('SELECT * FROM authors WHERE AuthorID=?', (authorid,))


def _loading(authorid):
    """ Whether the books of this author still have to load, with the number of lookups that go first """
    job = metadata_jobs.find_job('author', authorid)
    if not job or job['Status'] not in metadata_jobs.UNFINISHED:
        return None
    ahead = DBConnection().match(
        'SELECT count(*) AS n FROM metadata_jobs WHERE Status IN (%s) AND (Priority < ? OR (Priority=? AND JobID < ?))'
        % ', '.join('"%s"' % status for status in metadata_jobs.UNFINISHED),
        (job['Priority'], job['Priority'], job['JobID']))['n']
    running = job['Status'] == metadata_jobs.RUNNING
    return {'running': running, 'ahead': 0 if running else ahead, 'reason': job['Reason'] or metadata_jobs.held()}


def new_books(row, kind):
    """ What happens with new books of this kind: a status, and whether that is a choice for this author """
    own = row[NEW[kind.name]] or ''
    status = own or bookbagofholding.CONFIG[SETTING[kind.name]]
    return {'wanted': status == 'Wanted', 'own': bool(own)}


def author_details(user, authorid):
    row = find(authorid)
    if not row:
        return None
    kinds = books.kinds_for(user)
    myDB, counts = DBConnection(), {}
    for view in ('all', 'library', 'wanted', 'skipped', 'ignored'):
        source, args = books._filters(kinds, user, view=view, author=authorid)
        counts[view] = myDB.match('SELECT count(*) AS n' + source, args)['n']
    numbers = {}
    for kind in kinds:
        found = myDB.match(
            "SELECT ifnull(sum({0} IN {1}), 0) AS have, ifnull(sum({0} IN {2}), 0) AS wanted, "
            "ifnull(sum(ifnull({0}, '') NOT IN {3}), 0) AS missing FROM books WHERE AuthorID=?".format(
                kind.status, HAVE, WANTED, LEAVE), (authorid,))
        numbers[kind.name] = {**dict(found), 'new': new_books(row, kind)}
    title, text = author_notice(authorid)
    return {
        'id': authorid, 'name': row['AuthorName'], 'image': portrait(row['AuthorImg']),
        'state': STATE_OF.get(row['Status'], 'following'), 'born': row['AuthorBorn'] or '',
        'died': row['AuthorDeath'] or '', 'neverLoaded': never_loaded(authorid), 'loading': _loading(authorid),
        'notice': {'title': title, 'text': text} if title else None, 'counts': counts, 'kinds': numbers,
        'series': len(_series_of(authorid)),
    }


def set_state(authorids, state):
    """ Returns how many authors there were """
    myDB = DBConnection()
    found = [row for row in map(find, dict.fromkeys(authorids)) if row]
    for row in found:
        myDB.action('UPDATE authors SET Status=? WHERE AuthorID=?', (STATES[state], row['AuthorID']))
        logger.info('Status set to "%s" for "%s"' % (STATES[state], row['AuthorName']))
    return len(found)


def refresh(authorids, requester):
    """ Looks for new books. Returns how many authors go in the queue """
    found = [row for row in map(find, dict.fromkeys(authorids)) if row]
    few = len(found) <= 5
    for row in found:
        # the covers and the portrait are only loaded again for someone who looks at a few authors
        addAuthorToDB(authorid=row['AuthorID'], refresh=few, wait=False, requester=requester,
                      priority=metadata_jobs.PRIORITY_USER if few else metadata_jobs.PRIORITY_BULK)
    return len(found)


def remove(authorids, files):
    """ Forgets authors and their books. Returns the names of authors who stay, because a file could not be deleted """
    myDB, failed = DBConnection(), []
    for row in filter(None, map(find, dict.fromkeys(authorids))):
        if files:
            left = False
            for book in myDB.select('SELECT * FROM books WHERE AuthorID=?', (row['AuthorID'],)):
                for kind in (EBOOK, books.AUDIOBOOK):
                    left = not books.delete_files(book, kind) or left
            if left:
                failed.append(row['AuthorName'])
                continue
        job = metadata_jobs.find_job('author', row['AuthorID'])
        if job:
            metadata_jobs.cancel(job['JobID'])
        myDB.action('DELETE FROM authors WHERE AuthorID=?', (row['AuthorID'],))
        logger.info('Removed %s and their books%s' % (row['AuthorName'], ' and files' if files else ''))
    return failed


def set_new_books(authorid, choices):
    """ choices has a kind with True to get new books, False to skip them, or None to do what the settings say """
    myDB = DBConnection()
    for kind, wanted in choices.items():
        status = None if wanted is None else 'Wanted' if wanted else 'Skipped'
        myDB.action('UPDATE authors SET %s=? WHERE AuthorID=?' % NEW[kind], (status, authorid))


def get_missing(user, kinds, search, source, args):
    """ Gets every book that isn't there and that nobody ignored. source is the rest of a query with books in it.
        Returns how many books are on their way now """
    myDB = DBConnection()
    found = {'count': 0, 'searching': False}
    for kind in kinds:
        ids = [row['BookID'] for row in myDB.select(
            "SELECT DISTINCT books.BookID FROM books%s AND ifnull(books.%s, '') NOT IN %s"
            % (source, kind.status, LEAVE), args)]
        if ids:
            got = books.get_books(user, ids, [kind], search)
            found = {'count': found['count'] + got['count'], 'searching': found['searching'] or got['searching']}
    return found


def _date(value):
    try:
        datetime.date.fromisoformat(value)
        return len(value) == 10
    except ValueError:
        return False


def save_author(row, values):
    """ Returns what is wrong with the values, or an empty string after saving them """
    values = {name: ' '.join(value.split()) for name, value in values.items()}
    if not values['name']:
        return 'An author needs a name.'
    for name in ('born', 'died'):
        if values[name] and not _date(values[name]):
            return 'Write the dates like 1975-12-19.'
    myDB = DBConnection()
    other = myDB.match('SELECT AuthorID FROM authors WHERE AuthorName=? COLLATE NOCASE AND AuthorID != ?',
                       (values['name'], row['AuthorID']))
    if other:
        return 'There already is an author with this name.'
    myDB.upsert('authors', {'AuthorName': values['name'], 'AuthorBorn': values['born'] or None,
                            'AuthorDeath': values['died'] or None, 'Manual': '1' if values['keep'] == '1' else '0'},
                {'AuthorID': row['AuthorID']})
    set_new_books(row['AuthorID'], {kind: {'wanted': True, 'skipped': False}.get(values[kind])
                                    for kind in NEW if kind in values})
    logger.info('Updated the details of %s' % values['name'])
    return ''


def set_portrait(authorid, address='', content=None):
    content, problem = books.load_picture(address, content)
    if problem:
        return problem
    name = '%s.jpg' % authorid
    with open(os.path.join(bookbagofholding.CACHEDIR, 'author', name), 'wb') as f:
        f.write(content)
    DBConnection().upsert('authors', {'AuthorImg': 'cache/author/' + name}, {'AuthorID': authorid})
    return ''


# SERIES ###########################################################


def _series_of(authorid):
    return DBConnection().select(
        "SELECT DISTINCT series.SeriesID, SeriesName FROM series, member, books WHERE series.SeriesID=member.SeriesID "
        "AND member.BookID=books.BookID AND books.AuthorID=? AND NOT (ifnull(books.Status, '')='Ignored' AND "
        "ifnull(AudioStatus, '')='Ignored') ORDER BY SeriesName COLLATE NOCASE", (authorid,))


def series_books(user, seriesid):
    """ The books of a series, in their order """
    kinds = books.kinds_for(user)
    rows = connect().select(
        'SELECT %s, SeriesNum FROM books, authors, member WHERE books.AuthorID=authors.AuthorID AND '
        'member.BookID=books.BookID AND SeriesID=? AND %s ORDER BY title_key(BookName)'
        % (books.COLUMNS.replace('BookID,', 'books.BookID,', 1) % books._added(kinds),
           books._view_filter('all', kinds)[0]), (seriesid,))
    found = [{**books._summary(row, kinds), 'number': row['SeriesNum'] or ''} for row in rows]

    def place(book):
        try:
            return 0, float(book['number'].split('-')[0])
        except ValueError:
            return 1, 0  # without a number
    return sorted(found, key=place)


def author_series(user, authorid):
    return [{'id': row['SeriesID'], 'name': row['SeriesName'], 'books': series_books(user, row['SeriesID'])}
            for row in _series_of(authorid)]


def series_details(user, seriesid):
    row = DBConnection().match('SELECT SeriesID, SeriesName FROM series WHERE SeriesID=?', (seriesid,))
    return {'id': row['SeriesID'], 'name': row['SeriesName'], 'books': series_books(user, seriesid)} if row else None
