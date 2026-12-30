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


# example
"""
Deciding whether two books or authors are the same, as sources spell them differently.
"""

import re

from bookbagofholding.formatter import unaccented_str
from bookbagofholding.metadata.languages import isbn13
from bookbagofholding.metadata.record import Book
from fuzzywuzzy import fuzz

SAME_AUTHOR = 90  # author_score of two spellings of one name

COLLECTION = re.compile(r'\b(box(ed)? ?set|omnibus|sampler|bundle|complete (series|collection)|'
                        r'(books?|volumes?|vols?) \d+ ?(-|\u2013|to|through) ?\d+|'
                        r'(\d+|two|three|four|five|six|seven) ?-?books? (box(ed)? |collection|set|series))\b', re.I)


def normalise(name):
    """ Lowercase unaccented name with punctuation as spaces, so "J.K. Rowling" matches "J. K. Rowling" """
    name = re.sub(r'[^\w\s]', ' ', unaccented_str(name).lower())
    return ' '.join(name.split())


def author_score(name, other):
    """ How well two names match, up to 100 """
    return fuzz.ratio(normalise(name), normalise(other))


def title_key(title):
    """ The same for two spellings of one title """
    title = re.sub(r'\s*\([^)]*\)\s*$', '', title)  # often the series
    key = normalise(title.replace('&', ' and ').replace("'", '').replace('\u2019', ''))
    return re.sub(r'^(the|a|an) (?=.)', '', key) or title.strip().lower()


def is_collection(book):
    """ True if it's several books in one """
    return book.collection or bool(COLLECTION.search('%s %s' % (book.title, book.subtitle)))


def merge(books):
    """ Leave one of each book, the first, with any gaps filled from the others. Two are the
        same if they have the same author, and either an isbn or the title in common """
    kept = []
    index = {}
    for book in books:
        keys = [isbn13(isbn) for isbn in book.isbns + [book.isbn]] + ['title ' + title_key(book.title)]
        keys = [key for key in keys if key]
        same = None
        for key in keys:
            for other in index.get(key, []):
                if author_score(book.author, other.author) >= SAME_AUTHOR:
                    same = other
                    break
            if same:
                break
        if same:
            _fill(same, book)
        else:
            kept.append(book)
        for key in keys:
            index.setdefault(key, []).append(same or book)
    return kept


def _fill(book, other):
    for name in ('subtitle', 'isbn', 'publisher', 'date', 'description', 'cover', 'genre', 'pages', 'language'):
        default = getattr(Book, name)
        if getattr(book, name) in (default, None):
            setattr(book, name, getattr(other, name))
