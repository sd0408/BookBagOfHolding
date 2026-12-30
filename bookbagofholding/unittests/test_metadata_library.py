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
Unit tests for bookbagofholding.metadata.library module.

Tests cover:
- which books of an author are added, updated, ignored or left alone
- checking the language
- adding a single book and its author
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import NEVER_LOADED, library, sources
from bookbagofholding.metadata.record import Book, Result


def book(bookid, title=None, **kwargs):
    return Book('test', bookid, title=title or 'Title ' + bookid,
                **dict({'author': 'Garth Nix', 'language': 'eng', 'date': '2001'}, **kwargs))


@pytest.fixture(autouse=True)
def author(google):
    """ The app's own database, with an author """
    DBConnection().action('INSERT INTO authors (AuthorID, AuthorName) VALUES ("a1", "Garth Nix")')
    bookbagofholding.CONFIG['IMP_PREFLANG'] = 'en, eng'


def load(*books, error='', **kwargs):
    with patch.object(sources, 'author_books', return_value=Result(list(books), error=error)), \
            patch.object(library, 'getBookCover', return_value=('', '')), \
            patch.object(library, 'cache_img', side_effect=lambda kind, name, *_, **__: (name + '.jpg', True, False)), \
            patch.object(library, 'getWorkPage', return_value=''):
        return library.load_author_books('a1', 'Garth Nix', **kwargs)


def statuses():
    return {row['BookID']: row['Status'] for row in DBConnection().select('SELECT BookID, Status FROM books')}


class TestLoadAuthorBooks:
    def test_new_books(self):
        assert load(book('b1', 'Sabriel: "One"', cover='http://x'), book('b2', date='2005'), bookstatus='Wanted').error == ''
        row = DBConnection().match('SELECT * FROM books WHERE BookID="b1"')
        assert (row['BookName'], row['Status'], row['BookImg']) == ('Sabriel. One', 'Wanted', 'b1.jpg')
        author = DBConnection().match('SELECT * FROM authors')
        assert (author['Status'], author['LastBookID']) == ('Active', 'b2')

    def test_books_are_kept_when_the_source_fails_partway(self):
        assert load(book('b1'), error='No answer').error == 'No answer'
        assert statuses() == {'b1': 'Skipped'}

    def test_crash(self):
        with patch.object(sources, 'author_books', side_effect=RuntimeError('boom')):
            assert 'check the log' in library.load_author_books('a1', 'Garth Nix').error

    def test_same_book_from_another_source_is_not_added(self):
        load(book('b1', 'Sabriel (Old Kingdom 1)', isbn='9780064471831'), book('b2', 'Lirael'))
        load(book('hc:1', 'Sabriel'), book('hc:2', 'Lirael!'), book('hc:3', 'Other Title', isbns=['0064471837']),
             book('hc:4', 'Abhorsen'))
        assert set(statuses()) == {'b1', 'b2', 'hc:4'}

    def test_rejected(self):
        load(book('b1', '?!'), book('b2', author=''), book('b3', language='fr'), Book('test', 'b4', author='Garth Nix',
                                                                                    language='eng'))
        assert statuses() == {}

    def test_same_title_is_added_once(self):
        load(book('b1', 'Sabriel'), book('b2', 'SABRIEL'))
        assert statuses() == {'b1': 'Skipped'}

    @pytest.mark.parametrize('setting, bad', [
        ('NO_FUTURE', {'date': '2999-01'}), ('NO_PUBDATE', {'date': ''}), ('NO_ISBN', {'isbn': '123'})])
    def test_optional_rejections(self, setting, bad):
        load(book('b1', **bad))
        assert statuses() == {'b1': 'Skipped'}
        DBConnection().action('DELETE FROM books')
        bookbagofholding.CONFIG[setting] = 1
        load(book('b1', **bad))
        assert statuses() == {}
        bookbagofholding.CONFIG['IMP_IGNORE'] = 1
        load(book('b1', **bad))
        assert statuses() == {'b1': 'Ignored'}

    def test_refresh_keeps_status_and_manual_edits(self):
        load(book('b1'), book('b2'), book('b3'))
        db = DBConnection()
        db.action('UPDATE books SET Status="Open", BookFile="/x" WHERE BookID="b1"')
        db.action('UPDATE books SET Manual="1", BookDesc="Mine" WHERE BookID="b2"')
        load(book('b1', description='New'), book('b2', description='New'), book('b3', description='New'), refresh=True)
        rows = {row['BookID']: row for row in db.select('SELECT * FROM books')}
        assert (rows['b1']['Status'], rows['b1']['BookFile'], rows['b1']['BookDesc']) == ('Open', '/x', 'New')
        assert [rows[i]['BookDesc'] for i in ('b2', 'b3')] == ['Mine', 'New']


