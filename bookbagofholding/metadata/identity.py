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
Which book in our library is which book at a source.

BookIDs never change, as files, downloads and calibre refer to them. The book_ids table says which IDs a
book has at the sources, and author_ids does the same for authors. Two books in our library can be the same
one at a source, for example if we have two editions.

Books from a source are only matched on their own if we are sure. If it might be one we already have, we ask
an admin, and don't add it until they answer. Those questions are in the book_reviews table.
"""

import time
from dataclasses import dataclass, field

from bookbagofholding import database
from bookbagofholding.metadata import sources
from bookbagofholding.metadata.languages import isbn13
from bookbagofholding.metadata.matching import edition_key, is_collection, title_key, variant
from bookbagofholding.metadata.record import Book
from bookbagofholding import fuzz

SIMILAR = 85  # titles that are at least this alike could be the same book
SAME, DIFFERENT = 'same', 'different'  # what an admin decided

ROWS = 'SELECT BookID, BookName, BookSub, BookIsbn, BookFile, AudioFile, AuthorID FROM books '


@dataclass
class Match:
    bookids: list = field(default_factory=list)  # the same book in our library
    how: str = ''
    doubt: str = ''  # BookID of one that might be the same
    reason: str = ''


# WHAT WE KNOW #####################################################

def remember(myDB, bookid, sourceid, how='', fingerprint=None):
    """ Save that a book in our library has this ID at a source. fingerprint is a list that changes if
        the book does """
    source = sources.identifier(sourceid)[0]
    if not myDB.match('SELECT BookID FROM book_ids WHERE BookID=? AND SourceID=?', (bookid, sourceid)):
        myDB.action('INSERT INTO book_ids (BookID, Source, SourceID, How) VALUES (?, ?, ?, ?)',
                    (bookid, source, sourceid, how))
    if fingerprint:
        myDB.action('UPDATE book_ids SET Fingerprint=? WHERE BookID=? AND SourceID=? AND Fingerprint IS NOT ?',
                    (' '.join(fingerprint), bookid, sourceid, ' '.join(fingerprint)))
    myDB.action('DELETE FROM book_reviews WHERE SourceID=? AND Decision IS NULL', (sourceid,))


def fingerprint(myDB, bookid, sourceid):
    """ The one from the last time we updated the book, or None """
    row = myDB.match('SELECT Fingerprint FROM book_ids WHERE BookID=? AND SourceID=?', (bookid, sourceid))
    return row['Fingerprint'].split(' ') if row and row['Fingerprint'] else None


def known(myDB, sourceid):
    """ BookIDs of a book from a source, first the one with a file if there's more than one """
    rows = myDB.select('SELECT books.BookID, BookFile, AudioFile FROM book_ids, books WHERE '
                       'books.BookID=book_ids.BookID AND SourceID=?', (sourceid,))
    rows = sorted(rows, key=lambda row: not (row['BookFile'] or row['AudioFile']))
    return [row['BookID'] for row in rows] or \
        [row['BookID'] for row in myDB.select('SELECT BookID FROM books WHERE BookID=?', (sourceid,))]


def author_source(myDB, authorid):
    """ Name of the source that an author's books came from last time, or empty string """
    row = myDB.match('SELECT Source FROM author_ids WHERE AuthorID=? AND Checked > 0 ORDER BY Checked DESC',
                     (authorid,))
    if row:
        return row['Source']
    return sources.main_source([book['BookID'] for book in
                                myDB.select('SELECT BookID FROM books WHERE AuthorID=?', (authorid,))])


def author_ids(myDB, authorid):
    """ {source: ID} """
    return {row['Source']: row['SourceID'] for row in
            myDB.select('SELECT Source, SourceID FROM author_ids WHERE AuthorID=?', (authorid,)) if row['SourceID']}


def remember_author(myDB, authorid, source, sourceid, checked=True):
    """ Save an author's ID at a source, and that we got their books there if checked """
    columns = {'SourceID': sourceid}
    if checked:
        columns['Checked'] = int(time.time())
    myDB.upsert('author_ids', columns, {'AuthorID': authorid, 'Source': source})


