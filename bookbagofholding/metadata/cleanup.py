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
Deleting the books that Library Update didn't find at the new source, and that aren't in the library folders.

1. The check walks the library folders, and puts every unmatched book in one of the GROUPS. It changes nothing.
2. An admin looks at the lists, keeps the ones they want, and says which groups to delete.
3. Deleting does the check again, because files may have come or gone, and only deletes books that are still in the
   same group. It makes a backup first. Only our entries are deleted, never a file.
4. Undo puts back the books of the last time from that backup.

The deleted_books table remembers what we deleted, so library.py doesn't add it again at the next refresh.
"""

import json
import os
import re
import sqlite3
import threading
import time
import traceback

import bookbagofholding
from bookbagofholding import database, logger
from bookbagofholding.formatter import getList, is_valid_booktype
from bookbagofholding.importer import update_totals
from bookbagofholding.metadata import migrate
from bookbagofholding.metadata.languages import isbn13
from bookbagofholding.metadata.matching import edition_key, normalise, title_key
from bookbagofholding import fuzz

FILE = 'file'  # we have its file, or it's being downloaded. These are never deleted
SIMILAR = 'similar'  # a file that we don't know the book of looks like this one
CHOSEN = 'chosen'  # not in the folders, but someone edited it or it's marked as owned
AUTHOR = 'author'  # not in the folders, and the source knows no book by this author, so it may be the wrong author
MISSING = 'missing'  # not in the folders
GROUPS = (FILE, SIMILAR, CHOSEN, AUTHOR, MISSING)
DELETABLE = (SIMILAR, CHOSEN, AUTHOR, MISSING)

ALIKE = 85  # a file name that is at least this much like a title could be that book
BATCH = 200  # books deleted at a time
CHECK, DELETE, UNDO = 'check', 'delete', 'undo'
LIBRARIES = (('eBook', 'EBOOK_DIR', 'BookFile', 'Status'), ('AudioBook', 'AUDIO_DIR', 'AudioFile', 'AudioStatus'))

_lock = threading.Lock()
_run = {'step': '', 'done': 0, 'total': 0, 'message': '', 'error': ''}

# books that the check of migrate.py didn't find. The first parameter is the name of the source
UNMATCHED = (' FROM library_check_books, books, authors WHERE books.BookID=library_check_books.BookID AND '
             'authors.AuthorID=books.AuthorID AND %s="unmatched"' % migrate._OUTCOME)


class CleanupError(Exception):
    """ Why we stopped, in words for the user """


def _rows(myDB, query, args=None):
    """ Like myDB.select, but that returns nothing after an error, and here we would delete too much """
    return myDB.action(query, args).fetchall()


# THE FOLDERS ######################################################

def _text(name):
    """ Spelled like title_key """
    return normalise(name.replace('&', ' and ').replace("'", '').replace('\u2019', ''))


def _exists(path):
    return bool(path) and os.path.isfile(path)


def _library_files(folder, library):
    """ All the books in a folder, or raises CleanupError if we can't see everything """
    def failed(error):
        name = os.path.basename(error.filename or '')
        if name[:1] not in ('.', '#', '@') and name != 'lost+found':  # those are from the system or a NAS
            raise CleanupError('The folder %s can not be read, so nothing was checked.' % error.filename)

    booktype = 'ebook' if library == 'eBook' else 'audiobook'
    return [os.path.join(root, name) for root, _, names in os.walk(folder, onerror=failed)
            for name in names if is_valid_booktype(name, booktype)]


def _find_files(books):
    """ Returns {library: (folder, files)}, or raises CleanupError if a folder doesn't look right. books are all
        the ones in the database """
    found = {}
    for library, setting, column, status in LIBRARIES:
        folder = bookbagofholding.CONFIG[setting]
        recorded = [book[column] for book in books if book[column]]
        if not folder:
            if recorded or any(book[status] == 'Open' for book in books):
                raise CleanupError('You have %ss, but their folder is not in Settings.' % library)
            continue
        if not os.path.isdir(folder):
            raise CleanupError('The %s folder %s can not be found, so nothing was checked.' % (library, folder))
        files = _library_files(folder, library)
        there = sum(map(_exists, recorded))
        if there * 2 < len(recorded):
            raise CleanupError('Only {:,} of the {:,} {}s that Bookbag knows are on the disk. Check that {} is the '
                               'right folder and that it is connected.'.format(there, len(recorded), library, folder))
        found[library] = (folder, files)
    if not found:
        raise CleanupError('Set the eBook or AudioBook folder in Settings first.')
    return found


