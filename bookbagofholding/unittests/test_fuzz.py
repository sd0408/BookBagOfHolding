#  This file is part of Bookbag of Holding.
#  Bookbag of Holding is free software':'you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.

"""
Tests for the scores that decide which book a file or a search result is.
"""

import pytest

from bookbagofholding import fuzz


# The expected scores come from fuzzywuzzy 0.18
@pytest.mark.parametrize('a, b, ratio, partial, token_sort, token_set', [
    ('Lord Of The Rings', 'The Lord Of The Rings', 89, 100, 89, 100),
    ('Lord Of The Rings, The', 'The Lord Of The Rings', 79, 81, 100, 100),
    ('dead ever after', 'after dead - charlaine harris', 41, 53, 57, 80),
    ('Dune_Messiah', 'Dune Messiah (Dune #2)', 65, 92, 71, 85),
    ('The Final Empire', 'the final empire', 81, 81, 100, 100),
    ('Defiance of he Fall 9', 'Defiance of the Fall 9', 98, 95, 84, 98),
    ('Война и мир', 'Анна Каренина', 33, 36, 33, 33),
    ('1984', 'Animal Farm', 0, 0, 0, 0),
])
def test_scores(a, b, ratio, partial, token_sort, token_set):
    assert (fuzz.ratio(a, b), fuzz.partial_ratio(a, b), fuzz.token_sort_ratio(a, b),
            fuzz.token_set_ratio(a, b)) == (ratio, partial, token_sort, token_set)


def test_partial_ratio_does_not_match_the_wrong_part_of_a_series():
    """ rapidfuzz.fuzz.partial_ratio gives 97 and 96 here, fuzzywuzzy gave these scores """
    assert fuzz.partial_ratio('limerence. episode 1 [retail]', 'limerence. episode 3') == 95
    assert fuzz.partial_ratio('all he skills 3', 'all the skills') == 93


@pytest.mark.parametrize('score', [fuzz.ratio, fuzz.partial_ratio, fuzz.token_sort_ratio, fuzz.token_set_ratio])
def test_empty(score):
    assert score('', 'Dune') == score('Dune', '') == score(None, 'Dune') == 0
