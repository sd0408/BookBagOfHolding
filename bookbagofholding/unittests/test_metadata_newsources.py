#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.
"""
Unit tests for the Hardcover and Open Library sources, and the gate they send requests through.

Tests cover:
- pauses for limits and outages
- converting their books to ours
- the Hardcover token: testing, hiding, expiry and rejection
"""

import base64
import datetime
import json
from unittest.mock import Mock

import pytest

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.metadata import gate, hardcover, openlibrary
from bookbagofholding.metadata.record import FAILED, FOUND, LIMITED, NOT_FOUND, Query

TOKEN = 'abcdefghij.secret-secret_secret.wxyz'


def reply(data=None, status=200, headers=None):
    return Mock(status_code=status, headers=headers or {}, json=Mock(return_value=data))


@pytest.fixture
def web(monkeypatch):
    """ A mock for requests.request, with both sources set up """
    saved = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG.update({'HC_TOKEN': TOKEN, 'HC_EXPIRES': '2099-01-01', 'OL_CONTACT': '',
                                    'IMP_PREFLANG': 'en, eng'})
    request = Mock()
    monkeypatch.setattr(gate.requests, 'request', request)
    yield request
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(saved)


def token_expiring(date):
    payload = json.dumps({'exp': datetime.datetime.fromisoformat(date + 'T12:00').timestamp()}).encode()
    return 'head.%s.sign' % base64.urlsafe_b64encode(payload).decode().rstrip('=')


class TestGate:
    @pytest.mark.parametrize('headers, seconds', [({'Retry-After': '300'}, 300), ({}, 60), ({'Retry-After': 'x'}, 60)])
    def test_limit(self, web, headers, seconds):
        web.return_value = reply(status=429, headers=headers)
        result = openlibrary.OpenLibrary().search(Query('dune'))
        assert result.status == LIMITED and 'has reached its limit' in result.error
        assert abs(openlibrary.gate.paused_until() - gate.time.time() - seconds) <= 2
        openlibrary.OpenLibrary().search(Query('dune'))
        assert web.call_count == 1  # nothing is sent during the pause
        assert hardcover.gate.paused_until() == 0

    def test_outage(self, web):
        web.return_value = reply(status=502)
        results = [openlibrary.OpenLibrary().search(Query('dune')) for _ in range(5)]
        assert [result.status for result in results] == [FAILED] * 5
        assert web.call_count == 3
        assert 'is not answering' in results[-1].error
        openlibrary.gate.clear()
        web.return_value = reply({'docs': []})
        assert openlibrary.OpenLibrary().search(Query('dune')).status == NOT_FOUND
        assert openlibrary.gate._failures == 0

    def test_dropped_connection_is_tried_twice(self, web):
        web.side_effect = [gate.requests.exceptions.ConnectionError(), reply({'docs': []})]
        assert openlibrary.OpenLibrary().search(Query('dune')).status == NOT_FOUND

    def test_timeout_at_the_source_is_tried_twice(self, web):
        web.side_effect = [reply({}, 408), reply({'docs': []}), reply({}, 408), reply({}, 408)]
        assert openlibrary.OpenLibrary().search(Query('dune')).status == NOT_FOUND
        assert openlibrary.OpenLibrary().search(Query('dune')).status == FAILED
        assert web.call_count == 4 and openlibrary.gate._failures == 1


DOCUMENT = {
    'id': '55176', 'title': 'Mort', 'subtitle': 'A Novel', 'author_names': ['Terry Pratchett', 'Other'],
    'isbns': ['8587193856', '9780552131063'], 'release_date': '1987-11-12', 'release_year': 1987, 'pages': 317,
    'rating': 4.1485, 'ratings_count': 1929, 'users_count': 3596, 'genres': ['Fantasy', 'Humor'], 'slug': 'mort',
    'description': 'Death', 'image': {'url': 'http://cover'}, 'compilation': False,
    'featured_series': {'position': 4.0, 'series': {'name': 'Discworld'}}}
BOOK = {
    'id': 55176, 'title': 'Mort', 'subtitle': None, 'description': None, 'release_date': '1987-11-12', 'pages': None,
    'rating': None, 'ratings_count': 0, 'users_count': 3596, 'compilation': False, 'slug': 'mort',
    'cached_tags': {'Genre': [{'tag': 'Fantasy'}]}, 'image': None,
    'contributions': [{'contribution': 'Translator', 'author_id': 2, 'author': {'name': 'Someone'}},
                      {'contribution': None, 'author_id': 1, 'author': {'name': 'Terry Pratchett'}}],
    'book_series': [{'position': 4.5, 'series': {'name': 'Discworld'}}],
    'editions': [{'isbn_13': '9780552131063', 'isbn_10': None, 'pages': 317, 'language': {'code2': 'en'},
                  'publisher': {'name': 'Corgi'}}]}


