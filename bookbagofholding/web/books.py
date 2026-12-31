#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Finds and changes books for the pages: the list, one book, wanted books and releases. The handlers that use this
are in web/book_data.py.
"""

import html
import os
import re
import time
from shutil import rmtree
from urllib.parse import unquote_plus

import bookbagofholding
from bookbagofholding import bookrequests, logger
from bookbagofholding.cache import fetchURL
from bookbagofholding.calibre import calibredb
from bookbagofholding.common import scheduleJob
from bookbagofholding.database import DBConnection, add_to_blacklist
from bookbagofholding.downloadmethods import DirectDownloadMethod, NZBDownloadMethod, TORDownloadMethod
from bookbagofholding.formatter import check_int, getList, now, sortDefinite, surnameFirst
from bookbagofholding.importer import update_totals
from bookbagofholding.manualbook import searchItem
from bookbagofholding.metadata.languages import same_language
from bookbagofholding.metadata.library import update_series_totals
from bookbagofholding.postprocess import delete_task
from bookbagofholding.resultlist import clean_name, clean_release, content_problem, release_score
from bookbagofholding.searchbook import SEARCHING, have_providers, search_now
from bookbagofholding.web.answers import perms_of
from bookbagofholding.web.auth import Permission


class Kind:
    """ A book can be there as an eBook and as an audiobook, and each has its own columns """
    def __init__(self, name, library, permission, status, added, file, requester):
        self.name, self.library, self.permission = name, library, permission
        self.status, self.added, self.file, self.requester = status, added, file, requester


EBOOK = Kind('ebook', 'eBook', Permission.EBOOK, 'Status', 'BookLibrary', 'BookFile', 'Requester')
AUDIOBOOK = Kind('audiobook', 'AudioBook', Permission.AUDIO, 'AudioStatus', 'AudioLibrary', 'AudioFile',
                 'AudioRequester')

# What the pages call the values of Status
STATES = {'have': ('Open', 'Have'), 'wanted': ('Wanted', 'Snatched'), 'downloading': ('Snatched',),
          'ignored': ('Ignored',)}
STATE_OF = {'Open': 'have', 'Have': 'have', 'Wanted': 'wanted', 'Snatched': 'downloading', 'Ignored': 'ignored'}

PAGE = 60  # how many rows a list gets at once
GENRES = 80
SUGGESTED_BOOKS, SUGGESTED_AUTHORS = 8, 4
COVERS = {'cover': ('_cover', 'From the folder of the book'), 'librarything': ('_lt', 'LibraryThing'),
          'whatwork': ('_ww', 'LibraryThing, any edition'), 'openlibrary': ('_ol', 'Open Library'),
          'googleisbn': ('_gi', 'Google Books'), 'googleimage': ('_gb', 'Google Images')}
PICTURES = (b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n', b'GIF8')
MAX_PICTURE = 10 * 1024 * 1024


def kinds_for(user, wanted=''):
    """ The kinds that this person may see. wanted can name some of them, like "ebook,audiobook" """
    perms = perms_of(user)
    found = [EBOOK] if perms & Permission.EBOOK else []
    if perms & Permission.AUDIO and bookbagofholding.SHOW_AUDIO:
        found.append(AUDIOBOOK)
    names = getList(wanted)
    return [kind for kind in found if not names or kind.name in names]


def connect():
    """ A connection that can sort by the settings for names and titles """
    myDB = DBConnection()
    author = surnameFirst if bookbagofholding.CONFIG['SORT_SURNAME'] else (lambda name: name or '')
    title = sortDefinite if bookbagofholding.CONFIG['SORT_DEFINITE'] else (lambda name: name or '')
    myDB.connection.create_function('author_key', 1, lambda name: author(name).casefold())
    myDB.connection.create_function('title_key', 1, lambda name: title(name).casefold())
    return myDB


def cover_link(image):
    """ The address of a cover, that changes when the picture does. Empty if there is none """
    if not image or 'nocover' in image:
        return ''
    if image.startswith('cache/'):
        try:
            return '%s?v=%d' % (image, os.path.getmtime(os.path.join(bookbagofholding.CACHEDIR, image[6:])))
        except OSError:
            return ''
    return image


def portrait(image):
    return '' if 'nophoto' in (image or 'nophoto') else cover_link(image)


def year(date):
    return date[:4] if date and date[:4].isdigit() and date[:4] != '0000' else ''


def plain_text(description):
    """ A description from a source without its html, but with its paragraphs """
    text = re.sub(r'(?i)<br\s*/?>|</p>|</div>|</li>', '\n', description or '')
    text = html.unescape(re.sub(r'<[^>]*>', '', text))
    return re.sub(r'\n\s*\n+', '\n\n', text).strip()


def _in(column, values):
    return '%s IN (%s)' % (column, ', '.join('?' * len(values))), list(values)


def _state_filter(kind, state):
    column = "ifnull(books.%s, '')" % kind.status
    if state in STATES:
        return _in(column, STATES[state])
    where, args = _in(column, STATE_OF)
    return 'NOT ' + where, args  # skipped, or something that we don't know


def _reading(user):
    row = DBConnection().match('SELECT ToRead, HaveRead FROM users WHERE UserID=?', (user['UserID'],))
    return {'toread': getList(row['ToRead']), 'read': getList(row['HaveRead'])} if row else {'toread': [], 'read': []}


def like(word):
    return '%' + re.sub(r'([\\%_])', r'\\\1', word) + '%'


def _words(q):
    where, args = [], []
    for word in q.split()[:10]:
        where.append("(ifnull(BookName, '') || ' ' || ifnull(BookSub, '') || ' ' || AuthorName || ' ' || "
                     "ifnull(SeriesDisplay, '') || ' ' || ifnull(BookIsbn, '')) LIKE ? ESCAPE '\\'")
        args.append(like(word))
    return where, args


def find_in_library(user, q):
    """ The books and authors that match best with what someone types in the search box """
    kinds = kinds_for(user)
    myDB = connect()
    source, args = _filters(kinds, user, q=q)
    have = ' OR '.join("ifnull(books.%s, '') IN ('Open', 'Have')" % kind.status for kind in kinds)
    start = like(q)[1:]
    rows = myDB.select('SELECT ' + COLUMNS % _added(kinds) + source + " ORDER BY ifnull(BookName, '') LIKE ? ESCAPE '\\' "
                       'DESC, (%s) DESC, title_key(BookName), BookID LIMIT %s' % (have, SUGGESTED_BOOKS), args + [start])
    names = q.split()[:10]
    people = myDB.select(
        "SELECT AuthorID, AuthorName, AuthorImg, UnignoredBooks FROM authors WHERE Status != 'Ignored' AND %s "
        "ORDER BY AuthorName LIKE ? ESCAPE '\\' DESC, HaveBooks DESC, AuthorName LIMIT %s"
        % (' AND '.join(["AuthorName LIKE ? ESCAPE '\\'"] * len(names)), SUGGESTED_AUTHORS),
        [like(name) for name in names] + [start])
    return {'books': [_summary(row, kinds) for row in rows],
            'total': myDB.match('SELECT count(*) AS n' + source, args)['n'],
            'authors': [{'id': row['AuthorID'], 'name': row['AuthorName'], 'image': portrait(row['AuthorImg']),
                         'books': row['UnignoredBooks'] or 0}
                        for row in people]}


def _view_filter(view, kinds):
    """ The tabs above the list """
    if view in ('library', 'wanted'):
        parts = [_state_filter(kind, 'have' if view == 'library' else 'wanted') for kind in kinds]
        return '(%s)' % ' OR '.join(part[0] for part in parts), [arg for part in parts for arg in part[1]]
    if view == 'skipped':
        parts = [_state_filter(kind, 'skipped') for kind in kinds]
        return '(%s)' % ' OR '.join(part[0] for part in parts), [arg for part in parts for arg in part[1]]
    if view == 'ignored':
        return ' AND '.join("ifnull(books.%s, '') = 'Ignored'" % kind.status for kind in kinds), []
    # someone removed the ignored ones from the list
    return '(%s)' % ' OR '.join("ifnull(books.%s, '') != 'Ignored'" % kind.status for kind in kinds), []


def _filters(kinds, user, view='', q='', reading='', lang='', genre='', rating='', since='', until='', series='',
             author='', **states):
    where, args = ['books.AuthorID=authors.AuthorID'], []

    def add(part, values=()):
        where.append(part)
        args.extend(values)

    if 'ignored' not in [states.get(kind.name) for kind in kinds]:
        add(*_view_filter(view, kinds))
    for kind in kinds:
        if states.get(kind.name):
            add(*_state_filter(kind, states[kind.name]))
    words, values = _words(q)
    where += words
    args += values
    if reading:
        lists = _reading(user)
        if reading == 'unread':
            part, values = _in('BookID', lists['read'])
            add('NOT ' + part, values)
        else:
            add(*_in('BookID', lists.get(reading, [])))
    if lang:
        codes = same_language(lang)
        add('(%s OR %s)' % (_in('lower(BookLang)', codes)[0], ' OR '.join(['lower(BookLang) LIKE ?'] * len(codes))),
            codes + [code + '-%' for code in codes])
    if genre:
        add('BookGenre=?', [genre])
    if check_int(rating, 0):
        add('CAST(BookRate AS REAL) >= ?', [check_int(rating, 0)])
    if year(since):
        add('BookDate >= ?', [year(since)])
    if year(until):
        add("BookDate < ? AND BookDate > '0001'", [str(int(year(until)) + 1).zfill(4)])
    if series:
        add('ifnull(SeriesDisplay, "") != ""')
    if author:
        add('books.AuthorID=?', [author])
    return ' FROM books, authors WHERE ' + ' AND '.join(where), args


def _added(kinds):
    """ When the file arrived, or otherwise when we first heard of the book """
    dates = ', '.join("ifnull(%s, '')" % kind.added for kind in kinds)
    return "coalesce(nullif(max(%s, ''), ''), BookAdded, '')" % dates


# a book without a title comes last in either direction, which needs its own column
TITLE_ORDER = 'title_key(BookName)'
UNTITLED = "trim(ifnull(BookName, ''))=''"


def title_of(row):
    """ Some sources have books with only a subtitle, or with neither, and those need something to click on """
    return (row['BookName'] or '').strip() or (row['BookSub'] or '').strip() or 'No title'


def _order(sort, direction, kinds):
    column = {'title': TITLE_ORDER, 'author': 'author_key(AuthorName)', 'released': "ifnull(BookDate, '')",
              'rating': 'CAST(BookRate AS REAL)', 'pages': 'CAST(BookPages AS INTEGER)', 'added': _added(kinds),
              'series': "ifnull(SeriesDisplay, '')", 'genre': "ifnull(BookGenre, '')"}.get(sort) or _added(kinds)
    way = 'ASC' if direction == 'asc' else 'DESC'
    # an author's books belong in the order of their titles
    second = ', title_key(BookName)' if sort == 'author' else ''
    first = UNTITLED + ', ' if sort == 'title' else ''
    return ' ORDER BY %s%s %s%s, BookID LIMIT %s OFFSET ?' % (first, column, way, second, PAGE)


def states(row, kinds):
    return {kind.name: STATE_OF.get(row[kind.status], 'skipped') for kind in kinds}


def _summary(row, kinds):
    return {'id': row['BookID'], 'title': title_of(row), 'subtitle': row['BookSub'] or '' if (row['BookName'] or '').strip() else '',
            'author': row['AuthorName'], 'authorId': row['AuthorID'], 'cover': cover_link(row['BookImg']),
            'released': year(row['BookDate']), 'rating': check_int(row['BookRate'], 0),
            'pages': check_int(row['BookPages'], 0), 'language': row['BookLang'] or '',
            'genre': row['BookGenre'] or '', 'series': row['SeriesDisplay'] or '', 'added': row['Added'][:10],
            'states': states(row, kinds)}


COLUMNS = ('BookID, BookName, BookSub, books.AuthorID, AuthorName, BookImg, BookDate, BookRate, BookPages, BookLang, '
           'BookGenre, SeriesDisplay, books.Status, AudioStatus, %s AS Added')


def list_books(user, sort='added', direction='desc', offset=0, **filters):
    kinds = kinds_for(user)
    myDB = connect()
    source, args = _filters(kinds, user, **filters)
    rows = myDB.select('SELECT ' + COLUMNS % _added(kinds) + source + _order(sort, direction, kinds),
                       args + [max(0, check_int(offset, 0))])
    return {'total': myDB.match('SELECT count(*) AS n' + source, args)['n'],
            'books': [_summary(row, kinds) for row in rows]}


def list_choices(user):
    """ How many books each tab has, and what the filters can choose from """
    kinds = kinds_for(user)
    myDB = DBConnection()
    counts = {}
    for view in ('library', 'wanted', 'all'):
        source, args = _filters(kinds, user, view=view)
        counts[view] = myDB.match('SELECT count(*) AS n' + source, args)['n']
    languages = {}
    for row in myDB.select("SELECT BookLang, count(*) AS n FROM books WHERE ifnull(BookLang, '') != '' GROUP BY 1"):
        code = same_language(row['BookLang'])[0]
        languages[code] = languages.get(code, 0) + row['n']
    genres = myDB.select("SELECT BookGenre FROM books WHERE ifnull(BookGenre, '') != '' GROUP BY 1 "
                         "ORDER BY count(*) DESC LIMIT %s" % GENRES)
    return {'counts': counts, 'languages': sorted(languages, key=languages.get, reverse=True),
            'genres': sorted((row['BookGenre'] for row in genres), key=str.casefold)}


# ONE BOOK #########################################################


def ebook_types(path):
    """ The file types that we have of an eBook, with the first choice of the settings first """
    if not path:
        return []
    name = os.path.splitext(path)[0]
    return [t for t in getList(bookbagofholding.CONFIG['EBOOK_TYPE']) if os.path.isfile(name + '.' + t)]


def audio_parts(path):
    """ The files of an audiobook, in the right order """
    if not path or not os.path.isfile(path):
        return []
    folder = os.path.dirname(path)
    try:
        with open(os.path.join(folder, 'playlist.ll'), encoding='utf-8') as f:
            names = [line for line in f.read().splitlines() if line]
    except (OSError, UnicodeDecodeError):
        names = []
    parts = [os.path.join(folder, os.path.basename(name)) for name in names]
    return [part for part in parts if os.path.isfile(part)] or [path]


def find(bookid):
    return DBConnection().match('SELECT books.*, AuthorName, books.Status AS Status, books.Manual AS Manual '
                                'FROM books, authors WHERE books.AuthorID=authors.AuthorID AND BookID=?', (bookid,))


def _history(bookid):
    found = [{'date': row['NZBdate'] or '', 'kind': 'audiobook' if row['AuxInfo'] == 'AudioBook' else 'ebook',
              'title': row['NZBtitle'] or '', 'provider': row['NZBprov'] or '', 'status': row['Status'] or '',
              'reason': row['DLResult'] or ''}
             for row in DBConnection().select('SELECT * FROM wanted WHERE BookID=? ORDER BY NZBdate DESC LIMIT 10',
                                              (bookid,))]
    return found


def book_details(user, bookid):
    row = find(bookid)
    if not row:
        return None
    perms = perms_of(user)
    myDB = DBConnection()
    formats = []
    for kind in kinds_for(user):
        path = row[kind.file]
        state = STATE_OF.get(row[kind.status], 'skipped')
        last = myDB.match('SELECT Time, Result, Found FROM book_searches WHERE BookID=? AND Library=?',
                          (bookid, kind.library))
        found = {'kind': kind.name, 'state': state, 'searching': (bookid, kind.library) in SEARCHING,
                 'added': (row[kind.added] or '')[:10] if state == 'have' else '', 'files': [], 'path': '',
                 'lastSearch': {'time': last['Time'], 'result': last['Result'], 'found': last['Found']}
                 if last else None, 'stopped': state == 'wanted' and stopped(bookid, kind.library)}
        if state == 'have':
            if perms & Permission.DOWNLOAD:
                found['files'] = ebook_types(path) if kind is EBOOK else \
                    [os.path.basename(part) for part in audio_parts(path)]
            if perms & Permission.MANAGE_BOOKS and path:
                found['path'] = path if kind is EBOOK else os.path.dirname(path)
        formats.append(found)
    lists = _reading(user)
    series = myDB.select('SELECT series.SeriesID, SeriesName, SeriesNum FROM series, member '
                         'WHERE series.SeriesID=member.SeriesID AND BookID=?', (bookid,))
    return {
        'id': bookid, 'title': title_of(row), 'subtitle': row['BookSub'] or '' if (row['BookName'] or '').strip() else '', 'author': row['AuthorName'],
        'authorId': row['AuthorID'], 'cover': cover_link(row['BookImg']), 'released': row['BookDate'] or '',
        'pages': check_int(row['BookPages'], 0), 'rating': check_int(row['BookRate'], 0),
        'language': row['BookLang'] or '', 'genre': row['BookGenre'] or '', 'publisher': row['BookPub'] or '',
        'isbn': row['BookIsbn'] or '', 'link': row['BookLink'] if (row['BookLink'] or '').startswith('http') else '',
        'description': plain_text(row['BookDesc']),
        'series': [{'id': s['SeriesID'], 'name': s['SeriesName'], 'number': s['SeriesNum'] or ''} for s in series],
        'seriesDisplay': row['SeriesDisplay'] or '',
        'reading': next((name for name, ids in lists.items() if bookid in ids), ''), 'formats': formats,
        'history': _history(bookid) if perms & Permission.HISTORY else [],
    }


def set_reading(user, bookids, state):
    """ Changes someone's own reading list. Returns False for someone without an account """
    myDB = DBConnection()
    if not myDB.match('SELECT UserID FROM users WHERE UserID=?', (user['UserID'],)):
        return False
    lists = {name: [i for i in ids if i not in bookids] for name, ids in _reading(user).items()}
    if state in lists:
        lists[state].extend(bookids)
    myDB.action('UPDATE users SET ToRead=?, HaveRead=? WHERE UserID=?',
                (', '.join(lists['toread']), ', '.join(lists['read']), user['UserID']))
    return True


