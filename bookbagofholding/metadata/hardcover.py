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
The Hardcover source, a GraphQL api. It needs a token, which must never be logged or sent to a browser.
See https://docs.hardcover.app/api/getting-started/
"""

import base64
import datetime
import json
import time

import bookbagofholding
from bookbagofholding import logger, version
from bookbagofholding.formatter import check_int, today
from bookbagofholding.metadata import languages
from bookbagofholding.metadata.gate import Gate
from bookbagofholding.metadata.matching import SAME_AUTHOR, author_score, check_collections, is_collection, merge
from bookbagofholding.metadata.record import Book, Result, State

URL = 'https://api.hardcover.app/v1/graphql'
TOKEN_PAGE = 'https://hardcover.app/account/api'
INTERVAL = 1  # seconds between requests, the limit is 60 a minute
SEARCH_RESULTS = 25  # the book people want is often not in the first 10
AUTHOR_RESULTS = 5
MAX_BOOKS = 1000
SOME_READERS = 5  # if a book has these it's probably real, even if we know little about it
DAILY_LIMIT = 5000  # requests on the free plan, until Hardcover tells us how many are left
TOKEN_RECHECK = 6 * 3600  # seconds before trying a rejected token again, in case they had a problem
REMINDERS = (30, 7)  # days before the token expires

UNSET = 'There is no Hardcover token. An admin can add one in Settings.'
REJECTED = 'Hardcover rejected the token. An admin needs to add a new one in Settings.'
NO_ANSWER = 'Hardcover did not answer. Please try again later.'

# only one search is allowed in a request
SEARCH = '''query Search($q: String!, $type: String!, $limit: Int!) {
  search(query: $q, query_type: $type, per_page: $limit, page: 1) { results }
}'''
BOOK_FIELDS = '''
    id title subtitle description release_date pages rating ratings_count users_count compilation slug cached_tags
    image { url }
    contributions { contribution author_id author { name } }
    book_series(limit: 1, order_by: {featured: desc}) { position series { name } }
    editions(limit: 1, order_by: {users_count: desc}%s) {
      isbn_13 isbn_10 pages language { code2 } publisher { name }
    }
    all_isbns: editions(limit: 50, order_by: {users_count: desc},
                        where: {_or: [{isbn_13: {_is_null: false}}, {isbn_10: {_is_null: false}}]}) { isbn_13 isbn_10 }
    %s
'''
LANGUAGES = ', $languages: [String!]'  # it's an error to send this if the query doesn't use it
EDITION_LANGUAGE = ''', where: {language: {code2: {_in: $languages}}}'''
# many editions don't have a language
UNKNOWN_LANGUAGE = '''unknown: editions(limit: 1, order_by: {users_count: desc}, where: {language_id: {_is_null: true}}) {
      isbn_13 isbn_10 pages publisher { name }
    }'''
AUTHOR_BOOKS = '''query AuthorBooks($id: Int!, $limit: Int!%s) {
  books(where: {contributions: {author_id: {_eq: $id}}, canonical_id: {_is_null: true}},
        limit: $limit, order_by: {users_count: desc}) {%s}
}'''
BOOK = '''query Book($id: Int!%s) {
  books(where: {id: {_eq: $id}}, limit: 1) {%s}
}'''
ISBN = '''query Isbn($isbns: [String!]) {
  editions(where: {_or: [{isbn_13: {_in: $isbns}}, {isbn_10: {_in: $isbns}}]}, limit: 1) { book_id }
}'''
TEST = 'query { me { id } }'

gate = Gate('hardcover', 'Hardcover')
_rejected = {'token': None, 'until': 0}  # not saved, a restart costs one request to find out again
_allowance = {'left': None, 'day': ''}


# THE TOKEN ########################################################

def clean_token(text):
    """ The token as Hardcover shows it starts with Bearer """
    text = (text or '').strip()
    if text.lower().startswith('bearer'):
        text = text[6:].strip()
    return text if text.isascii() and not any(char.isspace() for char in text) else ''


def expiry_date(token):
    """ The token says when it expires. If we can't read that, it's a year at most """
    try:
        payload = token.split('.')[1]
        expires = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))['exp']
        return datetime.date.fromtimestamp(int(expires)).isoformat()
    except Exception:
        return (datetime.date.today() + datetime.timedelta(days=365)).isoformat()


def set_token(token):
    """ Start using a token. It's up to the caller to save the config """
    if token != bookbagofholding.CONFIG['HC_TOKEN']:
        bookbagofholding.CONFIG['HC_TOKEN'] = token
        bookbagofholding.CONFIG['HC_EXPIRES'] = expiry_date(token) if token else ''
        _allowance['left'] = None