def found(*documents):
    return reply({'data': {'search': {'results': {'hits': [{'document': document} for document in documents]}}}},
                 headers={'x-ratelimit-daily-remaining': '4321'})


class TestHardcover:
    def test_search(self, web):
        web.return_value = found(DOCUMENT)
        result = hardcover.Hardcover().search(Query('Mort Terry Pratchett', 'Mort (Discworld 4)', 'Terry Pratchett'))
        assert result.status == FOUND
        book = result.books[0]
        assert (book.id, book.title, book.author, book.isbn, book.language) == \
            ('hc:55176', 'Mort', 'Terry Pratchett', '9780552131063', 'en')
        assert (book.date, book.pages, book.rating, book.rating_count, book.readers, book.genre) == \
            ('1987-11-12', 317, 4.15, 1929, 3596, 'Fantasy')
        assert (book.series, book.series_num, book.cover, book.link) == \
            ('Discworld', '4', 'http://cover', 'https://hardcover.app/books/mort')
        variables = web.call_args.kwargs['json']['variables']
        assert (variables['q'], variables['limit']) == ('Mort Terry Pratchett', 25)
        assert hardcover.requests_left() == 4321

    def test_only_published_in_other_languages(self, web):
        web.return_value = found(dict(DOCUMENT, isbns=['8587193856']), {'id': '1', 'title': 'No details'})
        foreign, unknown = hardcover.Hardcover().search(Query('mort')).books
        assert foreign.language == 'bra'
        assert (unknown.language, unknown.author, unknown.date) == ('', '', '0000')

    def test_isbn(self, web):
        web.side_effect = [reply({'data': {'editions': [{'book_id': 55176}]}}), reply({'data': {'books': [BOOK]}})]
        result = hardcover.Hardcover().search(Query('0552131067', isbn='0552131067'))
        assert (result.books[0].id, result.books[0].isbn, result.requests) == ('hc:55176', '0552131067', 2)
        assert sorted(web.call_args_list[0].kwargs['json']['variables']['isbns']) == ['0552131067', '9780552131063']
        web.side_effect = [reply({'data': {'editions': []}})]
        assert hardcover.Hardcover().search(Query('0552131067', isbn='0552131067')).status == NOT_FOUND

    def test_book(self, web):
        web.return_value = reply({'data': {'books': [BOOK]}})
        book = hardcover.Hardcover().book('hc:55176').books[0]
        assert (book.author, book.publisher, book.pages, book.isbn, book.language, book.genre, book.series_num) == \
            ('Terry Pratchett', 'Corgi', 317, '9780552131063', 'en', 'Fantasy', '4.5')
        assert (book.description, book.cover, book.subtitle) == ('Not available', 'images/nocover.png', '')
        assert hardcover.Hardcover().book('hc:x').status == NOT_FOUND

    def test_author_books(self, web):
        def book(number, **kwargs):
            return dict(BOOK, id=number, **dict({'title': 'Title %s' % number}, **kwargs))

        web.side_effect = [
            found({'id': '7', 'name': 'Terry Pratchet', 'books_count': 1},
                  {'id': '1', 'name': 'Terry Pratchett', 'books_count': 249}, {'id': '3', 'name': 'Terry Brooks'}),
            reply({'data': {'books': [
                book(1), book(2, editions=[]), book(3, title='The Mort Trilogy', compilation=True), book(4, title='title 1'),
                book(5, contributions=[{'contribution': 'Narrator', 'author_id': 1, 'author': {'name': 'x'}}]),
                book(6, title='Discworld Boxed Set')]}})]
        result = hardcover.Hardcover().author_books('Terry Pratchett')
        assert [book.id for book in result.books] == ['hc:1']
        assert web.call_args.kwargs['json']['variables'] == {'id': 1, 'limit': 1000, 'languages': ['en']}
        web.side_effect = [found({'id': '3', 'name': 'Terry Brooks'})]
        assert hardcover.Hardcover().author_books('Terry Pratchett').status == NOT_FOUND

    def test_any_language(self, web):
        bookbagofholding.CONFIG['IMP_PREFLANG'] = 'All'
        web.return_value = reply({'data': {'books': [BOOK]}})
        hardcover.Hardcover().book('hc:55176')
        sent = web.call_args.kwargs['json']
        # they refuse a query with a variable that it doesn't use
        assert sent['variables'] == {'id': 55176} and 'languages' not in sent['query']
        hardcover.Hardcover().author_books('Terry Pratchett', authorid='1')
        sent = web.call_args.kwargs['json']
        assert sent['variables'] == {'id': 1, 'limit': 1000} and 'languages' not in sent['query']

    def test_marked_as_collection(self, web):
        marked = dict(DOCUMENT, compilation=True)
        web.return_value = found(marked, dict(marked, id='2', title='Mort Trilogy'),
                                 dict(marked, id='3', author_names=['Terry Pratchett', 'B', 'C', 'D']))
        books = hardcover.Hardcover().search(Query('mort')).books
        assert [book.collection for book in books] == [False, True, True]
        web.return_value = reply({'data': {'books': [dict(BOOK, compilation=True)]}})
        assert not hardcover.Hardcover().book('hc:55176').books[0].collection
        assert hardcover.Hardcover().author_books('Terry Pratchett', authorid='1').status == FOUND

    @pytest.mark.parametrize('isbn, readers, language', [
        ('9780552131063', 0, 'en'), ('9798859997916', 0, 'en'), ('9783785712221', 99, None), (None, 5, ''),
        (None, 4, None)])
    def test_edition_without_language(self, web, isbn, readers, language):
        edition = {'isbn_13': isbn, 'isbn_10': None, 'pages': 9, 'publisher': {'name': 'Corgi'}}
        web.return_value = reply({'data': {'books': [dict(BOOK, editions=[], unknown=[edition],
                                                          users_count=readers)]}})
        books = hardcover.Hardcover().author_books('Terry Pratchett', authorid='1').books
        assert [(book.language, book.publisher, book.pages) for book in books] == \
            ([] if language is None else [(language, 'Corgi', 9)])

    def test_all_isbns(self, web):
        others = [{'isbn_13': '9780552131063', 'isbn_10': None}, {'isbn_13': None, 'isbn_10': '0441015913'}]
        web.return_value = reply({'data': {'books': [dict(BOOK, all_isbns=others)]}})
        assert hardcover.Hardcover().book('hc:55176').books[0].isbns == ['9780552131063', '0441015913']

    def test_mistakes_in_their_data(self, web):
        edition = dict(BOOK['editions'][0], isbn_13='0345253434195', isbn_10='0552131067')
        web.return_value = reply({'data': {'books': [dict(BOOK, editions=[edition],
                                                          cached_tags={'Genre': [{'tag': ' English'}]})]}})
        book = hardcover.Hardcover().book('hc:55176').books[0]
        assert (book.isbn, book.isbns, book.genre) == ('0552131067', ['0552131067'], 'English')

    @pytest.mark.parametrize('answer', [
        reply({'errors': [{'message': 'bad query'}]}), reply({'error': 'x'}, 403), reply([]), reply({'data': None})])
    def test_refused_requests_are_failures(self, web, answer):
        web.return_value = answer
        assert hardcover.Hardcover().search(Query('x')).status == FAILED


