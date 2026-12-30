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
Scores from 0 to 100 for how alike two strings are.

The scores match the ones from fuzzywuzzy, which we used before and which is no longer maintained,
because the match ratios in config.ini were chosen for it.
"""

import re

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein


def _words(text):
    return re.sub(r'\W', ' ', text).lower().strip()


def ratio(a, b):
    return round(fuzz.ratio(a, b))


def token_sort_ratio(a, b):
    """ Ignores case, punctuation and the order of the words """
    return round(fuzz.token_sort_ratio(a, b, processor=_words))


def token_set_ratio(a, b):
    """ Like token_sort_ratio, and also ignores words that only one of them has """
    return round(fuzz.token_set_ratio(a, b, processor=_words))


def partial_ratio(a, b):
    """ How well the shorter string fits somewhere in the longer one.

        rapidfuzz has its own partial_ratio, which finds a better fit. That makes it score too high for
        a different book in the same series, so it matches the wrong book more often. This only tries
        the places where some of the characters line up, as fuzzywuzzy did. """
    if a == b:
        return 100 if a is not None else 0
    if not a or not b:
        return 0
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    best = 0
    for block in Levenshtein.editops(shorter, longer).as_matching_blocks():
        start = max(block.b - block.a, 0)
        best = max(best, fuzz.ratio(shorter, longer[start:start + len(shorter)]))
    return 100 if best > 99.5 else round(best)
