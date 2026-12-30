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
Tests for reading the output of calibredb
"""

from unittest.mock import patch

import pytest

from bookbagofholding import calibre

LIST = '[\n  {\n    "id": 1,\n    "title": "Ink [1]"\n  }\n]'
UPGRADING = 'Upgrading database to version 27...\n'  # printed once, when Calibre 9 opens an older library


@pytest.mark.parametrize('output', [LIST, LIST + UPGRADING, UPGRADING + LIST])
def test_list(output):
    with patch('bookbagofholding.calibre.calibredb', return_value=(output, '', 0)):
        assert calibre.calibreList('', '') == [{'id': 1, 'title': 'Ink [1]'}]


def test_empty_list():
    with patch('bookbagofholding.calibre.calibredb', return_value=('[]', '', 0)):
        assert calibre.calibreList('', '') == []


def test_error():
    with patch('bookbagofholding.calibre.calibredb', return_value=('', 'No library', 1)):
        assert calibre.calibreList('', '') == 'No library'
