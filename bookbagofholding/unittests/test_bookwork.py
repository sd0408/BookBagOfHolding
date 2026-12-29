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
Unit tests for bookbagofholding.bookwork module.

Tests cover:
- get_book_desc
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import bookwork


@pytest.fixture
def desc_config():
    saved = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG.update({'GB_API': 'test-key', 'GB_COUNTRY': 'US'})
    yield
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(saved)


def item(author, title, desc):
    return {'volumeInfo': {'authors': [author], 'title': title, 'description': desc}}


class TestGetBookDesc:
    def test_one_plain_text_request(self, desc_config):
        reply = {'items': [item('Some Critic', 'Sabriel', 'wrong'), item('Garth Nix', 'Sabriel', 'right')]}
        with patch.object(bookwork, 'gb_json_request', return_value=(reply, True)) as req:
            assert bookwork.get_book_desc('9780064471831', 'Garth Nix', 'Sabriel') == 'right'
        req.assert_called_once()
        url = req.call_args.args[0]
        assert 'q=Sabriel+Garth+Nix&' in url
        assert '&country=US' in url

    def test_error_is_none_and_no_match_is_empty(self, desc_config):
        with patch.object(bookwork, 'gb_json_request', return_value=(None, False)):
            assert bookwork.get_book_desc(None, 'Garth Nix', 'Sabriel') is None
        with patch.object(bookwork, 'gb_json_request', return_value=({'items': []}, True)):
            assert bookwork.get_book_desc(None, 'Garth Nix', 'Sabriel') == ''
