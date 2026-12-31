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
Opens every old page in a browser, and fails if a script on it fails or a table doesn't load.
The new pages are in test_new_pages.py.
"""

import re

import pytest
from playwright.sync_api import expect

from conftest import AUTHORS, BOOKS_PER_AUTHOR, MENU

BOOKS = AUTHORS * BOOKS_PER_AUTHOR
WANTED = AUTHORS * 3

# These pages load the table library before jQuery. The tables on them don't need it.
KNOWN_PROBLEMS = {'authors': ['jQuery is not defined']}

PAGES = ['home', 'authors', 'activeDownloads', 'config', 'metadataQueue', 'bookMatches', 'libraryUpdate',
         'libraryCleanup', 'bulkAddAuthors', 'profile', 'searchForAuthor', 'userAdmin']
HAVE_NEW_VERSION = ['home', 'search', 'searchForAuthor', 'books', 'authors', 'authorPage', 'editAuthor', 'bulkAddAuthors', 'manage',
                    'interactiveSearch', 'activeDownloads', 'history', 'blocklist', 'metadataQueue',
                    'bookMatches', 'unmatchedFiles', 'libraryUpdate', 'libraryCleanup', 'config', 'userAdmin', 'logs',
                    'profile', 'signIn', 'forgotPassword', 'resetPassword', 'setup']

# How many rows each table has in total
TABLES = {'books': BOOKS, 'audio': BOOKS, 'manage': WANTED, 'authorPage?AuthorID=author1': BOOKS_PER_AUTHOR,
          'history': 2, 'blocklist': 0, 'unmatchedFiles': 2, 'logs': None}


@pytest.fixture(scope='module', autouse=True)
def old_versions(server, context):
    """ Shows the old version of the pages that have a new one """
    choices = '.'.join(name + '-old' for name in HAVE_NEW_VERSION)
    context.add_cookies([{'name': 'bookbag_pages', 'value': choices, 'url': server}])
    yield
    context.clear_cookies(name='bookbag_pages')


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


def test_password_reset_link(server, page, context):
    """ An admin makes a link for someone, who opens it without signing in """
    page.goto(server + 'userAdmin')
    page.evaluate("$.get('admin_users', {user: '', username: 'reader', fullname: 'Reader', email: 'r@example.com', "
                  "role: 'guest', password: 'old-password'})")
    page.goto(server + 'userAdmin')
    page.select_option('#user', 'reader')
    page.click('#resetlink')
    link = page.locator('.bootbox code').inner_text()
    assert link.startswith(server + 'resetPassword?token=')

    visitor = context.browser.new_context()
    visitor.add_cookies([{'name': 'bookbag_pages', 'value': '.'.join(name + '-old' for name in HAVE_NEW_VERSION), 'url': server}])
    try:
        page = visitor.new_page()
        page.goto(server + 'forgotPassword')
        expect(page.locator('.info-box').first).to_contain_text('Ask an admin')
        page.goto(link)
        page.fill('#password', 'new-password')
        page.fill('#password2', 'new-password')
        page.click('button[type=submit]')
        page.get_by_text('Password reset successful').wait_for()
        page.fill('#username', 'reader')
        page.fill('#password', 'new-password')
        page.click('button[type=submit]')
        page.locator(MENU).first.wait_for()

        # a guest can browse, but not open the settings
        page.on('pageerror', lambda e: page.problems.append(str(e)))
        page.on('dialog', lambda d: (page.problems.append(d.message), d.dismiss()))
        page.on('response', lambda r: page.problems.append('%s %s' % (r.status, r.url)) if r.status in (401, 403, 500) else None)
        for name in ('books', 'authorPage?AuthorID=author1', 'authors', 'metadataQueue'):
            page.problems = []
            page.goto(server + name)
            page.wait_for_timeout(500)
            assert page.url == server + name
            assert problems(page, name) == []
        page.goto(server + 'config')
        assert page.url == server + 'home'
    finally:
        visitor.close()