# GET, SKIP AND REMOVE #############################################


def _rows(bookids):
    myDB = DBConnection()
    rows = [myDB.match('SELECT * FROM books WHERE BookID=?', (bookid,)) for bookid in dict.fromkeys(bookids)]
    return [row for row in rows if row]


def on_its_way(myDB, row, kind):
    """ The status can still be Snatched after a download went away """
    return row[kind.status] == 'Snatched' and bool(myDB.match(
        "SELECT BookID FROM wanted WHERE BookID=? AND AuxInfo=? AND Status='Snatched'", (row['BookID'], kind.library)))


def set_state(user, bookids, kinds, state):
    """ Changes the status, except where that would lose track of a file or a download. Returns how many changed """
    myDB = DBConnection()
    changed, authors = 0, set()
    status = {'wanted': 'Wanted', 'skipped': 'Skipped', 'have': 'Have'}[state]
    if state == 'wanted':
        for kind in kinds:
            bookrequests.remember(user['UserID'], bookids, kind.library)
    for row in _rows(bookids):
        for kind in kinds:
            old = STATE_OF.get(row[kind.status], 'skipped')
            if old in ('have', state) or on_its_way(myDB, row, kind):
                continue
            values = {kind.status: status}
            if state == 'wanted' and user['UserName'] not in (row[kind.requester] or ''):
                values[kind.requester] = '%s%s ' % (row[kind.requester] or '', user['UserName'])
            myDB.upsert('books', values, {'BookID': row['BookID']})
            changed += 1
            authors.add(row['AuthorID'])
    for author in authors:
        update_totals(author)
    return changed