def blocked_authors():
    """ AuthorIDs whose books can't be updated now, because all their sources have a problem, or the one
        that would answer is paused """
    states = {source.name: source.state() for source in sources.SOURCES}
    if all(state.usable for state in states.values()):
        return set()

    def blocked(own):
        for source in sources.for_author(own):
            if not states[source.name].problem:
                return not states[source.name].usable
        return True

    myDB = database.DBConnection()
    answers = {own: blocked(own) for own in [''] + list(states)}
    return {row['AuthorID'] for row in myDB.select('SELECT AuthorID FROM authors')
            if answers[author_source(myDB, row['AuthorID'])]}


# MATCHING #########################################################

def match(myDB, authorid, books):
    """ Look for an author's books from one source in our library. Returns {ID at the source: Match} """
    rows = [dict(row) for row in myDB.select(ROWS + 'WHERE AuthorID=?', (authorid,))]
    matches = {}
    for book in books:
        bookids = known(myDB, book.id)
        matches[book.id] = Match(bookids, 'known' if bookids else '')
    different = {(row['SourceID'], row['BookID']) for row in
                 myDB.select('SELECT SourceID, BookID FROM book_reviews WHERE Decision=? AND AuthorID=?',
                             (DIFFERENT, authorid))}
    # books that are another book at the same source can't be this one
    taken = set()
    for source in {book.source for book in books}:
        taken.update(row['BookID'] for row in
                     myDB.select('SELECT books.BookID FROM books, book_ids WHERE books.BookID=book_ids.BookID '
                                 'AND AuthorID=? AND Source=?', (authorid, source)))
    for bookids in [one.bookids for one in matches.values()]:
        taken.update(bookids)

    by_isbn = {}
    by_title = {}
    for row in rows:
        isbn = isbn13(row['BookIsbn'] or '')
        if isbn:
            by_isbn.setdefault(isbn, []).append(row)
        by_title.setdefault(title_key(row['BookName'] or ''), []).append(row)
        by_title.setdefault(edition_key(row['BookName'] or '', row['BookSub'] or ''), []).append(row)

    def free(book, row):
        return row['BookID'] not in taken and (book.id, row['BookID']) not in different

    # we can have a book twice, with a co-author or with two spellings of an author's name
    ours = {row['BookID'] for row in rows}
    unmatched = [book for book in books if not ours.intersection(matches[book.id].bookids)]
    for how in ('isbn', 'title', 'edition'):  # first what we are most sure of, for all the books
        for book in unmatched:
            if how == 'isbn':
                found = [row for isbn in _isbns(book) for row in by_isbn.get(isbn, []) if _plausible(book, row)]
            elif how == 'title':
                found = by_title.get(title_key(_stored(book.title)), [])
            else:
                found = by_title.get(edition_key(_stored(book.title), book.subtitle, book.series), [])
                if book.series:  # Five Kingdoms. Sky Raiders
                    found = found + by_title.get(title_key('%s %s' % (book.series, _stored(book.title))), [])
            found = list(dict.fromkeys(row['BookID'] for row in found
                                       if free(book, row) and _is_collection(row) == is_collection(book)))
            if found:
                matches[book.id].bookids.extend(found)
                matches[book.id].how = matches[book.id].how or how
                taken.update(found)

    for book in unmatched:
        if not matches[book.id].bookids:
            _doubt(matches[book.id], book, [row for row in rows if free(book, row)])
    return matches


def _stored(title):
    from bookbagofholding.metadata.search import clean_title  # which imports us
    return clean_title(title)


def _isbns(book):
    return dict.fromkeys(isbn for isbn in map(isbn13, book.isbns + [book.isbn]) if isbn)


def _is_collection(row):
    return is_collection(Book('', '', row['BookName'] or '', row['BookSub'] or ''))


def _plausible(book, row):
    """ Sources sometimes have a wrong isbn, so the titles must have something in common """
    ours, theirs = title_key(row['BookName'] or ''), title_key(_stored(book.title))
    return variant(row['BookName'] or '') == variant(book.title) and fuzz.token_set_ratio(ours, theirs) >= 60


def _doubt(match, book, rows):
    """ Set the book in our library that's most like this one, if any might be the same """
    isbns = _isbns(book)
    key = title_key(_stored(book.title))
    short = edition_key(_stored(book.title).split('. ')[0])
    best = 0
    for row in rows:
        name = row['BookName'] or ''
        ours = title_key(name)
        if isbn13(row['BookIsbn'] or '') in isbns:
            likeness, reason = 101, 'They have the same ISBN, but different titles.'
        elif variant(name) != variant(book.title):
            continue  # for example volumes of a series
        elif short in (ours, edition_key(name.split('. ')[0])):
            likeness, reason = 100, 'The titles are the same up to the subtitle.'
        else:
            likeness, reason = fuzz.ratio(ours, key), 'The titles are very similar.'
        if likeness >= SIMILAR and likeness > best:
            best = likeness
            match.doubt, match.reason = row['BookID'], reason