def masked_token():
    token = bookbagofholding.CONFIG['HC_TOKEN']
    return '\u2022' * 8 + token[-4:] if len(token) > 20 else '\u2022' * 8 if token else ''


def test_token(token):
    """ Returns (True if it works, False if it doesn't, or None if we couldn't find out, and a message) """
    if not token:
        return False, 'Please enter your Hardcover token.'
    gate.clear()
    answer, problem = _send(TEST, {}, token)
    if answer and answer.get('me'):
        _rejected['token'] = None
        return True, 'Hardcover accepted the token.'
    if problem == REJECTED:
        return False, 'Hardcover did not accept this token. Check that you copied all of it, and that it is not expired.'
    return None, 'Hardcover is not answering, so the token could not be tested.'


def reminder():
    """ (days, message) if the token expires soon, where days is the reminder that is due """
    if not bookbagofholding.CONFIG['HC_TOKEN'] or token_problem():
        return 0, ''
    try:
        expires = datetime.date.fromisoformat(bookbagofholding.CONFIG['HC_EXPIRES'])
    except ValueError:
        return 0, ''
    left = (expires - datetime.date.today()).days
    due = [days for days in REMINDERS if left <= days]
    if not due:
        return 0, ''
    return due[-1], 'The Hardcover token expires on %s. Add a new one in Settings before then.' % expires.isoformat()


def token_problem():
    token = bookbagofholding.CONFIG['HC_TOKEN']
    if not token:
        return UNSET
    if token == _rejected['token'] and time.time() < _rejected['until']:
        return REJECTED
    return ''


def requests_left():
    """ How many more requests Hardcover allows today, or None if it hasn't told us """
    return _allowance['left'] if _allowance['day'] == today() else None


# REQUESTS #########################################################

def _send(query, variables, token):
    """ Returns (data, what's wrong). Data is None if we didn't get an answer """
    response = gate.request('POST', URL, INTERVAL, {
        'Authorization': 'Bearer ' + token,
        'User-Agent': 'BookbagOfHolding/%s' % version.BOOKBAGOFHOLDING_VERSION,
    }, json={'query': query, 'variables': variables})
    if response is None:
        return None, NO_ANSWER
    left = response.headers.get('x-ratelimit-daily-remaining', '')
    if left.isdigit():
        _allowance.update({'left': int(left), 'day': today()})
    try:
        answer = response.json()
    except ValueError:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    errors = answer.get('errors') or []
    codes = [(error.get('extensions') or {}).get('code') for error in errors if isinstance(error, dict)]
    if response.status_code == 401 or 'UNAUTHENTICATED' in codes or 'invalid-jwt' in codes:
        return None, REJECTED
    if errors or response.status_code != 200 or not isinstance(answer.get('data'), dict):
        logger.error('Hardcover refused a request, status %s: %s' % (response.status_code, str(errors)[:500]))
        return None, NO_ANSWER
    return answer['data'], ''


def _ask(query, **variables):
    """ Returns the data, or None if there's no answer """
    token = bookbagofholding.CONFIG['HC_TOKEN']
    if token_problem():
        return None
    data, problem = _send(query, variables, token)
    if problem == REJECTED:
        _rejected.update({'token': token, 'until': time.time() + TOKEN_RECHECK})
        logger.warn(REJECTED)
    return data