def cancel_download(download):
    """ Stops one download and forgets it. Returns whether the download app did it too """
    worked = True
    if download['Source'] and download['DownloadID']:
        worked = delete_task(download['Source'], download['DownloadID'], True)
    DBConnection().action('DELETE FROM wanted WHERE rowid=?', (download['id'],))
    logger.info('Cancelled the download of %s' % download['NZBtitle'])
    return worked


def cancel_downloads(row, kind):
    """ Stops the downloads of a book, so that set_state can change it """
    for download in DBConnection().select("SELECT rowid AS id, * FROM wanted WHERE BookID=? AND AuxInfo=? AND "
                                          "Status='Snatched'", (row['BookID'], kind.library)):
        cancel_download(download)


def get_books(user, bookids, kinds, search):
    """ Marks books as wanted, and searches for them right away if search is true """
    set_state(user, bookids, kinds, 'wanted')
    rows = _rows(bookids)
    todo = {kind: [row['BookID'] for row in rows if row[kind.status] == 'Wanted'] for kind in kinds}
    count = sum(len(ids) for ids in todo.values())
    if search and count and have_providers():
        for kind, ids in todo.items():
            if ids:
                search_now(ids, kind.library)
        return {'count': count, 'searching': True}
    return {'count': count, 'searching': False}