class LooseFiles:
    """ The files that aren't linked to a book in the database, to look for books by name """

    def __init__(self, myDB, books, found):
        self.names = []  # (what to show, [texts of the folders and file name], their words)
        self.by_word = {}
        self.by_text = {}
        self.isbns = {}
        for library, _, column, _ in LIBRARIES:
            if library not in found:
                continue
            folder, files = found[library]
            linked, folders = set(), set()
            for book in books:
                if book[column]:
                    path = os.path.normpath(book[column])
                    linked.add(os.path.splitext(path)[0])
                    # the other parts of an audiobook are in the same folder, if that's named after it
                    parent = os.path.dirname(path)
                    if library == 'AudioBook' and title_key(book['BookName'] or '') in _text(os.path.basename(parent)):
                        folders.add(parent)
            seen = set()
            for path in files:
                stem = os.path.splitext(os.path.normpath(path))[0]
                if stem in linked or os.path.dirname(stem) in folders:
                    continue
                name = os.path.relpath(stem, folder)
                parts = tuple(_text(part) for part in name.split(os.sep))
                if library == 'AudioBook':  # a part is enough
                    parts = parts[:-1] + (re.sub(r'\b\d+\b', '', parts[-1]).strip() or parts[-1],)
                if parts not in seen:
                    seen.add(parts)
                    self._add(os.path.relpath(path, folder), parts)
        # the library scan has read the details in the files that it couldn't match
        for row in _rows(myDB, 'SELECT FilePath, ExtractedAuthor, ExtractedTitle, ExtractedISBN FROM unmatchedfiles '
                               'WHERE Status != "Matched"'):
            if _exists(row['FilePath']):
                self._add(row['FilePath'], [_text(row['ExtractedAuthor'] or ''), _text(row['ExtractedTitle'] or '')])
                isbn = isbn13(row['ExtractedISBN'] or '')
                if isbn:
                    self.isbns[isbn] = row['FilePath']

    def _add(self, show, parts):
        parts = [part for part in parts if part]
        number = len(self.names)
        self.names.append((show, parts))
        for word in {word for part in parts for word in part.split()}:
            self.by_word.setdefault(word, []).append(number)
        for part in parts:
            self.by_text.setdefault(re.sub('^(the|a|an) (?=.)', '', part), show)

    def find(self, book):
        """ A file that may be this book, or empty string """
        isbn = isbn13(book['BookIsbn'] or '')
        if isbn in self.isbns:
            return self.isbns[isbn]
        title = book['BookName'] or ''
        keys = {key for key in (title_key(title), edition_key(title, book['BookSub'] or '')) if key}
        for key in keys:
            if key in self.by_text and key != _text(book['AuthorName']):
                return self.by_text[key]
        author = _text(book['AuthorName'])
        words = [word for word in author.split() if word not in ('jr', 'sr', 'ii', 'iii')]
        spellings = [' %s ' % author, ' %s ' % ' '.join(words[-1:] + words[:-1])]  # Jane Doe, and Doe, Jane
        short = title_key(re.split(r': |\. ', title)[0])
        for number in self.by_word.get(words[-1] if words else '', ()):
            show, parts = self.names[number]
            for part in parts:
                for spelling in spellings:
                    part = (' %s ' % part).replace(spelling, ' ').strip()
                if part and (part == short or any(' %s ' % key in ' %s ' % part or fuzz.ratio(key, part) >= ALIKE
                                                  for key in keys)):
                    return show
        return ''


# THE CHECK ########################################################

