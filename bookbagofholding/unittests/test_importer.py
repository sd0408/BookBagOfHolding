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

Tests cover what happens when Google Books can't be reached. Adding authors and
books is covered by test_metadata_queue.py.
- search_with_error tells a failed search from an empty one
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import importer


@pytest.fixture
def author_env(temp_db):
    saved = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG.update({'GB_API': 'test-key', 'NEWAUTHOR_STATUS': 'Wanted', 'NEWAUTHOR_AUDIO': 'Skipped',
                                    'NEWBOOK_STATUS': 'Ignored', 'NEWAUDIO_STATUS': 'Ignored'})
    yield
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(saved)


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