def _folder_is_only_for(path, kind, bookid):
    """ Whether we can delete the whole folder of a file, because nothing else is in it """
    folder = os.path.realpath(os.path.dirname(path))
    root = bookbagofholding.DIRECTORY('eBook' if kind is EBOOK else 'Audio')
    if not root or not folder.startswith(os.path.join(os.path.realpath(root), '')):
        return False
    if any(entry.is_dir() for entry in os.scandir(folder)):
        return False
    others = DBConnection().select('SELECT BookFile, AudioFile FROM books WHERE BookID != ? AND '
                                   "(BookFile LIKE ? ESCAPE '\\' OR AudioFile LIKE ? ESCAPE '\\')",
                                   [bookid] + [like(os.path.basename(folder))] * 2)
    return not any(name and os.path.realpath(os.path.dirname(name)) == folder for row in others for name in row)


def delete_files(row, kind):
    """ Deletes the files of a book. Returns whether they are gone """
    path = row[kind.file]
    if not path or not os.path.isfile(path):
        return True
    folder = os.path.dirname(path)
    try:
        if _folder_is_only_for(path, kind, row['BookID']):
            rmtree(folder)
        elif kind is EBOOK:
            for t in ebook_types(path) or [os.path.splitext(path)[1][1:]]:
                os.remove('%s.%s' % (os.path.splitext(path)[0], t))
        else:
            for part in audio_parts(path):
                os.remove(part)
    except OSError as e:
        logger.warn('Unable to delete %s, %s %s' % (path, type(e).__name__, str(e)))
        return False
    logger.info('%s %s deleted from disc' % (kind.library, row['BookName']))
    calibreid = re.search(r'\((\d+)\)$', folder)
    if kind is EBOOK and calibreid and bookbagofholding.CONFIG['IMP_CALIBREDB']:
        calibredb('remove', [calibreid.group(1)], None)
    return True