def _classify(myDB):
    """ Returns [(BookID, group, note, the columns that must not change)] of the unmatched books """
    columns = 'BookID, AuthorID, BookName, Status, AudioStatus, BookFile, AudioFile'
    books = _rows(myDB, 'SELECT %s FROM books' % columns)
    loose = LooseFiles(myDB, books, _find_files(books))
    source = migrate._state(myDB)['Source']
    rows = _rows(myDB, 'SELECT books.*, AuthorName' + UNMATCHED, (source,))
    # authors with at least one book that the source knows, or may know
    known = {row['AuthorID'] for row in _rows(myDB,
        'SELECT DISTINCT books.AuthorID FROM library_check_books, books WHERE books.BookID=library_check_books.BookID '
        'AND %s != "unmatched"' % migrate._OUTCOME, (source,))}
    reading = {bookid for user in _rows(myDB, 'SELECT HaveRead, ToRead FROM users')
               for bookid in getList(user['HaveRead']) + getList(user['ToRead'])}
    snatched = {row['BookID'] for row in _rows(myDB, 'SELECT BookID FROM wanted WHERE Status="Snatched"')}
    linked = {row['MatchedBookID']: row['FilePath'] for row in
              _rows(myDB, 'SELECT MatchedBookID, FilePath FROM unmatchedfiles WHERE Status="Matched"')
              if _exists(row['FilePath'])}

    _run['total'] = len(rows)
    result = []
    for row in rows:
        group, note = _group(row, known, reading, snatched, linked, loose)
        result.append((row['BookID'], group, note,
                       [row[name] for name in ('Status', 'AudioStatus', 'BookFile', 'AudioFile', 'Manual')]))
        _run['done'] += 1
    return result


def _group(row, known, reading, snatched, linked, loose):
    bookid = row['BookID']
    for path in (row['BookFile'], row['AudioFile'], linked.get(bookid)):
        if _exists(path):
            return FILE, path
    if bookid in snatched or 'Snatched' in (row['Status'], row['AudioStatus']):
        return FILE, 'It is being downloaded'
    path = loose.find(row)
    if path:
        return SIMILAR, path
    if row['BookFile'] or row['AudioFile']:
        return CHOSEN, 'Its file is gone: %s' % (row['BookFile'] or row['AudioFile'])
    if {'Open', 'Have'}.intersection((row['Status'], row['AudioStatus'])):
        return CHOSEN, 'It is marked as owned'
    if str(row['Manual'] or '').isdigit() and int(row['Manual']):
        return CHOSEN, 'It was edited by hand'
    if bookid in reading:
        return CHOSEN, 'It is on the reading list of a user'
    if row['AuthorID'] not in known:
        return AUTHOR, ''
    return MISSING, ''


def _check(myDB):
    """ Classify the books and save that for the page """
    result = _classify(myDB)
    kept = {row['BookID'] for row in _rows(myDB, 'SELECT BookID FROM cleanup_books WHERE Keep=1')}
    now = int(time.time())
    myDB.action('DELETE FROM cleanup_books')
    myDB.action('INSERT INTO cleanup_books (BookID, Category, Note, Keep, Checked) SELECT json_extract(value, "$[0]"), '
                'json_extract(value, "$[1]"), json_extract(value, "$[2]"), json_extract(value, "$[3]"), ? '
                'FROM json_each(?) WHERE json_extract(value, "$[0]") IN (SELECT BookID FROM books)',
                (now, json.dumps([(bookid, group, note, int(bookid in kept)) for bookid, group, note, _ in result])))
    return result


# DELETING #########################################################

