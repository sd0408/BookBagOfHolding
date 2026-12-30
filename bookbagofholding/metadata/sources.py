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
The metadata sources, in the order we ask them.
"""

from collections import Counter

import bookbagofholding
from bookbagofholding.formatter import getList
from bookbagofholding.metadata.google import GoogleBooks
from bookbagofholding.metadata.hardcover import Hardcover
from bookbagofholding.metadata.openlibrary import OpenLibrary
from bookbagofholding.metadata.record import Book, Result, State

SOURCES = [Hardcover(), OpenLibrary(), GoogleBooks()]
AUTOMATIC = 'automatic'  # ask the sources in order, in place of one that someone chose


def in_order():
    """ The sources to use, in the order from our settings """
    names = {source.name: source for source in SOURCES}
    chosen = [names[name] for name in getList(bookbagofholding.CONFIG['SOURCE_ORDER'].lower()) if name in names]
    return list(dict.fromkeys(chosen)) or SOURCES


def source_of(bookid):
    """ The source that a BookID in our database comes from """
    for source in SOURCES:
        if source.prefix and bookid.startswith(source.prefix):
            return source
    return next(source for source in SOURCES if not source.prefix)


def source_named(name):
    return next((source for source in SOURCES if source.name == name), None)


def choices():
    """ (name, label) of what people can choose from when they search by hand """
    chosen = [(source.name, source.label) for source in in_order()]
    return chosen + [(AUTOMATIC, 'Automatic')] if len(chosen) > 1 else chosen


def choice(name=''):
    """ The name to search by hand with. That's Hardcover if they didn't choose, or if their choice isn't used """
    names = [one for one, _ in choices()]
    return next((one for one in (name, Hardcover.name) if one in names), names[0])


def identifier(bookid):
    """ (name, ID) as other programs, such as Calibre, expect them """
    if bookid.isdigit():
        return 'goodreads', bookid
    source = source_of(bookid)
    return source.name, bookid[len(source.prefix):]


def main_source(bookids):
    """ Name of the source that most of these books come from, or empty string if there are none """
    counts = Counter(source_of(bookid).name for bookid in bookids)
    return counts.most_common(1)[0][0] if counts else ''


def state():
    """ Whether any lookup can go ahead. If no source can be used, it's the state of the
        one that will be back first """
    states = [source.state() for source in in_order()]
    for one in states:
        if one.usable:
            return State()
    paused = [one for one in states if not one.problem]
    return min(paused, key=lambda one: one.paused_until) if paused else states[0]


def notices():
    """ What to tell people about sources that are set up but can't be used now """
    states = [source.state() for source in in_order()]
    return [one.message for one in states if one.message and not one.unset]


def end_holds():
    """ Forget every pause and rejected key, because an admin says it's worth trying again """
    for source in SOURCES:
        source.end_hold()


def for_authors():
    """ The source that will be asked for the books of a new author """
    for source in in_order():
        if not source.state().problem:
            return source
    return in_order()[0]


def _refused(state):
    return Result(error=state.message, limited=True, state=state)


def _ask(source, question, *args):
    """ Ask one source, unless an admin has to fix it first. If it's only paused it may still
        have the answer in its cache """
    state = source.state()
    return _refused(state) if state.problem else getattr(source, question)(*args)


def _worst(failures):
    """ The failure to report when nobody had an answer. A source that isn't set up only
        matters if there's no other """
    return next((one for one in failures if not one.state or not one.state.unset), None)


def _until(good_enough, question, *args):
    """ Ask each source until the answer is good enough. Returns (all the books, the failure to report) """
    books = []
    failures = []
    answered = False
    for source in in_order():
        result = _ask(source, question, *args)
        books.extend(result.books)
        if result.error:
            failures.append(result)
        else:
            answered = True
        if result.books and good_enough(result.books):
            return books, result if result.error else None
    if answered:
        return books, _worst(failures)
    return books, _worst(failures) or (failures[0] if failures else None)


def search(query, good_enough, only=AUTOMATIC):
    """ good_enough is a function that is given a list of books, and says whether to stop looking.
        only is the name of a source, to ask that one and no other """
    if only != AUTOMATIC:
        return _ask(source_named(only), 'search', query)
    books, failure = _until(good_enough, 'search', query)
    return Result(books, error=failure.error if failure else '', limited=bool(failure) and failure.limited,
                  state=failure.state if failure else None)


def for_author(own=''):
    """ The sources to ask for the books of an author, in order. own is the source that an author in our
        library has books from. We only change from that to our first choice, if an admin has turned
        that on, and never to one that would do in place of it """
    chosen = in_order()
    if own not in [source.name for source in chosen]:
        return chosen
    return [source for source in chosen if source.name == own or
            (source is chosen[0] and bookbagofholding.CONFIG['SWITCH_SOURCE'])]


def author_books(authorname, refresh=False, own='', ids=None):
    """ All the books by an author from the first source that knows them. See for_author for own.
        ids are the IDs of the author at the sources, if we know them.
        If a source is paused we don't try the next one, because the author would be stuck with
        its list. The caller can try again later """
    failures = []
    answered = False
    for source in for_author(own):
        result = _ask(source, 'author_books', authorname, refresh, (ids or {}).get(source.name, ''))
        if result.books or (result.error and not (result.state and result.state.problem)):
            result.source = source.name
            return result
        if result.error:
            failures.append(result)
        else:
            answered = True
    failure = _worst(failures)
    if not failure and not answered and failures:
        failure = failures[0]
    return failure or Result()


def book(bookid):
    """ Only the source that the ID comes from knows it """
    return _ask(source_of(bookid), 'book', bookid)


def description(author, title, matches):
    """ matches is a function that says if a book is the one we want """
    def usable(books):
        return [one for one in books if one.description != Book.description and matches(one)]

    books, failure = _until(usable, 'description', author, title)
    books = usable(books)
    return Result(books[:1], error='' if books or not failure else failure.error)
