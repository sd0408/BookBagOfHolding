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
Searching the metadata sources, and ranking what they find.
"""

import traceback
from operator import itemgetter

import bookbagofholding
from bookbagofholding import database, logger
from bookbagofholding.formatter import getList, is_valid_isbn, plural, replace_all, unaccented
from bookbagofholding.metadata import sources
from bookbagofholding.metadata.record import Query
from fuzzywuzzy import fuzz


def search(searchterm):
    """ Search for a searchterm. Returns (results, error), best results first.
        Bookbag of Holding searches use <ll> to separate title from author in searchterm.
        If this token isn't present, it's an isbn or searchterm as supplied by user
    """
    # noinspection PyBroadException
    try:
        query = parse(searchterm)
        logger.debug('Now searching with searchterm: %s' % query.text)
        answer = sources.search(query)
        results = [rank(book, query) for book in answer.books if wanted(book)]
        logger.debug('Found %s result%s for %s, returning %s' %
                     (len(answer.books), plural(len(answer.books)), query.text, len(results)))
        return sorted(results, key=itemgetter('highest_fuzz', 'num_reviews'), reverse=True), answer.error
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


def wanted(book):
    """ Leave out books we can't add, or in the wrong language """
    if not book.author or not book.title:
        logger.debug('Skipped a result without author or title')
        return False
    valid_langs = getList(bookbagofholding.CONFIG['IMP_PREFLANG'])
    if 'All' not in valid_langs and book.language not in valid_langs:
        logger.debug('Skipped %s with language %s' % (book.title, book.language))
        return False
    return True


def rank(book, query):
    """ Return a book as a dict for the results page, with how well it matches the query """
    author_fuzz = fuzz.ratio(book.author, query.author or query.text)
    if query.title:
        title = query.title
        if query.author:
            title = title.split(' (')[0]  # without any series info
        if title.endswith(')'):
            title = title.rsplit('(', 1)[0]
        book_fuzz = fuzz.token_set_ratio(book.title, title)
        # lose a point for each extra word in the fuzzy matches so we get the closest match
        book_fuzz -= abs(len(getList(book.title)) - len(getList(title)))
    else:
        book_fuzz = fuzz.token_set_ratio(book.title, query.text)
    isbn_fuzz = 100 if query.isbn else 0

    match = database.DBConnection().match('SELECT AuthorID FROM authors WHERE AuthorName=?', (book.author,))
    return {
        'authorname': book.author,
        'authorid': match['AuthorID'] if match else '',
        'bookid': book.id,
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
        'num_reviews': book.rating_count
    }


def clean_title(title):
    """ The title as we store it, which is also used for file names """
    return unaccented(replace_all(title, {':': '.', '"': '', '\'': ''})).strip()