def _delete(myDB, groups):
    marks = ', '.join('?' * len(groups))
    seen = {(row['BookID'], row['Category']) for row in _rows(myDB,
        'SELECT BookID, Category FROM cleanup_books WHERE Keep=0 AND Category IN (%s)' % marks, groups)}
    chosen = [(bookid, columns) for bookid, group, _, columns in _check(myDB) if (bookid, group) in seen]
    if not chosen:
        return 'There was nothing to delete.'
    try:
        backup = migrate._backup(myDB, 'before-cleanup')
    except (OSError, sqlite3.Error) as e:
        logger.error('Library cleanup could not make a backup: %s %s' % (type(e).__name__, str(e)))
        raise CleanupError('The backup could not be made, so nothing was deleted. Check the log for details.')
    source = migrate._state(myDB)['Source']
    _run.update(done=0, total=len(chosen))
    authors = set()
    count = 0
    for start in range(0, len(chosen), BATCH):
        # leave out any that were matched, snatched, found or edited just now
        rows = _rows(myDB,
            'SELECT books.BookID, books.AuthorID, BookName' + UNMATCHED.replace(
                ' WHERE ', ', json_each(?) AS seen WHERE books.BookID=json_extract(seen.value, "$[0]") AND ', 1) +
            ''.join(' AND books.%s IS json_extract(seen.value, "$[1][%s]")' % (name, number) for number, name in
                    enumerate(('Status', 'AudioStatus', 'BookFile', 'AudioFile', 'Manual'))) +
            ' AND NOT EXISTS (SELECT 1 FROM cleanup_books WHERE cleanup_books.BookID=books.BookID AND Keep=1)',
            (json.dumps(chosen[start:start + BATCH]), source))
        books = [(row['BookID'], row['AuthorID'], row['BookName'], title_key(row['BookName'] or '')) for row in rows]
        myDB.action('INSERT OR REPLACE INTO deleted_books (BookID, AuthorID, BookName, TitleKey, Source, Backup, '
                    'Deleted) SELECT json_extract(value, "$[0]"), json_extract(value, "$[1]"), '
                    'json_extract(value, "$[2]"), json_extract(value, "$[3]"), ?, ?, ? FROM json_each(?)',
                    (source, backup, int(time.time()), json.dumps(books)))
        count += myDB.action('DELETE FROM books WHERE BookID IN (SELECT value FROM json_each(?))',
                             (json.dumps([book[0] for book in books]),)).rowcount
        authors.update(book[1] for book in books)
        _run['done'] = min(len(chosen), start + BATCH)
    for authorid in authors:
        update_totals(authorid)
    logger.info('Library cleanup deleted %s books, the backup is %s' % (count, backup))
    return 'Deleted {:,} book{}.'.format(count, '' if count == 1 else 's')


# UNDO #############################################################

def _last(myDB):
    """ The last time that we deleted books and can undo, or None """
    return myDB.match('SELECT Backup, count(*) AS n, max(Deleted) AS Deleted FROM deleted_books GROUP BY Backup '
                      'ORDER BY max(Deleted) DESC, Backup DESC LIMIT 1') or None


def _undo(myDB):
    last = _last(myDB)
    if not last:
        raise CleanupError('There is nothing to undo.')
    if not _exists(last['Backup']):
        raise CleanupError('The backup is gone, so this can not be undone.')

    def restore(table, where, without=''):
        """ Copy rows, also if the table has other columns by now """
        names = [{row['name'] for row in myDB.select('PRAGMA %s.table_info(%s)' % (one, table))}
                 for one in ('main', 'before')]
        columns = ', '.join(sorted(names[0] & names[1] - {without}))
        return myDB.action('INSERT OR IGNORE INTO main.%s (%s) SELECT %s FROM before.%s WHERE %s' %
                           (table, columns, columns, table, where)).rowcount

    myDB.action('ATTACH DATABASE ? AS before', (last['Backup'],))
    try:
        myDB.action('CREATE TEMP TABLE back AS SELECT BookID, AuthorID FROM main.deleted_books WHERE Backup=? AND '
                    'BookID NOT IN (SELECT BookID FROM main.books)', (last['Backup'],))
        # authors without books are removed when Bookbag starts
        gone = 'AuthorID IN (SELECT AuthorID FROM temp.back WHERE AuthorID NOT IN (SELECT AuthorID FROM main.authors))'
        myDB.action('CREATE TEMP TABLE back_authors AS SELECT AuthorID FROM before.authors WHERE ' + gone)
        restore('authors', 'AuthorID IN (SELECT AuthorID FROM temp.back_authors)')
        there = 'AuthorID IN (SELECT AuthorID FROM main.authors)'
        restore('author_ids', 'AuthorID IN (SELECT AuthorID FROM temp.back_authors) AND ' + there)
        count = restore('books', 'BookID IN (SELECT BookID FROM temp.back) AND ' + there)
        mine = 'BookID IN (SELECT BookID FROM temp.back) AND BookID IN (SELECT BookID FROM main.books)'
        for table in ('book_ids', 'failedsearch', 'library_check_books', 'cleanup_books'):
            restore(table, mine)
        restore('book_reviews', mine + ' AND ' + there, 'ReviewID')
        restore('member', mine + ' AND EXISTS (SELECT 1 FROM main.series AS now, before.series AS old WHERE '
                                 'now.SeriesID=member.SeriesID AND old.SeriesID=now.SeriesID AND '
                                 'old.SeriesName=now.SeriesName)')
        authors = [row['AuthorID'] for row in myDB.select('SELECT DISTINCT AuthorID FROM temp.back')]
        myDB.action('DROP TABLE temp.back')
        myDB.action('DROP TABLE temp.back_authors')
    finally:
        myDB.action('DETACH DATABASE before')
    myDB.action('DELETE FROM deleted_books WHERE Backup=?', (last['Backup'],))
    for authorid in authors:
        update_totals(authorid)
    logger.info('Library cleanup: undone for %s books' % count)
    return 'Put back {:,} book{}.'.format(count, '' if count == 1 else 's')