def find(myDB, book, authorname=''):
    """ The BookID of a book we already have, maybe from another source. Empty string if we don't.
        Only if we are sure, or if it has the same isbn """
    bookids = known(myDB, book.id)
    if bookids:
        return bookids[0]
    for author in myDB.select('SELECT AuthorID FROM authors WHERE AuthorName=? COLLATE NOCASE',
                              (authorname or book.author,)):
        found = match(myDB, author['AuthorID'], [book])[book.id]
        if found.bookids:
            return found.bookids[0]
        if 'ISBN' in found.reason:
            return found.doubt
    return ''


# QUESTIONS FOR AN ADMIN ###########################################

def ask(myDB, book, authorid, doubt, reason):
    """ Save the question if this book is the same as the one we have """
    myDB.action('DELETE FROM book_reviews WHERE SourceID=? AND Decision IS NULL', (book.id,))
    myDB.action('INSERT OR IGNORE INTO book_reviews (SourceID, BookID, AuthorID, Title, Subtitle, BookDate, Isbn, '
                'Link, Reason, Created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (book.id, doubt, authorid, book.title, book.subtitle, book.date, book.isbn, book.link, reason,
                 int(time.time())))


# with a file, or marked as ours
OWNED = '(books.Status IN ("Open", "Have") OR AudioStatus IN ("Open", "Have"))'


def reviews(search='', start=0, limit=50):
    """ Returns (a page of the questions, how many there are). Books that people have are first """
    myDB = database.DBConnection()
    where = (' FROM book_reviews, books, authors WHERE Decision IS NULL AND books.BookID=book_reviews.BookID AND '
             'authors.AuthorID=book_reviews.AuthorID')
    args = []
    if search:
        where += ' AND (Title LIKE ? OR BookName LIKE ? OR AuthorName LIKE ?)'
        args = ['%' + search + '%'] * 3
    rows = myDB.select('SELECT ReviewID, SourceID, books.BookID, authors.AuthorID, AuthorName, '
                       'Title, Subtitle, book_reviews.BookDate AS NewDate, Isbn, Link, Reason, BookName, BookSub, '
                       'books.BookDate, BookIsbn, BookLink, BookImg, books.Status, AudioStatus, ' + OWNED + ' AS Owned' + where +
                       ' ORDER BY %s DESC, AuthorName COLLATE NOCASE, Title COLLATE NOCASE LIMIT ? OFFSET ?' % OWNED,
                       args + [limit, start])
    books = []
    for row in rows:
        book = dict(row)
        book['Source'] = sources.source_of(book['SourceID']).label
        books.append(book)
    return books, myDB.match('SELECT count(*) AS n' + where, args)['n']


def question(myDB, bookid, sourceid):
    """ The next question about a book, first the one about sourceid. Has the names of the report in migrate.py """
    row = myDB.match('SELECT ReviewID, Title AS SourceTitle, Subtitle AS SourceSubtitle, Link AS SourceLink, Reason '
                     'FROM book_reviews WHERE BookID=? AND Decision IS NULL ORDER BY SourceID != ?, ReviewID',
                     (bookid, sourceid))
    return dict(row) if row else {}


def review_title(reviewid):
    row = database.DBConnection().match('SELECT Title FROM book_reviews WHERE ReviewID=?', (reviewid,))
    return row['Title'] if row else ''


def decide(reviewid, decision):
    """ Answer a question. Returns the ID at the source, or empty string if it was answered already """
    if decision not in (SAME, DIFFERENT):
        return ''
    myDB = database.DBConnection()
    row = myDB.match('SELECT SourceID, BookID FROM book_reviews WHERE ReviewID=? AND Decision IS NULL', (reviewid,))
    if not row:
        return ''
    myDB.action('UPDATE book_reviews SET Decision=? WHERE ReviewID=?', (decision, reviewid))
    if decision == SAME:
        remember(myDB, row['BookID'], row['SourceID'], 'admin')
    return row['SourceID']