def remove_books(bookids, kinds, files):
    """ Takes books off the list, and deletes their files if files is true. Returns the titles that failed """
    myDB = DBConnection()
    failed, authors = [], set()
    for row in _rows(bookids):
        for kind in kinds:
            if files and not delete_files(row, kind):
                failed.append(row['BookName'])
                continue
            values = {kind.status: 'Ignored'}
            if files:
                values.update({kind.file: None, kind.added: None})
            myDB.upsert('books', values, {'BookID': row['BookID']})
            authors.add(row['AuthorID'])
    for author in authors:
        update_totals(author)
    return failed


# WANTED ###########################################################


def stopped(bookid, library):
    """ Whether Bookbag doesn't search for this book by itself any more, because the indexers don't have it """
    return bool(DBConnection().match('SELECT 1 AS n FROM search_queue WHERE BookID=? AND Library=? AND Stopped>0',
                                     (bookid, library)))


def list_wanted(user, kind='', q='', author='', sort='added', direction='desc', offset=0):
    kinds = kinds_for(user)
    myDB = connect()
    words, values = _words(q)
    if author:
        words.append('books.AuthorID=?')
        values.append(author)
    more = ''.join(' AND ' + word for word in words)
    parts, args = [], []
    for k in kinds:
        if kind in ('', k.name):
            parts.append(
                "SELECT books.BookID, BookName, BookSub, books.AuthorID, AuthorName, BookImg, BookDate, "
                "ifnull(BookAdded, '') AS Added, '%s' AS Kind, books.%s AS State, Time, Result, Found, Stopped "
                "FROM books JOIN authors ON books.AuthorID=authors.AuthorID LEFT JOIN book_searches AS last "
                "ON last.BookID=books.BookID AND last.Library='%s' LEFT JOIN search_queue AS q ON q.BookID=books.BookID AND "
                "q.Library='%s' WHERE books.%s IN ('Wanted', 'Snatched')%s"
                % (k.name, k.status, k.library, k.library, k.status, more))
            args += values
    if not parts:
        return None
    source = ' FROM (%s)' % ' UNION ALL '.join(parts)
    order = {'title': TITLE_ORDER, 'author': 'author_key(AuthorName)', 'released': "ifnull(BookDate, '')",
             'searched': 'ifnull(Time, 0)'}.get(sort, 'Added')
    rows = myDB.select('SELECT *%s ORDER BY %s%s %s, title_key(BookName), BookID, Kind LIMIT %s OFFSET ?'
                       % (source, UNTITLED + ', ' if sort == 'title' else '', order, 'ASC' if direction == 'asc' else 'DESC', PAGE),
                       args + [max(0, check_int(offset, 0))])
    counts = {k.name: myDB.match("SELECT count(*) AS n FROM books WHERE %s IN ('Wanted', 'Snatched')" % k.status)['n']
              for k in kinds}
    libraries = {k.name: k.library for k in kinds}
    return {
        'total': myDB.match('SELECT count(*) AS n' + source, args)['n'], 'counts': counts,
        'providers': have_providers(),
        'books': [{'id': row['BookID'], 'title': title_of(row), 'author': row['AuthorName'],
                   'authorId': row['AuthorID'], 'cover': cover_link(row['BookImg']), 'released': year(row['BookDate']),
                   'kind': row['Kind'], 'state': STATE_OF[row['State']],
                   'searching': (row['BookID'], libraries[row['Kind']]) in SEARCHING,
                   'lastSearch': {'time': row['Time'], 'result': row['Result'], 'found': row['Found']}
                   if row['Time'] else None,
                   'stopped': bool(row['Stopped']) and row['State'] == 'Wanted'} for row in rows]}


