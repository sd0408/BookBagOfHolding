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
What every metadata source returns.
"""

from dataclasses import dataclass, field

FOUND = 'found'
NOT_FOUND = 'not found'  # the source answered, and doesn't have it
LIMITED = 'limited'  # the source is paused, or needs an admin to fix its key
FAILED = 'failed'


@dataclass
class Book:
    """ A book as a source describes it. The defaults mean the source doesn't say """
    source: str
    id: str
    title: str = ''
    subtitle: str = ''
    author: str = ''  # only the first one
    authors: int = 1  # how many there are
    isbn: str = ''
    isbns: list = field(default_factory=list)  # of all editions, if the source knows them
    publisher: str = ''
    date: str = '0000'  # yyyy, yyyy-mm or yyyy-mm-dd
    description: str = 'Not available'
    language: str = ''
    cover: str = 'images/nocover.png'
    genre: str = ''
    pages: int = 0
    rating: float = 0
    rating_count: int = 0
    readers: int = 0  # how popular it is, only to compare with other books from the same source
    link: str = ''
    series: str = ''
    series_num: str = ''
    collection: bool = False  # several books in one


@dataclass
class Result:
    """ The answer to one question. If the source failed partway there can be some books as well
        as an error, which is a message we can show to the user """
    books: list = field(default_factory=list)
    error: str = ''
    limited: bool = False
    requests: int = 0  # sent to the source, not counting answers from our cache
    state: object = None  # the State of the source, if there's an error
    source: str = ''  # set by sources.author_books, with the author's ID there
    authorid: str = ''
    saved_as: str = ''  # set by library.add_book, the BookID in our database

    @property
    def status(self):
        if self.error:
            return LIMITED if self.limited else FAILED
        return FOUND if self.books else NOT_FOUND


@dataclass
class Query:
    """ What to search for: an isbn, a title and author, or else any text """
    text: str
    title: str = ''
    author: str = ''
    isbn: str = ''


@dataclass
class State:
    """ Whether a source can be used """
    problem: str = ''  # an admin has to fix this
    paused_until: int = 0  # unix time
    outage: bool = False  # it's paused because it isn't answering, and not for a rate limit
    message: str = ''  # to show to the user, empty if the source can be used
    unset: bool = False  # the problem is that nobody has set it up

    @property
    def usable(self):
        return not self.message