class TestLanguage:
    @pytest.mark.parametrize('isbn, stated, expected', [
        ('9780061474330', 'en', 'eng'), ('9783161484100', 'en', 'ger'), ('0061474330', 'en', 'eng'),
        ('9783161484100', 'fr', 'fr'), ('', 'en', 'en')])
    def test_isbn_prefix(self, isbn, stated, expected):
        with patch.object(library, 'thingLang') as ask, \
                patch.dict(bookbagofholding.isbn_978_dict, {'0': 'eng', '3': 'ger'}):
            counts = dict.fromkeys(('langcached', 'langchange', 'thinglang'), 0)
            assert library._check_language(DBConnection(), book('b1', isbn=isbn, language=stated), counts) == expected
        ask.assert_not_called()

    def test_librarything_answer_is_saved(self):
        counts = dict.fromkeys(('langcached', 'langchange', 'thinglang'), 0)
        with patch.object(library, 'thingLang', return_value='fre') as ask:
            for _ in range(2):
                assert library._check_language(DBConnection(), book('b1', isbn='9999999999999', language='en'),
                                               counts) == 'fre'
        ask.assert_called_once()


class TestAddBook:
    def add(self, *books, error='', **kwargs):
        with patch.object(sources, 'book', return_value=Result(list(books), error=error)), \
                patch.object(library, 'getBookCover', return_value=('', '')), \
                patch.object(library, 'getWorkPage', return_value=''):
            return library.add_book('b1', **kwargs)

    def test_known_author(self):
        assert self.add(book('b1'), bookstatus='Wanted').saved_as == 'b1'
        row = DBConnection().match('SELECT * FROM books')
        assert (row['AuthorID'], row['Status']) == ('a1', 'Wanted')

    @pytest.mark.parametrize('load_books, added', [(0, False), (1, True)])
    def test_new_author(self, load_books, added):
        bookbagofholding.CONFIG['NEWAUTHOR_BOOKS'] = load_books
        with patch.object(library.metadata_jobs, 'enqueue') as enqueue:
            self.add(book('b1', author='Frank Herbert'))
        row = DBConnection().match('SELECT DateAdded FROM authors WHERE AuthorName="Frank Herbert"')
        assert (row['DateAdded'] == NEVER_LOADED) is added
        assert enqueue.called is added

    def test_nothing_to_add(self):
        for answer, error in [(self.add(), ''), (self.add(book('b1', author='')), ''),
                              (self.add(error='No answer'), 'No answer')]:
            assert (answer.error, answer.saved_as) == (error, '')
        assert statuses() == {}

    def test_book_we_have_from_another_source(self):
        self.add(book('b1', 'The Old Kingdom: Sabriel', isbn='0064471837'))
        for new in (book('hc:1', 'Old Kingdom: Sabriel (Abhorsen #1)'),
                    book('hc:2', 'Something Else', isbns=['9999999999999', '9780064471831'])):
            assert self.add(new).saved_as == 'b1'
        assert len(statuses()) == 1