# RELEASES #########################################################


def _release(result, row, library):
    """ A search result, with the reason why Bookbag wouldn't take it by itself """
    myDB = DBConnection()
    url = unquote_plus(result['url'])
    author, title = clean_name(row['AuthorName']), clean_name(row['BookName'])
    release = clean_release(result['title'].replace('_', ' '))
    size = check_int(result['size'], 0)
    score = release_score(author, title, release, library)
    needed = check_int(bookbagofholding.CONFIG['MATCH_RATIO'], 90)
    same = '(NZBurl=? OR (NZBprov=? AND NZBtitle IN (?, ?)))'
    args = [url, result['provider'], result['title'], release]
    blocked = bool(myDB.match('SELECT Reason FROM blacklist WHERE %s AND Reason="UserBlacklisted" AND BookID=? '
                              'AND AuxInfo=?' % same, args + [row['BookID'], library]))
    problem = 'you blocked it' if blocked else ''
    if not problem and bookbagofholding.CONFIG['BLACKLIST_FAILED'] and myDB.match(
            'SELECT Reason FROM blacklist WHERE %s AND Reason IN ("Failed", "TypeMismatch", "UnsupportedFileType")'
            % same, args):
        problem = 'it failed before'
    if not problem and bookbagofholding.CONFIG['BLACKLIST_PROCESSED'] and myDB.match(
            'SELECT Reason FROM blacklist WHERE %s AND Reason != "UserBlacklisted"' % same, args):
        problem = 'you had it before'
    # without a size a provider gets 1000 bytes from searchItem
    problem = problem or content_problem(author, title, release, round(size / 1048576, 2), library)
    if not problem and score < needed:
        problem = 'below your match score of %s' % needed
    return {'title': result['title'], 'provider': result['provider'], 'mode': result['mode'], 'url': url,
            'size': size if size > 1000 else 0, 'date': '' if '1970' in str(result['date']) else str(result['date']),
            'score': max(0, min(100, round(score))), 'order': score, 'problem': problem[:1].upper() + problem[1:],
            'blocked': blocked}


