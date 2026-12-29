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
Unit tests for bookbagofholding.bulkadd module.

Tests cover:
- parse_author_list() input cleaning
- start_bulk_add() validation
- mark_audiobooks_wanted() status rules
- add_one_author() found / existing / not found handling
- bulk_add_authors() totals and not-found report
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import bulkadd, gbquota
from bookbagofholding.database import DBConnection
from bookbagofholding.gb import NEVER_LOADED


@pytest.fixture
def bulk_env(temp_db):
    """A clean job state, a test database, and a GoogleBooks key so jobs can start."""
    original_config = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG['GB_API'] = 'test-key'
    bookbagofholding.CONFIG['IMP_AUTOSEARCH'] = 0
    bulkadd._job.clear()
    bulkadd._job.update(bulkadd._empty_job())
    with patch('bookbagofholding.bulkadd.update_totals'):
        yield DBConnection()
    bulkadd._job.clear()
    bulkadd._job.update(bulkadd._empty_job())
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(original_config)


def add_author_row(db, authorid, name):
    db.action('INSERT INTO authors (AuthorID, AuthorName, Status) VALUES (?, ?, "Active")', (authorid, name))


def add_book_row(db, bookid, authorid, status='Skipped', audiostatus='Skipped'):
    db.action('INSERT INTO books (BookID, AuthorID, BookName, Status, AudioStatus) VALUES (?, ?, ?, ?, ?)',
              (bookid, authorid, 'Book %s' % bookid, status, audiostatus))


def fake_add_author(books_per_author):
    """ Build a stand-in for importer.addAuthorToDB that inserts an author and
        a number of books, keyed by author name. Names missing from the dict get
        an author row with no books, like GoogleBooks returning nothing.
    """
    def _add(authorname=None, refresh=False, authorid=None, addbooks=True):
        db = DBConnection()
        aid = 'GB:' + authorname
        add_author_row(db, aid, authorname)
        for i in range(books_per_author.get(authorname, 0)):
            add_book_row(db, '%s-%s' % (aid, i), aid)
    return _add


class TestParseAuthorList:

    def test_one_per_line(self):
        assert bulkadd.parse_author_list('Terry Pratchett\nNeil Gaiman') == ['Terry Pratchett', 'Neil Gaiman']

    def test_semicolons_and_windows_newlines(self):
        assert bulkadd.parse_author_list('A Author;B Author\r\nC Author') == ['A Author', 'B Author', 'C Author']

    def test_commas_are_kept_in_names(self):
        assert bulkadd.parse_author_list('Pratchett, Terry') == ['Pratchett, Terry']

    def test_strips_blanks_quotes_comments_and_whitespace(self):
        text = '\n  "Terry   Pratchett"  \n\n# my list\n\'Neil Gaiman\'\n'
        assert bulkadd.parse_author_list(text) == ['Terry Pratchett', 'Neil Gaiman']

    def test_removes_case_insensitive_duplicates(self):
        assert bulkadd.parse_author_list('Neil Gaiman\nneil gaiman\nNEIL GAIMAN') == ['Neil Gaiman']

    def test_empty_input(self):
        assert bulkadd.parse_author_list('') == []
        assert bulkadd.parse_author_list(None) == []


class TestStartBulkAdd:

    def test_rejects_empty_list(self, bulk_env):
        started, message = bulkadd.start_bulk_add('  \n ')
        assert started is False
        assert 'No author names' in message

    def test_rejects_when_no_gb_key(self, bulk_env):
        bookbagofholding.CONFIG['GB_API'] = ''
        started, message = bulkadd.start_bulk_add('Neil Gaiman')
        assert started is False
        assert 'API key' in message

    def test_rejects_too_many(self, bulk_env):
        names = '\n'.join('Author %s' % i for i in range(bulkadd.MAX_AUTHORS + 1))
        started, message = bulkadd.start_bulk_add(names)
        assert started is False
        assert 'Too many' in message

    def test_rejects_while_running(self, bulk_env):
        bulkadd._job['running'] = True
        started, message = bulkadd.start_bulk_add('Neil Gaiman')
        assert started is False
        assert 'already running' in message

    @patch('bookbagofholding.bulkadd.threading.Thread')
    def test_starts_thread_and_sets_state(self, mock_thread, bulk_env):
        started, message = bulkadd.start_bulk_add('Neil Gaiman\nTerry Pratchett')
        assert started is True
        mock_thread.assert_called_once()
        assert mock_thread.call_args.kwargs['args'] == [['Neil Gaiman', 'Terry Pratchett']]
        status = bulkadd.get_status()
        assert status['running'] is True
        assert status['total'] == 2


