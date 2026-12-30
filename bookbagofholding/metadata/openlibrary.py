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
The Open Library source. It has no key and no published daily limit, but asks us to go slowly,
and to say how to contact whoever runs this if we want to go a little faster.
See https://openlibrary.org/developers/api
"""

import re

import bookbagofholding
from bookbagofholding import logger, version
from bookbagofholding.formatter import check_int
from bookbagofholding.metadata import languages
from bookbagofholding.metadata.gate import Gate
from bookbagofholding.metadata.matching import SAME_AUTHOR, author_score, is_collection, merge
from bookbagofholding.metadata.record import Book, Result, State

URL = 'https://openlibrary.org'
SEARCH_RESULTS = 25
MAX_BOOKS = 1000
FIELDS = ('key,title,subtitle,author_name,cover_i,isbn,first_publish_year,language,publisher,subject,'
          'number_of_pages_median,ratings_average,ratings_count,readinglog_count,series_name,series_position')
NO_ANSWER = 'Open Library did not answer. Please try again later.'

gate = Gate('openlibrary', 'Open Library')


def _get(path, contact=None, **params):
    """ Returns the json, which is None if there's no answer, and empty if it doesn't exist """
    contact = re.sub(r'[^\x21-\x7e]', '', bookbagofholding.CONFIG['OL_CONTACT'] if contact is None else contact)
    agent = 'BookbagOfHolding/%s' % version.BOOKBAGOFHOLDING_VERSION
    if contact:
        agent += ' (%s)' % contact
    response = gate.request('GET', URL + path, 0.34 if contact else 1, {'User-Agent': agent}, params=params)
    if response is None:
        return None
    if response.status_code == 404:
        return {}
    try:
        if response.status_code == 200:
            return response.json()
    except ValueError:
        pass
    logger.warn('Open Library refused a request, status %s' % response.status_code)
    return None


def test(contact=None):
    """ Returns (True if it works, message) """
    gate.clear()
    if (_get('/search.json', contact, q='dune', limit=1, fields='key') or {}).get('docs'):
        return True, 'Open Library is working.'
    return False, gate.message() or NO_ANSWER


class OpenLibrary:
    name = 'openlibrary'
    label = 'Open Library'
    prefix = 'ol:'
    author_requests = (2, 2)

    def state(self):
        return State(paused_until=gate.paused_until(), outage=gate.outage, message=gate.message())

    def end_hold(self):
        gate.clear()

    def _result(self, answer, books=(), requests=1):
        """ answer is None if there was none """
        if answer is not None:
            return Result(list(books), requests=requests)
        state = self.state()
        return Result(error=state.message or NO_ANSWER, limited=bool(state.message) and not state.outage,
                      requests=requests, state=state)

    def search(self, query):
        if query.isbn:
            params = {'q': 'isbn:' + query.isbn.replace('-', '').replace(' ', '')}
        elif query.title:
            params = {'title': query.title.split(' (')[0], 'author': query.author}  # without any series info
        else:
            params = {'q': re.sub(r'[^\w\s\'.-]', ' ', query.text).strip()}  # as others have a meaning
        answer = _get('/search.json', limit=SEARCH_RESULTS, fields=FIELDS, **params)
        books = [to_book(doc) for doc in (answer or {}).get('docs', [])]
        if query.isbn:
            for book in books:
                book.isbn = query.isbn
        return self._result(answer, books)

    def author_books(self, authorname, refresh=False, authorid=''):
        if authorid:
            result = self._books_by(authorid, authorname, 1)
            if result.books or result.error:
                return result
        answer = _get('/search/authors.json', q=authorname, limit=10)
        if answer is None:
            return self._result(None)
        authors = [author for author in answer.get('docs', []) if max(
            author_score(name, authorname) for name in
            [author.get('name', '')] + author.get('alternate_names', [])) >= SAME_AUTHOR]
        if not authors:
            return self._result(answer)
        # there are often a few records for the same person
        best = max(authors, key=lambda author: check_int(author.get('work_count'), 0))
        return self._books_by(best['key'], authorname, 2)

    def _books_by(self, authorid, authorname, requests):
        answer = _get('/search.json', author_key=authorid, limit=MAX_BOOKS, fields=FIELDS, sort='editions')
        books = []
        for doc in (answer or {}).get('docs', []):
            book = to_book(doc)
            if book.language and not is_collection(book):
                book.author = authorname
                books.append(book)
        result = self._result(answer, merge(books), requests)
        result.authorid = authorid
        return result

    def book(self, bookid):
        key = bookid[len(self.prefix):]
        if not re.fullmatch(r'OL\d+W', key):
            return self._result({}, requests=0)
        answer = _get('/search.json', q='key:/works/' + key, limit=1, fields=FIELDS)
        books = [to_book(doc) for doc in (answer or {}).get('docs', [])]
        for book in books:
            book.description = _description(key) or book.description
        return self._result(answer, books, 1 + len(books))

    def description(self, author, title):
        answer = _get('/search.json', title=title, author=author, limit=1, fields=FIELDS)
        books = [to_book(doc) for doc in (answer or {}).get('docs', [])]
        for book in books:
            book.description = _description(book.id[len(self.prefix):]) or book.description
        return self._result(answer, books, 1 + len(books))


def _description(key):
    text = (_get('/works/%s.json' % key) or {}).get('description') or ''
    if isinstance(text, dict):
        text = text.get('value') or ''
    # they often end with links to other editions
    return text.split('\n----')[0].split('([source]')[0].strip()


def to_book(doc):
    """ Convert a search result, which is a work with something from all its editions """
    book = Book(source=OpenLibrary.name, id=OpenLibrary.prefix + doc['key'].rsplit('/', 1)[-1])
    book.title = doc.get('title') or ''
    book.subtitle = doc.get('subtitle') or ''
    book.author = (doc.get('author_name') or [''])[0]
    book.isbns = doc.get('isbn') or []
    book.isbn = languages.choose_isbn(book.isbns)[0]
    book.language = languages.choose(doc.get('language') or [])
    book.date = str(doc.get('first_publish_year') or book.date)
    book.pages = check_int(doc.get('number_of_pages_median'), 0)
    book.rating = round(float(doc.get('ratings_average') or 0), 2)
    book.rating_count = check_int(doc.get('ratings_count'), 0)
    book.readers = check_int(doc.get('readinglog_count'), 0)
    book.genre = (doc.get('subject') or [''])[0]
    book.series = (doc.get('series_name') or [''])[0]
    book.series_num = (doc.get('series_position') or [''])[0]
    if doc.get('cover_i'):
        book.cover = 'https://covers.openlibrary.org/b/id/%s-L.jpg' % doc['cover_i']
    book.link = URL + doc['key']
    return book