def find_releases(row, library, everything=False):
    """ Asks every provider, which can take a minute """
    term = ('%s %s' % (row['AuthorName'], row['BookName'])).strip()
    category = 'audio' if library == 'AudioBook' else 'book'
    results = [] if everything else searchItem(term, row['BookID'], category, min_score=0)
    if not results:  # indexers often put a book in the wrong category
        results = searchItem(term, row['BookID'], 'general', min_score=0)
    found = sorted((_release(result, row, library) for result in results), key=lambda r: r['order'], reverse=True)
    for release in found:
        del release['order']
    return found


def snatch(bookid, mode, provider, url, size, library):
    """ Sends a release to a download app. Returns whether that worked, and what went wrong """
    logger.debug("snatch bookid %s mode=%s from %s url=[%s]" % (bookid, mode, provider, url))
    myDB = DBConnection()
    bookdata = myDB.match('SELECT BookName from books WHERE BookID=?', (bookid,))
    size_temp = check_int(size, 1000)  # Need to cater for when this is NONE (Issue 35)
    size = round(float(size_temp) / 1048576, 2)
    controlValueDict = {"NZBurl": url}
    newValueDict = {
        "NZBprov": provider,
        "BookID": bookid,
        "NZBdate": now(),  # when we asked for it
        "NZBsize": size,
        "NZBtitle": bookdata["BookName"],
        "NZBmode": mode,
        "AuxInfo": library,
        "Status": "Snatched"
    }
    myDB.upsert("wanted", newValueDict, controlValueDict)
    if mode == 'direct':
        started, res = DirectDownloadMethod(bookid, bookdata["BookName"], url, library)
    elif mode in ["torznab", "torrent", "magnet"]:
        started, res = TORDownloadMethod(bookid, bookdata["BookName"], url, library)
    elif mode == 'nzb':
        started, res = NZBDownloadMethod(bookid, bookdata["BookName"], url, library)
    else:
        res = 'Unhandled NZBmode [%s] for %s' % (mode, url)
        logger.error(res)
        started = False
    if started:
        logger.info('Downloading %s %s from %s' % (library, bookdata["BookName"], provider))
        scheduleJob(action='Start', target='PostProcessor')
    else:
        myDB.action('UPDATE wanted SET status="Failed",DLResult=? WHERE NZBurl=?', (res, url))
        # Add to blacklist if BLACKLIST_FAILED is enabled
        if bookbagofholding.CONFIG['BLACKLIST_FAILED']:
            add_to_blacklist(url, bookdata["BookName"], provider, bookid, library, 'Failed')
    return bool(started), res


