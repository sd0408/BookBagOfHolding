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
Checks that the code doesn't use anything that a newer version of Python warns about.
"""

import datetime
import pathlib
import warnings

import pytest

import bookbagofholding
from bookbagofholding import formatter

FOLDER = pathlib.Path(bookbagofholding.__file__).parent
FILES = [p for p in sorted(FOLDER.rglob('*.py')) if 'unittests' not in p.parts]


@pytest.mark.parametrize('path', FILES, ids=lambda p: str(p.relative_to(FOLDER)))
def test_compiles_without_warnings(path):
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        compile(path.read_text(encoding='utf-8'), str(path), 'exec')


def test_utcnow_compares_with_database_times():
    stored = formatter.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    parsed = datetime.datetime.strptime(stored, '%Y-%m-%d %H:%M:%S')
    assert datetime.timedelta(0) <= formatter.utcnow() - parsed < datetime.timedelta(seconds=5)
