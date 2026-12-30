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
Unit tests for bookbagofholding.metadata.search module.

Tests cover:
- parsing a search term
- leaving out unwanted results
- ranking
- errors
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import search, sources
from bookbagofholding.metadata.record import Book, Query, Result


@pytest.fixture(autouse=True)
def config(temp_db):
    saved = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG['IMP_PREFLANG'] = 'en, eng'
    yield
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(saved)


def book(number, title, author, **kwargs):
    return Book('test', str(number), title=title, author=author, **dict({'language': 'en'}, **kwargs))


def run(term, *books, error=''):
    with patch.object(sources, 'search', return_value=Result(list(books), error=error)) as ask:
        results, message = search.search(term)
    return results, message, ask.call_args.args[0]


def test_parse():
    assert search.parse('Garth Nix') == Query('Garth Nix')
    assert search.parse('Lirael <ll> Garth Nix') == Query('Lirael Garth Nix', title='Lirael', author='Garth Nix')
    assert search.parse('9780765356147') == Query('9780765356147', isbn='9780765356147')


def test_best_match_is_first():
    results, _, _ = run('Dune <ll> Frank Herbert', book(1, 'Dune: House Atreides', 'Brian Herbert'),
                        book(2, 'Dune', 'Frank Herbert'), book(3, 'Dune', 'Frank Herbert', rating_count=5))
    assert [r['bookid'] for r in results] == ['3', '1']  # and only one of each
    assert results[0]['highest_fuzz'] == 100
    assert results[1]['bookname'] == 'Dune. House Atreides'


def test_series_in_the_title_is_ignored():
    results, _, _ = run('Lirael (Old Kingdom 3) <ll> Garth Nix', book(1, 'Lirael', 'Garth Nix'))
    assert results[0]['book_fuzz'] == 100


def test_isbn_is_a_perfect_match():
    results, _, _ = run('9780765356147', book(1, 'Anything', 'Anyone'))
    assert results[0]['highest_fuzz'] == 100


def test_unwanted_results():
    books = [book(1, 'A', ''), book(2, '', 'B'), book(3, 'C', 'D', language='fr'), book(4, 'E', 'F')]
    assert [r['bookid'] for r in run('x', *books)[0]] == ['4']
    bookbagofholding.CONFIG['IMP_PREFLANG'] = 'All'
    assert sorted(r['bookid'] for r in run('x', *books)[0]) == ['3', '4']


def test_known_author():
    DBConnection().action('INSERT INTO authors (AuthorID, AuthorName) VALUES ("a1", "Garth Nix")')
    results, _, _ = run('x', book(1, 'Sabriel', 'Garth Nix'), book(2, 'Dune', 'Frank Herbert'))
    assert {r['bookid']: r['authorid'] for r in results} == {'1': 'a1', '2': ''}


def test_errors():
    results, message, _ = run('x', book(1, 'Sabriel', 'Garth Nix'), error='No answer')
    assert len(results) == 1 and message == 'No answer'
    with patch.object(sources, 'search', side_effect=RuntimeError('boom')):
        results, message = search.search('x')
    assert results == [] and 'check the log' in message


def test_one_source():
    with patch.object(sources, 'search', return_value=Result()) as ask:
        search.search('x', 'openlibrary')
        search.search('x')
    assert [call.args[2] for call in ask.call_args_list] == ['openlibrary', sources.AUTOMATIC]
