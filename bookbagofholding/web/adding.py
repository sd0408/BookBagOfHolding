#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Adds authors and books that we don't have yet, for the new pages: one at a time, or from a csv file. A long list of
authors is in bulkadd.py. The handlers that use this are in web/author_data.py.
"""

import csv
import io
import re

from bookbagofholding import bookrequests, csvfile, metadata_jobs
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import formatAuthorName
from bookbagofholding.importer import (WANTED_PARAMS, addAuthorToDB, find_existing_author, import_book, job_message,
                                       never_loaded, search_with_error)
from bookbagofholding.metadata import sources
from bookbagofholding.web import authors, books
from bookbagofholding.web.books import EBOOK

CLOSE_AUTHOR = 60  # how much the name of an author must look like what someone typed
KNOWN_FOR = 3
MAX_CSV = 5 * 1024 * 1024
MAX_ROWS = 2000


def find_authors(name, source=''):
    """ Authors with a name like this at the book sources. Returns (authors, problem). The sources only have a search
        for books, so these are the authors of what they find """
    results, problem = search_with_error(name, sources.choice(source))
    found = {}
    words = name.casefold().split()
    for result in results:
        author = result['authorname']
        # a title can have the name as well, and those are books about the author
        if not all(word in author.casefold() for word in words) and result['author_fuzz'] < CLOSE_AUTHOR:
            continue
        entry = found.setdefault(formatAuthorName(author).casefold(), {'name': author, 'knownFor': [], 'id': ''})
        if len(entry['knownFor']) < KNOWN_FOR and result['bookname'] not in entry['knownFor']:
            entry['knownFor'].append(result['bookname'])
    for entry in found.values():
        existing = find_existing_author(formatAuthorName(entry['name']))
        if existing and not never_loaded(existing['AuthorID']):
            entry['id'] = existing['AuthorID']
    return list(found.values()), problem


def add_author(user, name, what, kinds):
    """ Follows an author. what is "all" to get every book, "new" for the ones that come later, or "none".
        Returns the AuthorID, or None if this is no name """
    name = formatAuthorName(name)
    if len(name) < 2 or name == 'Unknown':
        return None
    existing = find_existing_author(name)
    if existing and not never_loaded(existing['AuthorID']):
        authorid = existing['AuthorID']
        if what == 'all':
            authors.get_missing(user, kinds, False, ' WHERE AuthorID=?', (authorid,))
        if what in ('all', 'new'):  # leaves the choice for the other kind alone
            authors.set_new_books(authorid, {kind.name: True for kind in kinds})
    else:
        params = {WANTED_PARAMS[kind.library]: True for kind in kinds} if what == 'all' else {}
        if params:
            params['asked_by'] = user['UserID']
        # someone chose, so the settings for new authors don't decide
        jobid = addAuthorToDB(authorname=existing['AuthorName'] if existing else name, wait=False,
                              requester=user['UserID'], bookstatus='Skipped', audiostatus='Skipped', **params)
        authorid = metadata_jobs.get_job(jobid)['JobKey']
        chosen = [kind.name for kind in kinds] if what != 'none' else []
        new = {name: name in chosen for name in authors.NEW}
        authors.set_new_books(authorid, new)
    if what in ('all', 'new') and authors.find(authorid)['Status'] in ('Ignored', 'Paused'):
        authors.set_state([authorid], 'following')  # NEWAUTHOR_STATUS can be one of these
    return authorid


def find_new_books(user, title, author='', source=''):
    """ Books at the sources. An isbn can stand in the place of the title.
        Returns (books, problem). A book that we have, has our ID and the state of each kind.
        authorId is empty for an author whose books we never loaded """
    results, problem = search_with_error('%s <ll> %s' % (title, author) if author else title, sources.choice(source))
    kinds, found, known = books.kinds_for(user), [], {}
    for result in results[:20]:
        ours = books.find(result['bookid'])
        name = formatAuthorName(result['authorname'])
        if name not in known:
            existing = find_existing_author(name)
            known[name] = existing['AuthorID'] if existing and not never_loaded(existing['AuthorID']) else ''
        cover = result['bookimg'] or ''
        found.append({
            'id': result['bookid'], 'known': bool(ours), 'title': result['bookname'],
            'subtitle': result['booksub'] or '', 'author': result['authorname'],
            'authorId': known[name], 'states': books.states(ours, kinds) if ours else {},
            'released': books.year(result['bookdate']), 'cover': cover if cover.startswith('http') else ''})
    return found, problem


def add_book(user, bookid, title, kinds, search, follow=''):
    """ Adds a book from a source and gets it. follow is the name of its author, to get their new
        books as well. Returns (BookID or an empty string, what to tell) """
    friend = bookrequests.is_friend(user)
    for kind in kinds:
        bookrequests.remember(user['UserID'], [bookid], kind.library, title)
    wanted = {('ebook' if kind is EBOOK else 'audio'): 'Wanted' for kind in kinds}
    job = import_book(bookid, wait=10, title=title, priority=metadata_jobs.PRIORITY_USER, requester=user['UserID'],
                      **{'ebook': 'Skipped', 'audio': 'Skipped', **wanted}, search_now=bool(search),
                      asked_by=user['UserID'] if friend else '')
    if follow:
        add_author(user, follow, 'new', kinds)
    row = DBConnection().match('SELECT books.BookID FROM books LEFT JOIN book_ids ON book_ids.BookID=books.BookID '
                               'WHERE books.BookID=? OR SourceID=?', (bookid, bookid))
    if row:
        return row['BookID'], ''
    return '', job_message(job)


# CSV ##############################################################


def _column(header):
    return ''.join(letter for letter in header.casefold() if letter.isalnum())


def read_csv(content):
    """ Reads a file with a title and an author in each row, like the ones from Goodreads. Returns (rows, problem) """
    if len(content) > MAX_CSV:
        return None, 'The file is too large. It can have up to 5 MB.'
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = content.decode('cp1252', 'replace')
    delimiter = ';' if text.split('\n')[0].count(';') > text.split('\n')[0].count(',') else ','
    try:
        lines = list(csv.reader(io.StringIO(text, newline=''), delimiter=delimiter))
    except csv.Error:
        return None, 'Bookbag can not read this file. Save it as a CSV file and try again.'
    headers = [_column(header) for header in lines[0]] if lines else []
    if 'title' not in headers or 'author' not in headers:
        return None, 'The first line of the file must have a column "Title" and a column "Author".'
    if len(lines) - 1 > MAX_ROWS:
        return None, 'The file has {:,} books. Bookbag reads up to {:,} at once.'.format(len(lines) - 1, MAX_ROWS)
    rows = []
    for line in lines[1:]:
        # Goodreads writes an isbn as ="0123456789"
        values = {name: re.sub(r'^="(.*)"$', r'\1', value.strip()).strip() for name, value in zip(headers, line)}
        if any(values.values()):
            rows.append({'title': values.get('title', ''), 'author': values.get('author', ''),
                         'isbn': values.get('isbn13') or values.get('isbn', ''), 'bookid': values.get('bookid', '')})
    return rows, '' if rows else 'There are no books in this file.'


def _ours(row):
    """ The book in the library that a row is about, or None """
    item = {'Title': row['title'], 'BookID': row['bookid'], 'ISBN': row['isbn'], 'ISBN13': row['isbn']}
    return csvfile.finditem(item, formatAuthorName(row['author'])) or None


def check_csv(user, rows):
    """ What would happen with each row """
    kinds, found = books.kinds_for(user), []
    for row in rows:
        entry = {**row, 'match': None}
        if row['title'] and row['author']:
            book = _ours(row)
            if book:
                entry['match'] = {
                    'id': book['BookID'], 'title': book['BookName'], 'author': book['AuthorName'],
                    'states': books.states(book, kinds)}
        found.append(entry)
    return found


def import_rows(user, rows, kinds):
    """ Gets the books of a csv file. Returns how many are on the Wanted list now, and how many must be looked up """
    known, waiting = [], 0
    for row in rows[:MAX_ROWS]:
        title, author = str(row.get('title', '')).strip(), formatAuthorName(str(row.get('author', '')).strip())
        if not title or not author:
            continue
        book = books.find(row.get('id') or '')
        if book:
            known.append(book['BookID'])
            continue
        for kind in kinds:
            csvfile.queue_csv_item(title, author, kind.library, user['UserID'])
        waiting += 1
    return {'wanted': books.set_state(user, known, kinds, 'wanted'), 'waiting': waiting}
