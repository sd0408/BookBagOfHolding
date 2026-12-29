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

from bookbagofholding.metadata.google import GoogleBooks
from bookbagofholding.metadata.record import Result, State

SOURCES = [GoogleBooks()]


def state():
    """ Whether any lookup can go ahead. If no source can be used, it's the state of the
        one that will be back first """
    states = [source.state() for source in SOURCES]
    for one in states:
        if one.usable:
            return State()
    paused = [one for one in states if not one.problem]
    return min(paused, key=lambda one: one.paused_until) if paused else states[0]


def _ask(question, *args):
    """ Ask each source until one of them knows. An error is only worth reporting if none did """
    failure = None
    result = Result()
    for source in SOURCES:
        result = getattr(source, question)(*args)
        if result.books:
            return result
        if result.error and not failure:
            failure = result
    return failure or result


def search(query):
    return _ask('search', query)


def author_books(authorname, refresh=False):
    return _ask('author_books', authorname, refresh)


def book(bookid):
    return _ask('book', bookid)


def description(author, title):
    return _ask('description', author, title)