class TestToken:
    @pytest.mark.parametrize('answer', [
        reply({'error': 'Unable to verify token'}, 401),
        reply({'errors': [{'message': 'x', 'extensions': {'code': 'invalid-jwt'}}]})])
    def test_rejected(self, web, answer):
        web.return_value = answer
        source = hardcover.Hardcover()
        assert source.search(Query('x')).error == hardcover.REJECTED
        assert source.state().problem and not source.state().unset
        source.search(Query('x'))
        assert web.call_count == 1  # not until it's changed
        hardcover.set_token('new')
        assert not source.state().problem

    def test_missing(self, web):
        bookbagofholding.CONFIG['HC_TOKEN'] = ''
        assert hardcover.Hardcover().state().unset
        assert hardcover.Hardcover().search(Query('x')).status == LIMITED
        web.assert_not_called()

    @pytest.mark.parametrize('answer, works', [
        (reply({'data': {'me': [{'id': 1}]}}), True), (reply({}, 401), False), (reply({}, 503), None)])
    def test_testing(self, web, answer, works):
        web.return_value = answer
        assert hardcover.test_token('another')[0] is works
        assert bookbagofholding.CONFIG['HC_TOKEN'] == TOKEN
        assert web.call_args.kwargs['headers']['Authorization'] == 'Bearer another'

    def test_cleaning_and_masking(self, web):
        assert hardcover.clean_token(' Bearer abc.def ') == hardcover.clean_token('abc.def') == 'abc.def'
        assert hardcover.clean_token('two words') == hardcover.clean_token(None) == ''
        assert hardcover.masked_token().endswith('wxyz') and 'secret' not in hardcover.masked_token()
        bookbagofholding.CONFIG['HC_TOKEN'] = 'short'
        assert 'short' not in hardcover.masked_token()

    def test_never_logged(self, web, monkeypatch):
        lines = []
        for level in ('debug', 'info', 'warn', 'error'):
            monkeypatch.setattr(logger, level, lambda message: lines.append(message))
        web.side_effect = [reply({}, 401), RuntimeError('Bearer ' + TOKEN), reply({'errors': [{'message': 'x'}]}),
                           reply({}, 500), reply({}, 429)]
        for _ in range(5):
            hardcover._rejected['token'] = None
            hardcover.Hardcover().search(Query('x'))
        assert web.call_count == 5 and len(lines) >= 5
        assert not any('secret' in line for line in lines)

    def test_expiry(self, web):
        hardcover.set_token(token_expiring('2030-06-15'))
        assert bookbagofholding.CONFIG['HC_EXPIRES'] == '2030-06-15'
        hardcover.set_token('something else')
        in_a_year = datetime.date.today() + datetime.timedelta(days=365)
        assert bookbagofholding.CONFIG['HC_EXPIRES'] == in_a_year.isoformat()

    @pytest.mark.parametrize('left, due', [(31, 0), (30, 30), (8, 30), (7, 7), (-1, 7)])
    def test_reminders(self, web, left, due):
        expires = datetime.date.today() + datetime.timedelta(days=left)
        bookbagofholding.CONFIG['HC_EXPIRES'] = expires.isoformat()
        days, message = hardcover.reminder()
        assert days == due and bool(message) == bool(due)


