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
Where Bookbag gets its information about books and authors.

- record.py   the Book and Result that every source returns
- google.py   the Google Books source
- sources.py  the list of sources, and which of them can be used at the moment
- search.py   ranks what the sources find for a search
- library.py  saves books from a source in the database

Nothing outside this package should know how a source works, or call one directly.
"""

# DateAdded for authors whose books we've never managed to load. It's the date of the
# last complete load, so an old date keeps the author at the front of the update queue
NEVER_LOADED = '1970-01-01'
