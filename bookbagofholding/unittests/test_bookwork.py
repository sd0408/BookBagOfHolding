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

from bookbagofholding import bookwork
from bookbagofholding.metadata import sources
from bookbagofholding.metadata.record import Book, Result


class TestGetBookDesc:
    @pytest.mark.parametrize('result, expected', [
        (Result([Book('test', '1', description='Wizards')]), 'Wizards'),
        (Result(), ''),
        (Result(error='No answer'), None)])
    def test_answers(self, result, expected):
        with patch.object(sources, 'description', return_value=result) as ask:
            assert bookwork.get_book_desc('9780064471831', 'Garth Nix', 'Sabriel') == expected
        author, title, matches = ask.call_args.args
        assert (author, title) == ('Garth Nix', 'Sabriel')
        assert matches(Book('test', '1', title='Sabriel', author='Garth Nix'))
        assert not matches(Book('test', '1', title='Sabriel', author='Frank Herbert'))
