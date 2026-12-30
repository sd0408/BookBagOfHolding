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
Unit tests for bookbagofholding.metadata.languages and matching modules.

Tests cover:
- choosing an edition by its language
- comparing isbns, authors and titles
- merging duplicates, and recognising collections
"""

import pytest

import bookbagofholding
from bookbagofholding.metadata import languages, matching
from bookbagofholding.metadata.record import Book


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setitem(bookbagofholding.CONFIG, 'IMP_PREFLANG', 'en, eng, en-US, fre')


def test_isbn13():
    assert languages.isbn13('0-441-17271-7') == '9780441172719'
    assert languages.isbn13('080442957X') == '9780804429573'
    assert languages.isbn13('9780441172719') == '9780441172719'
    assert [languages.isbn13(bad) for bad in ('', None, '123', 'X' * 13)] == [''] * 4


@pytest.mark.parametrize('isbn, language', [
    ('9780441172719', 'eng'), ('0441172717', 'eng'), ('9788587193858', 'bra'), ('9782266080682', 'fre'), ('x', '')])
def test_isbn_language(isbn, language):
    assert languages.isbn_language(isbn) == language


def test_choose_language():
    assert languages.choose(['ger', 'eng']) == 'en'
    assert languages.choose(['fr']) == 'fre'  # as it is in our settings
    assert languages.choose(['ger']) == languages.choose([]) == ''
    bookbagofholding.CONFIG['IMP_PREFLANG'] = 'All'
    assert languages.choose(['ger']) == 'ger'


def test_choose_isbn():
    isbns = ['8587193856', '0441172717', '978-0-441-17271-9', '9788587193858']
    assert languages.choose_isbn(isbns) == ('9780441172719', 'en')
    assert languages.choose_isbn(['9788587193858']) == ('', '')


@pytest.mark.parametrize('one, other', [
    ('The Hobbit', 'Hobbit'), ('Mort (Discworld #4)', 'mort'), ('Dungeons & Dragons', 'Dungeons and Dragons'),
    ('The Handmaid\u2019s Tale', "Handmaid's Tale"), ('Dune: Messiah', 'Dune. Messiah')])
def test_same_title(one, other):
    assert matching.title_key(one) == matching.title_key(other)


def test_different_titles():
    assert matching.title_key('Dune') != matching.title_key('Dune Messiah')
    assert matching.title_key('\u6c99\u4e18') != matching.title_key('\u6cb9')  # nothing left without accents


@pytest.mark.parametrize('title, expected', [
    ('The Stormlight Archive, Books 1-5', True), ('Dune Boxed Set', True), ('The Expanse 6 Books Collection Set', True),
    ('Discworld Omnibus', True), ('The Complete Series', True),
    ('The Jungle Book', False), ('Book of Love Answers', False), ('Set the Night on Fire', False),
    ('The 7 1/2 Deaths of Evelyn Hardcastle', False), ('The Collection', False)])
def test_collections(title, expected):
    assert matching.is_collection(Book('x', '1', title=title)) is expected
    assert matching.is_collection(Book('x', '1', title=title, collection=True))


def test_merge():
    books = [Book('a', '1', title='Dune', author='Frank Herbert', isbn='0441172717', pages=600),
             Book('b', '2', title='Dune: Deluxe Edition', author='Frank Herbert', isbns=['9780441172719'],
                  description='Sand', pages=700),
             Book('b', '3', title='The Dune', author='FRANK HERBERT', cover='http://x'),
             Book('b', '4', title='Dune', author='Brian Herbert'),
             Book('b', '5', title='Dune Messiah', author='Frank Herbert')]
    merged = matching.merge(books)
    assert [book.id for book in merged] == ['1', '4', '5']
    assert (merged[0].description, merged[0].cover, merged[0].pages) == ('Sand', 'http://x', 600)