DOC = {
    'key': '/works/OL453658W', 'title': 'Mort', 'author_name': ['Terry Pratchett'], 'cover_i': 12,
    'isbn': ['8587193856', '9780552131063'], 'first_publish_year': 1987, 'language': ['por', 'eng'],
    'subject': ['Fantasy'], 'number_of_pages_median': 270, 'ratings_average': 4.2, 'ratings_count': 9,
    'readinglog_count': 300, 'series_name': ['Discworld'], 'series_position': ['4']}


class TestOpenLibrary:
    def test_search(self, web):
        web.return_value = reply({'docs': [DOC, {'key': '/works/OL1W'}]})
        book, empty = openlibrary.OpenLibrary().search(Query('Mort')).books
        assert (book.id, book.title, book.author, book.isbn, book.language, book.date, book.pages) == \
            ('ol:OL453658W', 'Mort', 'Terry Pratchett', '9780552131063', 'en', '1987', 270)
        assert (book.series, book.series_num, book.readers) == ('Discworld', '4', 300)
        assert book.cover == 'https://covers.openlibrary.org/b/id/12-L.jpg'
        assert (empty.id, empty.title, empty.language, empty.date) == ('ol:OL1W', '', '', '0000')

    @pytest.mark.parametrize('query, expected', [
        (Query('Mort (x) A', 'Mort (x)', 'A'), {'title': 'Mort', 'author': 'A'}),
        (Query('978-0552131063', isbn='978-0552131063'), {'q': 'isbn:9780552131063'}),
        (Query('author:x [1 TO 2]'), {'q': 'author x  1 TO 2'})])
    def test_what_is_asked(self, web, query, expected):
        web.return_value = reply({'docs': [DOC]})
        openlibrary.OpenLibrary().search(query)
        assert expected.items() <= web.call_args.kwargs['params'].items()

    @pytest.mark.parametrize('contact, agent', [('', 'BookbagOfHolding/master'),
                                                ('me@example.com\r\n', 'BookbagOfHolding/master (me@example.com)')])
    def test_contact(self, web, contact, agent):
        web.return_value = reply({'docs': [DOC]})
        assert openlibrary.test(contact)[0] is True
        assert web.call_args.kwargs['headers'] == {'User-Agent': agent}

    def test_author_books(self, web):
        docs = [DOC, dict(DOC, key='/works/OL2W', language=['por']), dict(DOC, key='/works/OL3W', title='Discworld Box Set'),
                dict(DOC, key='/works/OL4W', isbn=[]), dict(DOC, key='/works/OL5W', isbn=[], title='Sourcery')]
        web.side_effect = [reply({'docs': [{'key': 'OL1A', 'name': 'T. Pratchett', 'work_count': 9},
                                           {'key': 'OL2A', 'name': 'Terry Pratchett', 'work_count': 3},
                                           {'key': 'OL3A', 'name': 'X', 'alternate_names': ['Terry Pratchett'],
                                            'work_count': 5}]}), reply({'docs': docs})]
        result = openlibrary.OpenLibrary().author_books('Terry Pratchett')
        assert [book.id for book in result.books] == ['ol:OL453658W', 'ol:OL5W']
        assert web.call_args.kwargs['params']['author_key'] == 'OL3A'

    @pytest.mark.parametrize('text', ['Death.\r\n----\r\nAlso in: x', {'value': 'Death. ([source][1])'}])
    def test_book(self, web, text):
        web.side_effect = [reply({'docs': [DOC]}), reply({'description': text})]
        assert openlibrary.OpenLibrary().book('ol:OL453658W').books[0].description == 'Death.'
        assert openlibrary.OpenLibrary().book('ol:../x').status == NOT_FOUND

    def test_missing_page_is_not_a_failure(self, web):
        web.return_value = reply(status=404)
        assert openlibrary.OpenLibrary().book('ol:OL1W').status == NOT_FOUND