class TestMarkAudiobooksWanted:

    def test_only_changes_skipped_audio_on_non_ignored_books(self, bulk_env):
        db = bulk_env
        add_author_row(db, 'a1', 'Author One')
        add_book_row(db, 'skipped', 'a1', audiostatus='Skipped')
        add_book_row(db, 'nullaudio', 'a1', audiostatus=None)
        add_book_row(db, 'have', 'a1', audiostatus='Have')
        add_book_row(db, 'open', 'a1', audiostatus='Open')
        add_book_row(db, 'snatched', 'a1', audiostatus='Snatched')
        add_book_row(db, 'audioignored', 'a1', audiostatus='Ignored')
        add_book_row(db, 'ebookignored', 'a1', status='Ignored', audiostatus='Skipped')

        changed = bulkadd.mark_audiobooks_wanted('a1')

        assert sorted(changed) == ['nullaudio', 'skipped']
        rows = {r['BookID']: r['AudioStatus'] for r in db.select('SELECT BookID, AudioStatus FROM books')}
        assert rows['skipped'] == 'Wanted'
        assert rows['nullaudio'] == 'Wanted'
        assert rows['have'] == 'Have'
        assert rows['open'] == 'Open'
        assert rows['snatched'] == 'Snatched'
        assert rows['audioignored'] == 'Ignored'
        assert rows['ebookignored'] == 'Skipped'

    def test_only_touches_the_given_author(self, bulk_env):
        db = bulk_env
        add_author_row(db, 'a1', 'Author One')
        add_author_row(db, 'a2', 'Author Two')
        add_book_row(db, 'b1', 'a1')
        add_book_row(db, 'b2', 'a2')

        bulkadd.mark_audiobooks_wanted('a1')

        assert db.match('SELECT AudioStatus FROM books WHERE BookID="b2"')['AudioStatus'] == 'Skipped'


class TestAddOneAuthor:

    def test_new_author_with_books_is_added(self, bulk_env):
        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=fake_add_author({'Neil Gaiman': 3})):
            result, info = bulkadd.add_one_author('Neil Gaiman')
        assert result == 'added'
        assert info['books'] == 3
        assert len(info['audio_wanted']) == 3

    def test_author_with_no_books_is_not_found_and_removed(self, bulk_env):
        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=fake_add_author({})):
            result, info = bulkadd.add_one_author('Nobody Real')
        assert result == 'not_found'
        assert info['name'] == 'Nobody Real'
        assert not bulk_env.match('SELECT * FROM authors WHERE AuthorName="Nobody Real"')

    def test_author_add_failure_is_not_found(self, bulk_env):
        with patch('bookbagofholding.bulkadd.addAuthorToDB', return_value=None):
            result, _ = bulkadd.add_one_author('Neil Gaiman')
        assert result == 'not_found'

    def test_existing_author_is_not_reloaded_but_audio_is_wanted(self, bulk_env):
        db = bulk_env
        add_author_row(db, 'a1', 'Neil Gaiman')
        add_book_row(db, 'b1', 'a1')
        with patch('bookbagofholding.bulkadd.addAuthorToDB') as mock_add:
            result, info = bulkadd.add_one_author('Neil Gaiman')
        mock_add.assert_not_called()
        assert result == 'existing'
        assert info['books'] == 0
        assert info['audio_wanted'] == ['b1']

    def test_invalid_name_is_not_found(self, bulk_env):
        with patch('bookbagofholding.bulkadd.addAuthorToDB') as mock_add:
            result, _ = bulkadd.add_one_author('x')
        mock_add.assert_not_called()
        assert result == 'not_found'

    def test_author_is_kept_when_google_cannot_be_reached(self, bulk_env):
        def quota_gone(authorname=None, **kwargs):
            add_author_row(bulk_env, 'a1', authorname)
            bulk_env.action('UPDATE authors SET DateAdded=?', (NEVER_LOADED,))

        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=quota_gone):
            result, info = bulkadd.add_one_author('Neil Gaiman')
        assert result == 'waiting'
        assert info == {'name': 'Neil Gaiman', 'authorid': 'a1'}
        assert bulk_env.match('SELECT * FROM authors WHERE AuthorID="a1"')

    def test_waiting_author_is_loaded_when_added_again(self, bulk_env):
        add_author_row(bulk_env, 'a1', 'Neil Gaiman')
        bulk_env.action('UPDATE authors SET DateAdded=?', (NEVER_LOADED,))

        def load(authorname=None, **kwargs):
            add_book_row(bulk_env, 'b1', 'a1')
            bulk_env.action('UPDATE authors SET DateAdded="2026-12-29"')

        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=load):
            result, info = bulkadd.add_one_author('Neil Gaiman')
        assert result == 'added'
        assert info['audio_wanted'] == ['b1']


