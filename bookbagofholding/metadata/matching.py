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
from bookbagofholding import fuzz

SAME_AUTHOR = 90  # author_score of two spellings of one name

COLLECTION = re.compile(r'\b(box(ed)? ?set|omnibus|sampler|bundle|complete (series|collection)|'
                        r'(books?|volumes?|vols?) \d+ ?(-|\u2013|to|through) ?\d+|'
                        r'(\d+|two|three|four|five|six|seven) ?-?books? (box(ed)? |collection|set|series))\b', re.I)

WHOLE_SERIES = re.compile(r'\b(complete|trilogy|tetralogy|quartet)\b', re.I)  # only if it's marked as a collection
MANY_AUTHORS = 3  # with more it's an anthology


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


# subtitles that say nothing about which book it is
PLAIN_SUBTITLE = re.compile(r'(a|an|the)( \w+){0,4} (novels?|thriller|mystery|story|romance|adventure|book)( \d+)?|'
                            r'(book|volume|vol|part) (\d+|one|two|three|four|five)( (of|in) .*)?|'
                            r'novel|roman|a memoir|(\w+ )?(\w+ )?edition')


# words that make it another book than the one it's about
OTHER_KIND = {'graphic', 'comic', 'comics', 'manga', 'dramatized', 'dramatised', 'coloring', 'colouring', 'companion',
              'annotated', 'annotations', 'quotes', 'screenplay', 'workbook', 'summary', 'guide', 'abridged', 'part'}

# the position is the number, without the roman ones that are often something else
ROMAN = ('', '', 'ii', 'iii', 'iv', '', 'vi', 'vii', 'viii', 'ix')
NUMBERS = ('zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten')


def edition_key(title, subtitle='', series=''):
    """ Like title_key, but without a subtitle that is only the series or the kind of book. The
        titles in our library have a . in place of a : """
    parts = [part for part in re.split(r': |\. ', title) if part.strip()] + ([subtitle] if subtitle else [])
    kept = parts[:1]
    for part in parts[1:]:
        text = normalise(part)
        plain = PLAIN_SUBTITLE.fullmatch(text) or (series and normalise(series) in text)
        if not plain or OTHER_KIND.intersection(text.split()):
            kept.append(part)
    return title_key(' '.join(kept))


def variant(title):
    """ If this is different for two titles it's another volume, or another kind of book """
    words = []
    before = ''
    for word in normalise(title).split():
        if word in ROMAN:
            word = str(ROMAN.index(word))
        elif word in NUMBERS and before in ('volume', 'vol', 'book', 'part'):
            word = str(NUMBERS.index(word))
        if word.isdigit() or word in OTHER_KIND:
            words.append(word)
        before = word
    return sorted(words)


def is_collection(book):
    """ True if it's several books in one """
    return book.collection or bool(COLLECTION.search('%s %s' % (book.title, book.subtitle)))


def check_collections(books):
    """ Hardcover marks many ordinary books as a collection, such as The Two Towers. Only believe it
        if something else says so too, which is easier to see among other books by the same author """
    marked = [book for book in books if book.collection]
    single = [book for book in books if not is_collection(book)]
    for book in marked:
        text = ' %s ' % normalise('%s %s' % (book.title, book.subtitle))
        others = [other for other in single if other.author == book.author]
        includes = {title_key(other.title) for other in others if ' %s ' % title_key(other.title) in text}
        first_in_series = book.series_num == '1' and any(  # they have the number of the first book inside
            (other.series, other.series_num) == (book.series, '1') and other.readers > book.readers
            for other in others)
        book.collection = bool(book.authors > MANY_AUTHORS or WHOLE_SERIES.search(book.title) or
                               len(includes) > 1 or first_in_series)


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
                # sources sometimes have the isbn of one volume with another
                if author_score(book.author, other.author) >= SAME_AUTHOR and variant(book.title) == variant(other.title):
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