# RUNNING IT #######################################################

def problem():
    """ Why we can't start, or empty string """
    step = migrate._state(database.DBConnection())['Step']
    if step in migrate.ACTIVE:
        return 'Library Update is still busy. Wait until it is finished.'
    if not step:
        return 'Check your library with Library Update first, so Bookbag knows which books were not found.'
    if bookbagofholding.EBOOK_UPDATE or bookbagofholding.AUDIO_UPDATE:
        return 'A library scan is running. Wait until it is finished.'
    return ''


def start(step, groups=''):
    """ Check, delete or undo in the background. Returns an error message, or empty string """
    groups = [group for group in DELETABLE if group in groups.split(',')]
    if step == DELETE and not groups:
        return 'Choose what to delete first.'
    error = problem()
    if error:
        return error
    with _lock:
        if _run['step']:
            return 'This is running already.'
        _run.update(step=step, done=0, total=0, message='', error='')
    threading.Thread(target=_work, name='LIBRARYCLEANUP', args=(step, groups), daemon=True).start()
    return ''


def _work(step, groups):
    # noinspection PyBroadException
    try:
        myDB = database.DBConnection()
        if step == CHECK:
            _check(myDB)
        else:
            _run['message'] = _delete(myDB, groups) if step == DELETE else _undo(myDB)
    except CleanupError as e:
        _run['error'] = str(e)
    except Exception:
        logger.error('Unhandled exception in library cleanup: %s' % traceback.format_exc())
        _run['error'] = 'Something went wrong, check the log for details.'
    finally:
        _run['step'] = ''


def keep(bookid, value):
    """ Never delete this book, or change our mind. Returns an error message, or empty string """
    changed = database.DBConnection().action('UPDATE cleanup_books SET Keep=? WHERE BookID=?',
                                             (int(value), bookid)).rowcount
    return '' if changed else 'That book has changed since the page loaded.'


# THE REPORT #######################################################

_LISTED = UNMATCHED.replace(' WHERE ', ', cleanup_books WHERE cleanup_books.BookID=books.BookID AND ', 1)


def status():
    """ Everything the page needs to know, as a dict """
    myDB = database.DBConnection()
    state = migrate._state(myDB)
    counts = {row['Category']: dict(row) for row in myDB.select(
        'SELECT Category, count(*) AS n, sum(Keep) AS kept, max(Checked) AS Checked' + _LISTED + ' GROUP BY Category',
        (state['Source'],))}
    last = _last(myDB)
    source = migrate.sources.source_named(state['Source'])
    return dict(_run, problem=problem(), source=source.label if source else '',
                checked=max([row['Checked'] for row in counts.values()] or [0]),
                groups={name: counts[name]['n'] if name in counts else 0 for name in GROUPS},
                kept={name: counts[name]['kept'] if name in counts else 0 for name in GROUPS},
                undo=last['n'] if last else 0, backup=os.path.basename(last['Backup']) if last else '')


def report(show=MISSING, search='', start=0, limit=50):
    """ A page of the books in a group. Returns (list of dicts, total) """
    myDB = database.DBConnection()
    query = _LISTED + ' AND Category=?'
    args = [migrate._state(myDB)['Source'], show]
    if search:
        query += ' AND AuthorName || " " || BookName LIKE ?'
        args.append('%' + search + '%')
    total = myDB.match('SELECT count(*) AS n' + query, args)['n']
    rows = myDB.select('SELECT books.BookID, authors.AuthorID, AuthorName, BookName, books.Status, AudioStatus, Note, '
                       'Keep' + query + ' ORDER BY AuthorName COLLATE NOCASE, BookName COLLATE NOCASE LIMIT ? OFFSET ?',
                       args + [limit, start])
    return [dict(row) for row in rows], total
