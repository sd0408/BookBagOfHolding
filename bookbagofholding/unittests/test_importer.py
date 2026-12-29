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
Unit tests for bookbagofholding.importer module.

Tests cover what happens when Google Books can't be reached:
- addAuthorToDB keeps the author due for an update
- search_with_error tells a failed search from an empty one
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import importer
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import today
from bookbagofholding.gb import NEVER_LOADED


@pytest.fixture
def author_env(temp_db):
    saved = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG.update({'GB_API': 'test-key', 'NEWAUTHOR_STATUS': 'Wanted', 'NEWAUTHOR_AUDIO': 'Skipped',
                                    'NEWBOOK_STATUS': 'Ignored', 'NEWAUDIO_STATUS': 'Ignored'})
    with patch.object(importer, 'getAuthorImage', return_value=''), \
            patch.object(importer, 'update_totals'), \
            patch.object(importer, 'retry_authors_soon') as retry:
        yield DBConnection(), retry
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(saved)


def google(error=''):
    """ Patch get_author_books to succeed, or to fail with an error """
    def load(self, *args, **kwargs):
        self.error = error
    return patch.object(importer.GoogleBooks, 'get_author_books', autospec=True, side_effect=load)


def the_author(db):
    return db.match('SELECT AuthorID, Status, DateAdded FROM authors WHERE AuthorName="Neil Gaiman"')


class TestAddAuthorToDB:
    def test_loaded_author_is_dated_today(self, author_env):
        db, retry = author_env
        with google():
            importer.addAuthorToDB('Neil Gaiman')
        assert the_author(db)['DateAdded'] == today()
        assert the_author(db)['Status'] == 'Wanted'
        retry.assert_not_called()

    def test_failed_new_author_is_kept_and_retried(self, author_env):
        db, retry = author_env
        with google('Google Books has reached its daily limit.'):
            msg = importer.addAuthorToDB('Neil Gaiman')
        assert 'daily limit' in msg
        assert the_author(db)['DateAdded'] == NEVER_LOADED
        assert the_author(db)['Status'] == 'Wanted'
        retry.assert_called_once()

    def test_retry_uses_new_author_statuses(self, author_env):
        db, _ = author_env
        with google('down'):
            importer.addAuthorToDB('Neil Gaiman')
        with google() as load:
            importer.addAuthorToDB(refresh=True, authorid=the_author(db)['AuthorID'])
        assert load.call_args.kwargs['bookstatus'] == 'Wanted'
        assert load.call_args.kwargs['audiostatus'] == 'Skipped'
        assert the_author(db)['DateAdded'] == today()

    def test_failed_refresh_keeps_the_old_date(self, author_env):
        db, retry = author_env
        db.action('INSERT INTO authors (AuthorID, AuthorName, Status, DateAdded) '
                  'VALUES ("a1", "Neil Gaiman", "Active", "2026-01-01")')
        with google('down') as load:
            importer.addAuthorToDB(refresh=True, authorid='a1')
        assert the_author(db)['DateAdded'] == '2026-01-01'
        assert load.call_args.kwargs['bookstatus'] == 'Ignored'  # new books by an author we already had
        retry.assert_not_called()


class TestSearchWithError:
    def test_nothing_found_is_not_an_error(self, author_env):
        with patch('bookbagofholding.gb.gb_json_request', return_value=({'totalItems': 0}, False)):
            assert importer.search_with_error('anything') == ([], '')

    def test_failed_request_is_an_error(self, author_env):
        with patch('bookbagofholding.gb.gb_json_request', return_value=(None, False)):
            results, error = importer.search_with_error('anything')
        assert results == []
        assert 'did not answer' in error

    def test_unexpected_exception_does_not_hang(self, author_env):
        with patch.object(importer.GoogleBooks, '_get_items', side_effect=RuntimeError('boom')):
            results, error = importer.search_with_error('anything')
        assert results == []
        assert error