def _search(text, kind, limit):
    """ Returns a list of documents, or None if there's no answer """
    data = _ask(SEARCH, q=text[:200], type=kind, limit=limit)
    if data is None:
        return None
    results = (data.get('search') or {}).get('results') or {}
    return [hit['document'] for hit in results.get('hits') or [] if hit.get('document')]


def _ask_books(query, **variables):
    """ Returns the books with the edition to use, or None if there's no answer """
    if languages.any_language():
        query %= '', BOOK_FIELDS % ('', '')
    else:
        query %= LANGUAGES, BOOK_FIELDS % (EDITION_LANGUAGE, UNKNOWN_LANGUAGE)
        variables['languages'] = [code for code in languages.wanted_codes() if len(code) == 2]  # they have no others
    data = _ask(query, **variables)
    return None if data is None else data.get('books') or []


class Hardcover:
    name = 'hardcover'
    label = 'Hardcover'
    prefix = 'hc:'
    author_requests = (2, 2)
    daily_limit = DAILY_LIMIT

    def state(self):
        problem = token_problem()
        return State(problem=problem, paused_until=gate.paused_until(), outage=gate.outage,
                     message=problem or gate.message(), unset=problem == UNSET)

    def end_hold(self):
        gate.clear()
        _rejected['token'] = None

    def _result(self, books, requests):
        """ books is None if there was no answer """
        if books is not None:
            return Result(books, requests=requests)
        state = self.state()
        return Result(error=state.message or NO_ANSWER, limited=bool(state.message) and not state.outage,
                      requests=requests, state=state)

    def search(self, query):
        if query.isbn:
            return self._by_isbn(query.isbn)
        text = query.text
        if query.title:
            text = '%s %s' % (query.title.split(' (')[0], query.author)  # without any series info
        found = _search(text, 'Book', SEARCH_RESULTS)
        books = None if found is None else [_from_search(document) for document in found]
        check_collections(books or [])
        return self._result(books, 1)

    def _by_isbn(self, isbn):
        isbn = isbn.replace('-', '').replace(' ', '')
        data = _ask(ISBN, isbns=list({isbn, languages.isbn13(isbn)}))
        if data is None:
            return self._result(None, 1)
        if not data.get('editions'):
            return self._result([], 1)
        result = self.book(self.prefix + str(data['editions'][0]['book_id']))
        result.requests += 1
        for book in result.books:
            book.isbn = isbn
            book.isbns.append(isbn)
        return result

    def author_books(self, authorname, refresh=False, authorid=''):
        if str(authorid).isdigit():
            result = self._books_by(int(authorid), authorname, 1)
            if result.books or result.error:
                return result
        authors = _search(authorname, 'Author', AUTHOR_RESULTS)
        if authors is None:
            return self._result(None, 1)
        names = [(max(author_score(name, authorname) for name in
                      [author.get('name', '')] + (author.get('alternate_names') or [])),
                  check_int(author.get('books_count'), 0), author) for author in authors]
        names = [name for name in names if name[0] >= SAME_AUTHOR]
        if not names:
            return self._result([], 1)
        return self._books_by(int(max(names, key=lambda name: name[:2])[2]['id']), authorname, 2)

    def _books_by(self, authorid, authorname, requests):
        items = _ask_books(AUTHOR_BOOKS, id=authorid, limit=MAX_BOOKS)
        if items is None:
            return self._result(None, requests)
        books = []
        for item in items:
            roles = [person.get('contribution') for person in item.get('contributions') or []
                     if person.get('author_id') == authorid]
            # leave out what they only translated or narrated, and what hasn't been published in our language
            if any(not role or role == 'Author' for role in roles) and _published(item):
                book = _from_books(item)
                book.author = authorname
                books.append(book)
        check_collections(books)
        result = self._result(merge([book for book in books if not is_collection(book)]), requests)
        result.authorid = str(authorid)
        return result

    def book(self, bookid):
        number = bookid[len(self.prefix):]
        if not number.isdigit():
            return self._result([], 0)
        items = _ask_books(BOOK, id=int(number))
        books = None if items is None else [_from_books(item) for item in items]
        check_collections(books or [])
        return self._result(books, 1)

    def description(self, author, title):
        found = _search('%s %s' % (title, author), 'Book', SEARCH_RESULTS)
        return self._result(None if found is None else [_from_search(document) for document in found], 1)