# EDIT #############################################################


def valid_date(date):
    """ A year, a month or a day, as we have them in the database """
    if not re.fullmatch(r'\d{4}(-\d\d(-\d\d)?)?', date):
        return False
    try:
        time.strptime(date + '-01-01'[len(date) - 4:], '%Y-%m-%d')
    except ValueError:
        return False
    return True


def _set_series(myDB, bookid, authorid, name, number):
    myDB.action('DELETE FROM member WHERE BookID=?', (bookid,))
    if name:
        row = myDB.match('SELECT SeriesID, SeriesName FROM series WHERE SeriesName=? COLLATE NOCASE', (name,))
        if row:
            seriesid, name = row['SeriesID'], row['SeriesName']
        else:
            seriesid = (myDB.match('SELECT max(SeriesID) AS last FROM series')['last'] or 0) + 1
            myDB.action('INSERT INTO series (SeriesID, SeriesName, Status) VALUES (?, ?, "Active")', (seriesid, name))
        myDB.action('INSERT INTO member (SeriesID, BookID, WorkID, SeriesNum) VALUES (?, ?, "", ?)',
                    (seriesid, bookid, number))
        myDB.action('INSERT OR IGNORE INTO seriesauthors (SeriesID, AuthorID) VALUES (?, ?)', (seriesid, authorid))
    display = '%s #%s' % (name, number) if name and number else name
    myDB.action('UPDATE books SET SeriesDisplay=? WHERE BookID=?', (display, bookid))


def save_book(row, values):
    """ Returns what is wrong with the values, or an empty string after saving them """
    values = {name: value.strip() for name, value in values.items()}
    if not values['title']:
        return 'A book needs a title.'
    if values['released'] and not valid_date(values['released']):
        return 'Write the date as 2017, 2017-11 or 2017-11-14.'
    myDB = DBConnection()
    author = myDB.match('SELECT AuthorID FROM authors WHERE AuthorName=? COLLATE NOCASE', (values['author'],))
    if not author:
        return 'Bookbag does not have this author yet. Add the author first.'
    bookid = row['BookID']
    myDB.upsert('books', {'BookName': values['title'], 'BookSub': values['subtitle'], 'BookGenre': values['genre'],
                          'BookLang': values['language'], 'BookDate': values['released'] or '0000',
                          'BookDesc': values['description'], 'Manual': '1' if values['keep'] == '1' else '0',
                          'AuthorID': author['AuthorID']}, {'BookID': bookid})
    old = myDB.match('SELECT SeriesName, SeriesNum FROM series, member WHERE series.SeriesID=member.SeriesID '
                     'AND BookID=?', (bookid,))
    if (values['series'], values['number']) != ((old['SeriesName'], old['SeriesNum'] or '') if old else ('', '')):
        _set_series(myDB, bookid, author['AuthorID'], values['series'], values['number'])
    for authorid in {row['AuthorID'], author['AuthorID']}:
        update_totals(authorid)
        update_series_totals(myDB, authorid)
    logger.info('Updated the details of %s' % values['title'])
    return ''


def load_picture(address='', content=None):
    """ A picture from an address or an upload. Returns (content, what is wrong) """
    if content is None:
        if not address:
            return None, 'Choose a picture first.'
        if not re.match(r'https?://', address):
            return None, 'The address of a picture starts with https://'
        content, success = fetchURL(address, raw=True)
        if not success:
            return None, 'Bookbag could not load that address.'
    if len(content) > MAX_PICTURE:
        return None, 'The picture is too large. It can have up to 10 MB.'
    if not content.startswith(PICTURES) and not (content[:4] == b'RIFF' and content[8:12] == b'WEBP'):
        return None, 'This is not a picture that Bookbag can use. Try a JPEG or PNG file.'
    return content, ''


def set_cover(bookid, source='', address='', picture=None):
    """ Uses another cover. Returns what is wrong, or an empty string """
    if picture is None and not address and source in COVERS:
        try:
            with open(os.path.join(bookbagofholding.CACHEDIR, 'book', bookid + COVERS[source][0] + '.jpg'), 'rb') as f:
                picture = f.read()
        except OSError:
            return 'That cover is not there any more.'
    picture, problem = load_picture(address, picture)
    if problem:
        return problem
    with open(os.path.join(bookbagofholding.CACHEDIR, 'book', bookid + '.jpg'), 'wb') as f:
        f.write(picture)
    DBConnection().upsert('books', {'BookImg': 'cache/book/%s.jpg' % bookid}, {'BookID': bookid})
    return ''
