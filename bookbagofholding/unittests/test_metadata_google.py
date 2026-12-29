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
Unit tests for bookbagofholding.metadata.google module.

Google Books stopped answering field qualified queries (inauthor:, intitle:) in
late September 2026, so these cover the plain text replacements:
- normalise_author / author_matches
- paging
- author_books, search, book and description
- converting a volume to a Book
- how a failure is reported
"""

from unittest.mock import patch
from urllib.parse import parse_qs, unquote_plus, urlparse

import pytest

import bookbagofholding
from bookbagofholding import gbquota
from bookbagofholding.metadata import google
from bookbagofholding.metadata.record import FAILED, FOUND, LIMITED, NOT_FOUND, Book, Query


def volume(volid, authors, title='A Book', lang='en'):
    return {'id': volid, 'volumeInfo': {'authors': authors, 'title': title, 'language': lang}}


@pytest.fixture
def gb_config():
    saved = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG['GB_API'] = 'testkey'
    bookbagofholding.CONFIG['IMP_PREFLANG'] = 'All'
    yield
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(saved)


def query_of(url):
    """ The q= value of a GoogleBooks url, unquoted """
    return unquote_plus(url.split('?q=', 1)[1].split('&', 1)[0])


def start_of(url):
    return int(parse_qs(urlparse(url).query)['startIndex'][0])


class TestAuthorMatching:
    def test_normalise_author_punctuation_and_accents(self):
        assert google.normalise_author('J.K. Rowling') == google.normalise_author('J. K. Rowling') == 'j k rowling'
        assert google.normalise_author('Gabriel García Márquez') == 'gabriel garcia marquez'

    def test_author_matches_any_author(self):
        item = volume('x', ['Someone Else', 'Brandon Sanderson'])
        assert google.author_matches(item, 'Brandon Sanderson')

    def test_author_matches_rejects_other_authors(self):
        # a plain text search for the name also finds books about the author
        item = volume('x', ['Some Critic'], title='The Worlds of Brandon Sanderson')
        assert not google.author_matches(item, 'Brandon Sanderson')

    def test_author_matches_no_authors(self):
        assert not google.author_matches({'id': 'x', 'volumeInfo': {}}, 'Brandon Sanderson')
        assert not google.author_matches({'id': 'x'}, 'Brandon Sanderson')


class TestGetItems:
    def test_steps_by_items_returned_until_empty_page(self, gb_config):
        # google returns 20 items a page even though we ask for 40
        pages = {0: [volume('a%s' % i, ['X']) for i in range(20)],
                 20: [volume('b%s' % i, ['X']) for i in range(20)],
                 40: [volume('c%s' % i, ['X']) for i in range(5)],
                 45: []}
        calls = []

        def fake(url, useCache=True):
            calls.append(url)
            return {'totalItems': 300, 'items': pages[start_of(url)]}, False

        with patch.object(google, 'gb_json_request', side_effect=fake):
            items, hits, failed = google.GoogleBooks()._get_items('foo')

        assert len(items) == 45
        assert [start_of(u) for u in calls] == [0, 20, 40, 45]
        assert hits == 4 and not failed

    def test_respects_max_pages(self, gb_config):
        page = [volume('a', ['X'])] * 20
        with patch.object(google, 'gb_json_request', return_value=({'items': page}, True)) as req:
            items, hits, failed = google.GoogleBooks()._get_items('foo', max_pages=3)
        assert req.call_count == 3
        assert len(items) == 60
        assert hits == 0  # all from cache

    def test_no_items_key(self, gb_config):
        with patch.object(google, 'gb_json_request', return_value=({'kind': 'books#volumes', 'totalItems': 0}, False)):
            assert google.GoogleBooks()._get_items('foo') == ([], 1, False)

    def test_request_failure(self, gb_config):
        with patch.object(google, 'gb_json_request', return_value=(None, False)):
            assert google.GoogleBooks()._get_items('foo') == ([], 0, True)

    def test_request_exception(self, gb_config):
        with patch.object(google, 'gb_json_request', side_effect=OSError('boom')):
            assert google.GoogleBooks()._get_items('foo') == ([], 0, True)

    def test_passes_use_cache(self, gb_config):
        with patch.object(google, 'gb_json_request', return_value=(None, False)) as req:
            google.GoogleBooks()._get_items('foo', use_cache=False)
        assert req.call_args[1]['useCache'] is False


def answer(*items):
    """ A one page answer to every query """
    def fake(url, useCache=True):
        return {'items': list(items) if start_of(url) == 0 else []}, False
    return patch.object(google, 'gb_json_request', side_effect=fake)


class TestAuthorBooks:
    def test_quoted_and_unquoted_merged_filtered_and_deduped(self, gb_config):
        results = {
            '"Garth Nix"': [volume('1', ['Garth Nix']), volume('2', ['A Critic'])],
            'Garth Nix': [volume('1', ['Garth Nix']), volume('3', ['Garth Nix', 'Sean Williams'])],
        }

        def fake(url, useCache=True):
            return {'items': results[query_of(url)] if start_of(url) == 0 else []}, False

        with patch.object(google, 'gb_json_request', side_effect=fake) as req:
            result = google.GoogleBooks().author_books('Garth Nix')
        assert [query_of(c.args[0]) for c in req.call_args_list][::2] == ['"Garth Nix"', 'Garth Nix']
        assert [book.id for book in result.books] == ['1', '3']
        assert result.requests == 4 and result.status == FOUND

    def test_accents_removed_from_query(self, gb_config):
        with answer() as req:
            google.GoogleBooks().author_books('Gabriel García Márquez')
        assert query_of(req.call_args.args[0]) == 'Gabriel Garcia Marquez'

    def test_refresh_skips_the_cache(self, gb_config):
        with answer() as req:
            google.GoogleBooks().author_books('Garth Nix', refresh=True)
        assert req.call_args.kwargs['useCache'] is False

    def test_keeps_the_books_we_got_before_a_failure(self, gb_config):
        page = {'items': [volume('1', ['Garth Nix'])]}
        with patch.object(google, 'gb_json_request', side_effect=[(page, False), (None, False), (None, False)]):
            result = google.GoogleBooks().author_books('Garth Nix')
        assert [book.id for book in result.books] == ['1']
        assert result.status == FAILED and 'did not answer' in result.error


class TestSearch:
    @pytest.mark.parametrize('query, sent', [
        (Query('Ariel Lawhon'), 'Ariel Lawhon'),
        (Query('x', title='Lirael (Old Kingdom 3)', author='Garth Nix'), 'Lirael Garth Nix'),
        (Query('The "Best" Book'), 'The Best Book'),
        (Query('9780765356147', isbn='9780765356147'), 'isbn:9780765356147')])
    def test_query(self, gb_config, query, sent):
        with answer() as req:
            result = google.GoogleBooks().search(query)
        assert query_of(req.call_args.args[0]) == sent
        assert result.status == NOT_FOUND

    def test_page_limit(self, gb_config):
        with patch.object(google, 'gb_json_request', return_value=({'items': [volume('1', ['X'])]}, False)) as req:
            google.GoogleBooks().search(Query('X'))
        assert req.call_count == google.GB_SEARCH_PAGE_LIMIT


class TestBook:
    def test_found(self, gb_config):
        with patch.object(google, 'gb_json_request', return_value=(volume('b1', ['Garth Nix']), False)) as req:
            result = google.GoogleBooks().book('b1')
        assert result.books[0].id == 'b1'
        assert req.call_args.args[0].endswith('/volumes/b1?key=testkey')

    def test_unknown_and_failed(self, gb_config):
        with patch.object(google, 'gb_json_request', return_value=({}, False)):
            assert google.GoogleBooks().book('b1').status == NOT_FOUND
        with patch.object(google, 'gb_json_request', return_value=(None, False)):
            assert google.GoogleBooks().book('b1').status == FAILED


class TestDescription:
    def test_closest_match_with_a_description(self, gb_config):
        bookbagofholding.CONFIG['GB_COUNTRY'] = 'US'
        items = [volume('1', ['Some Critic'], 'Sabriel'), volume('2', ['Garth Nix'], 'Sabriel'),
                 volume('3', ['Garth Nix'], 'Sabriel')]
        items[0]['volumeInfo']['description'] = 'wrong'
        items[2]['volumeInfo']['description'] = 'right'
        with patch.object(google, 'gb_json_request', return_value=({'items': items}, True)) as req:
            result = google.GoogleBooks().description('Garth Nix', 'Sabriel')
        assert [book.description for book in result.books] == ['right']
        req.assert_called_once()
        assert 'q=Sabriel+Garth+Nix&' in req.call_args.args[0] and '&country=US' in req.call_args.args[0]


class TestToBook:
    def test_everything(self):
        assert google.to_book({'id': 'b1', 'volumeInfo': {
            'title': 'Sourcery (Discworld 5)', 'subtitle': 'A Novel', 'authors': ['Terry Pratchett', 'Other'],
            'language': 'en', 'publisher': 'Corgi', 'publishedDate': '1988-05', 'averageRating': 4.5,
            'ratingsCount': 9, 'pageCount': 270, 'description': 'Wizards', 'canonicalVolumeLink': 'http://link',
            'categories': ['Fiction', 'Humour'], 'imageLinks': {'thumbnail': 'http://cover'},
            'industryIdentifiers': [{'type': 'ISBN_13', 'identifier': '9780552131070'}]}}) == Book(
                source='google', id='b1', title='Sourcery (Discworld 5)', subtitle='A Novel',
                author='Terry Pratchett', isbn='9780552131070', publisher='Corgi', date='1988-05',
                description='Wizards', language='en', cover='http://cover', genre='Fiction', pages=270, rating=4.5,
                rating_count=9, link='http://link', series='Discworld', series_num='5')

    def test_nothing(self):
        assert google.to_book({'id': 'b1'}) == Book(source='google', id='b1')
        assert google.to_book({'id': 'b1', 'volumeInfo': {'authors': [], 'industryIdentifiers': [
            {'type': 'OTHER', 'identifier': 'x'}]}}) == Book(source='google', id='b1')

    @pytest.mark.parametrize('title, subtitle, expected', [
        ('Sourcery (Discworld 5)', '', ('Discworld', '5')),
        ('Sourcery', '(Discworld #5)', ('Discworld', '5')),
        ('Sourcery (discworld Series 5)', '', ('discworld', '5')),
        ('Sourcery', 'Book 5 of Discworld', ('Discworld', '5')),
        ('Sourcery', '', ('', '')),
        ('Catch 22', '', ('', ''))])
    def test_series(self, title, subtitle, expected):
        assert google.series_from_title(title, subtitle) == expected


class TestErrors:
    def failure(self):
        with patch.object(google, 'gb_json_request', return_value=(None, False)):
            return google.GoogleBooks().search(Query('foo'))

    def test_plain_failure(self, gb_config):
        assert self.failure().status == FAILED

    def test_quota(self, gb_config):
        gbquota.pause(3600, 'Queries per day')
        result = self.failure()
        assert result.status == LIMITED and 'daily limit' in result.error

    def test_outage(self, gb_config):
        for _ in range(gbquota.OUTAGE_FAILURES):
            gbquota.request_failed()
        result = self.failure()
        assert result.status == FAILED and 'not answering' in result.error

    def test_bad_key(self, gb_config):
        gbquota.reject_key()
        assert self.failure().status == LIMITED
