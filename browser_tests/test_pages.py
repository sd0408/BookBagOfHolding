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
Opens every page in a browser, and fails if a script on it fails or a table doesn't load.
"""

import re

import pytest
from playwright.sync_api import expect

from conftest import AUTHORS, BOOKS_PER_AUTHOR

BOOKS = AUTHORS * BOOKS_PER_AUTHOR
WANTED = AUTHORS * 3

# These pages load the table library before jQuery. The tables on them don't need it.
KNOWN_PROBLEMS = {'authors': ['jQuery is not defined']}

PAGES = ['home', 'authors', 'activeDownloads', 'config', 'metadataQueue', 'bookMatches', 'libraryUpdate',
         'libraryCleanup', 'bulkAddAuthors', 'profile', 'searchForAuthor', 'userAdmin']

# How many rows each table has in total
TABLES = {'books': BOOKS, 'audio': BOOKS, 'manage': WANTED, 'authorPage?AuthorID=author1': BOOKS_PER_AUTHOR,
          'history': 0, 'blocklist': 0, 'unmatchedFiles': 0, 'logs': None}


def problems(page, name):
    known = KNOWN_PROBLEMS.get(name, [])
    return [p for p in page.problems if not any(k in p for k in known)]


@pytest.mark.parametrize('name', PAGES)
def test_page(server, page, name):
    response = page.goto(server + name)
    page.wait_for_timeout(500)  # for the scripts that run after the page has loaded
    assert response.status == 200
    assert page.locator('#sidebar').count() == 1, 'this is not a page of the application'
    assert problems(page, name) == []


@pytest.mark.parametrize('name', TABLES)
def test_table(server, page, name):
    page.goto(server + name)
    info = page.locator('.dataTables_info')
    total = TABLES[name]
    expect(info).to_have_text(re.compile(r' of [1-9]' if total is None else r' of %s ' % total))
    assert problems(page, name) == []


def test_search_and_sort(server, page):
    page.goto(server + 'books')
    rows = page.locator('#book_table tbody tr')
    page.wait_for_function("document.querySelectorAll('#book_table tbody tr').length > 1")
    page.fill('.dataTables_filter input', 'Story 4')
    page.wait_for_function("total => document.querySelectorAll('#book_table tbody tr').length === total", arg=AUTHORS)

    title = page.locator('#book_table thead th', has_text='Title')
    first = []
    for _ in range(2):
        with page.expect_response(lambda r: 'getBooks' in r.url):
            title.click()
        page.wait_for_timeout(300)
        first.append(rows.first.inner_text())
    assert 'Story 4 of 0' in first[0]
    assert 'Story 4 of 2' in first[1]
    assert problems(page, 'books') == []