class TestBulkAddAuthors:

    def test_reports_waiting_authors_and_why(self, bulk_env):
        gbquota.pause(3600, 'Queries per day')
        with patch('bookbagofholding.bulkadd.add_one_author',
                   return_value=('waiting', {'name': 'Neil Gaiman', 'authorid': 'a1'})):
            status = bulkadd.bulk_add_authors(['Neil Gaiman'])
        assert status['waiting'] == [{'name': 'Neil Gaiman', 'authorid': 'a1'}]
        assert status['not_found'] == []
        assert 'daily limit' in status['notice']

    def test_reports_totals_and_not_found(self, bulk_env):
        add_author_row(bulk_env, 'existing1', 'Terry Pratchett')
        add_book_row(bulk_env, 'tp1', 'existing1')
        books = {'Neil Gaiman': 4, 'Ursula K. Le Guin': 2}
        bulkadd._job['running'] = True
        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=fake_add_author(books)):
            status = bulkadd.bulk_add_authors(['Neil Gaiman', 'Fake Person', 'Ursula K. Le Guin',
                                               'Terry Pratchett'])

        assert status['running'] is False
        assert status['processed'] == 4
        assert status['not_found'] == ['Fake Person']
        assert [a['name'] for a in status['added']] == ['Neil Gaiman', 'Ursula K. Le Guin']
        assert [a['name'] for a in status['existing']] == ['Terry Pratchett']
        assert status['books_added'] == 6
        assert status['audio_wanted'] == 7  # 6 new + 1 from the existing author
        assert status['finished'] is not None

    def test_one_failure_does_not_stop_the_batch(self, bulk_env):
        good = fake_add_author({'Neil Gaiman': 1})

        def flaky(authorname=None, **kwargs):
            if authorname == 'Broken Author':
                raise RuntimeError('boom')
            return good(authorname=authorname, **kwargs)

        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=flaky):
            status = bulkadd.bulk_add_authors(['Broken Author', 'Neil Gaiman'])

        assert status['not_found'] == ['Broken Author']
        assert status['books_added'] == 1
        assert status['error'] == ''

    def test_starts_audio_search_when_autosearch_enabled(self, bulk_env):
        bookbagofholding.CONFIG['IMP_AUTOSEARCH'] = 1
        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=fake_add_author({'Neil Gaiman': 2})), \
                patch.object(bookbagofholding, 'USE_NZB', return_value=1, create=True), \
                patch('bookbagofholding.bulkadd.threading.Thread') as mock_thread:
            bulkadd.bulk_add_authors(['Neil Gaiman'])

        mock_thread.assert_called_once()
        books, library = mock_thread.call_args.kwargs['args']
        assert library == 'AudioBook'
        assert len(books) == 2

    def test_no_search_when_autosearch_disabled(self, bulk_env):
        with patch('bookbagofholding.bulkadd.addAuthorToDB', side_effect=fake_add_author({'Neil Gaiman': 2})), \
                patch('bookbagofholding.bulkadd.threading.Thread') as mock_thread:
            bulkadd.bulk_add_authors(['Neil Gaiman'])
        mock_thread.assert_not_called()