def _to_book(item):
    """ What search results and the books table have in common """
    book = Book(source=Hardcover.name, id=Hardcover.prefix + str(item['id']))
    book.title = item.get('title') or ''
    book.subtitle = (item.get('subtitle') or '').strip(' :')
    book.description = item.get('description') or book.description
    book.date = item.get('release_date') or str(item.get('release_year') or book.date)
    book.pages = check_int(item.get('pages'), 0)
    book.rating = round(float(item.get('rating') or 0), 2)
    book.rating_count = check_int(item.get('ratings_count'), 0)
    book.readers = check_int(item.get('users_count'), 0)
    book.collection = bool(item.get('compilation'))
    book.cover = (item.get('image') or {}).get('url') or book.cover
    if item.get('slug'):
        book.link = 'https://hardcover.app/books/' + item['slug']
    return book


def _position(value):
    """ 4.0 is book 4, and 4.5 is in between """
    return '' if value is None else '%g' % value


def _from_search(document):
    book = _to_book(document)
    book.author = (document.get('author_names') or [''])[0]
    book.authors = len(document.get('author_names') or [''])
    book.isbns = document.get('isbns') or []
    book.isbn, book.language = languages.choose_isbn(book.isbns)
    if book.isbns and not book.isbn:  # it's only published in other languages
        book.isbn = book.isbns[0]
        book.language = languages.isbn_language(book.isbn)
    book.genre = (document.get('genres') or [''])[0].strip()
    series = document.get('featured_series') or {}
    book.series = (series.get('series') or {}).get('name') or ''
    book.series_num = _position(series.get('position'))
    return book


def _published(item):
    """ True if there's an edition in our language, as far as we can tell """
    if item.get('editions'):
        return True
    for edition in item.get('unknown') or []:
        isbn = edition.get('isbn_13') or edition.get('isbn_10')
        if languages.isbn13(isbn):
            return bool(languages.choose([languages.isbn_language(isbn)]))
        return check_int(item.get('users_count'), 0) >= SOME_READERS
    return False


def _from_books(item):
    book = _to_book(item)
    people = item.get('contributions') or []
    authors = [person for person in people if person.get('contribution') in (None, '', 'Author')]
    book.authors = max(1, len(authors))
    for person in (authors or people)[:1]:
        book.author = (person.get('author') or {}).get('name') or ''
    for edition in (item.get('editions') or item.get('unknown') or [])[:1]:
        book.isbns = [isbn for isbn in (edition.get('isbn_13'), edition.get('isbn_10'))
                      if languages.isbn13(isbn)]
        book.isbn = (book.isbns or [''])[0]
        code = (edition.get('language') or {}).get('code2') or languages.isbn_language(book.isbn)
        book.language = languages.choose([code]) if code else ''
        book.publisher = (edition.get('publisher') or {}).get('name') or ''
        book.pages = book.pages or check_int(edition.get('pages'), 0)
    for edition in item.get('all_isbns') or []:
        isbn = edition.get('isbn_13') or edition.get('isbn_10')
        if isbn and isbn not in book.isbns:
            book.isbns.append(isbn)
    tags = item.get('cached_tags')
    genres = tags.get('Genre') if isinstance(tags, dict) else None
    if genres and isinstance(genres[0], dict):
        book.genre = (genres[0].get('tag') or '').strip()
    for series in (item.get('book_series') or [])[:1]:
        book.series = (series.get('series') or {}).get('name') or ''
        book.series_num = _position(series.get('position'))
    return book
