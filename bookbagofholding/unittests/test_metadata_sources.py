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
Unit tests for bookbagofholding.metadata.sources module.

Tests cover:
- asking the next source when one fails or doesn't know
- the combined state of all sources
"""

from unittest.mock import Mock, patch

import pytest

from bookbagofholding.metadata import sources
from bookbagofholding.metadata.record import FAILED, FOUND, NOT_FOUND, Book, Query, Result, State

HIT = Result([Book('test', '1')])
MISS = Result()
ERROR = Result(error='No answer')


@pytest.mark.parametrize('answers, status, asked', [
    ([HIT, HIT], FOUND, 1), ([MISS, HIT], FOUND, 2), ([ERROR, HIT], FOUND, 2),
    ([ERROR, MISS], FAILED, 2), ([MISS, ERROR], FAILED, 2), ([MISS, MISS], NOT_FOUND, 2)])
def test_fallback(answers, status, asked):
    fakes = [Mock(**{'search.return_value': answer}) for answer in answers]
    with patch.object(sources, 'SOURCES', fakes):
        assert sources.search(Query('x')).status == status
    assert sum(fake.search.call_count for fake in fakes) == asked


@pytest.mark.parametrize('states, message', [
    (['', ''], ''), (['later', ''], ''), (['later', 'sooner'], 'sooner'), (['key', 'later'], 'later'),
    (['key'], 'key')])
def test_state(states, message):
    known = {'': State(), 'later': State(paused_until=200, message='later'),
             'sooner': State(paused_until=100, message='sooner'), 'key': State(problem='key', message='key')}
    with patch.object(sources, 'SOURCES', [Mock(**{'state.return_value': known[name]}) for name in states]):
        assert sources.state().message == message
