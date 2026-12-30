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


# example

"""
Searching the metadata sources, and ranking what they find. The sources' own ranking isn't
good, they often put box sets and books about the book first.
"""

import math
import re
import traceback

import bookbagofholding
from bookbagofholding import database, logger
from bookbagofholding.formatter import getList, is_valid_isbn, plural, replace_all, unaccented
from bookbagofholding.metadata import sources
from bookbagofholding.metadata.matching import author_score, is_collection, merge, normalise, title_key
from bookbagofholding.metadata.languages import isbn13
from bookbagofholding.metadata.record import Book, Query
from fuzzywuzzy import fuzz

GOOD_MATCH = 85  # out of 100, if a source has a result this good we don't ask the next one


def search(searchterm):
    """ Search for a searchterm. Returns (results, error), best results first.
        Bookbag of Holding searches use <ll> to separate title from author in searchterm.
        If this token isn't present, it's an isbn or searchterm as supplied by user
    """
    # noinspection PyBroadException
    try:
        query = parse(searchterm)
        logger.debug('Now searching with searchterm: %s' % query.text)

        def good_enough(found):
            return any(wanted(book, query) and score(book, query) >= GOOD_MATCH for book in found)

        answer = sources.search(query, good_enough)
        books = [book for book in answer.books if wanted(book, query)]
        # the best first, so that's the one we keep of any duplicates
        books = merge(sorted(books, key=lambda book: order(book, query), reverse=True))
        myDB = database.DBConnection()
        results = [rank(book, query, myDB) for book in books]
        logger.debug('Found %s result%s for %s, returning %s' %
                     (len(answer.books), plural(len(answer.books)), query.text, len(results)))
        return results, answer.error
    except Exception:
        logger.error('Unhandled exception in search: %s' % traceback.format_exc())
        return [], 'The search failed, check the log for details.'


def parse(searchterm):
    query = Query(text=searchterm.replace(' <ll> ', ' '))
    if ' <ll> ' in searchterm:  # special token separates title from author
        query.title, query.author = searchterm.split(' <ll> ')
    elif is_valid_isbn(searchterm):
        query.isbn = searchterm
    return query


def wanted(book, query):
    """ Leave out books we can't add, or in the wrong language, and collections unless that's
        what they are looking for """
    if not book.author or not book.title:
        logger.debug('Skipped a result without author or title')
        return False
    if is_collection(book) and not query.isbn and not is_collection(Book('', '', query.title or query.text)):
        logger.debug('Skipped %s, it is a collection' % book.title)
        return False
    valid_langs = getList(bookbagofholding.CONFIG['IMP_PREFLANG'])
    if 'All' not in valid_langs and book.language and book.language not in valid_langs and not query.isbn:
        logger.debug('Skipped %s with language %s' % (book.title, book.language))
        return False
    return True


def titles(title):
    """ The title, and its parts if it includes a subtitle or series """
    parts = [part.strip() for part in re.split(r':|, or ', title)]
    return [title] + [part for part in parts if len(parts) > 1 and part]


def score(book, query):
    """ How well a book matches the query, up to 100 """
    if query.isbn:
        return 100
    if query.title:
        best = max(fuzz.ratio(title_key(title), title_key(query.title)) for title in titles(book.title))
        return (best + author_score(book.author, query.author)) / 2 if query.author else best
    # we don't know which part of the text is the title or the author
    text = normalise(query.text)
    author = normalise(book.author)
    return max([fuzz.ratio(author, text)] +
               [max(fuzz.ratio(normalise(title), text), fuzz.ratio(title_key(title), title_key(text)),
                    fuzz.token_sort_ratio('%s %s' % (normalise(title), author), text))
                for title in titles(book.title)])


def popularity(book):
    return book.readers or book.rating_count


def order(book, query):
    """ The best results are close matches that many people have read """
    return score(book, query) + 5 * math.log10(1 + popularity(book))


def find_in_library(myDB, book, authorname=''):
    """ The BookID of a book we already have, maybe from another source. Empty string if we don't """
    if myDB.match('SELECT BookID FROM books WHERE BookID=?', (book.id,)):
        return book.id
    isbns = {isbn13(isbn) for isbn in book.isbns + [book.isbn]} - {''}
    key = title_key(clean_title(book.title))
    for row in myDB.select('SELECT BookID, BookName, BookIsbn FROM books, authors WHERE '
                           'books.AuthorID=authors.AuthorID AND AuthorName=? COLLATE NOCASE',
                           (authorname or book.author,)):
        if title_key(row['BookName'] or '') == key or isbn13(row['BookIsbn']) in isbns:
            return row['BookID']
    return ''


def rank(book, query, myDB):
    """ Return a book as a dict for the results page, with how well it matches the query """
    author_fuzz = fuzz.ratio(book.author, query.author or query.text)
    if query.title:
        title = query.title
        if query.author:
            title = title.split(' (')[0]  # without any series info
        if title.endswith(')'):
            title = title.rsplit('(', 1)[0]
        # lose a point for each extra word in the fuzzy matches so we get the closest match
        book_fuzz = max(fuzz.token_set_ratio(name, title) - abs(len(getList(name)) - len(getList(title)))
                        for name in titles(book.title))
    else:
        book_fuzz = fuzz.token_set_ratio(book.title, query.text)
    isbn_fuzz = 100 if query.isbn else 0

    match = myDB.match('SELECT AuthorID FROM authors WHERE AuthorName=?', (book.author,))
    return {
        'authorname': book.author,
        'authorid': match['AuthorID'] if match else '',
        'bookid': find_in_library(myDB, book) or book.id,
        'bookname': clean_title(book.title),
        'booksub': book.subtitle,
        'bookisbn': book.isbn,
        'bookpub': book.publisher,
        'bookdate': book.date,
        'booklang': book.language,
        'booklink': book.link,
        'bookrate': float(book.rating),
        'bookrate_count': book.rating_count,
        'bookimg': book.cover,
        'bookpages': book.pages,
        'bookgenre': book.genre,
        'bookdesc': book.description,
        'author_fuzz': author_fuzz,
        'book_fuzz': book_fuzz,
        'isbn_fuzz': isbn_fuzz,
        'highest_fuzz': max((author_fuzz + book_fuzz) / 2, isbn_fuzz),
        'num_reviews': popularity(book)
    }


def clean_title(title):
    """ The title as we store it, which is also used for file names """
    return unaccented(replace_all(title, {':': '.', '"': '', '\'': ''})).strip()
