#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Opens the new pages from frontend/, on a computer and on a phone, and uses the switch between the old and the new ones.
"""

import os
import re

import pytest
from playwright.sync_api import expect

from conftest import AUTHORS, BOOKS_PER_AUTHOR, PASSWORD, ROOT

pytestmark = pytest.mark.skipif(not os.path.exists(os.path.join(ROOT, 'data', 'frontend', 'home.html')),
                                reason='run "npm ci && npm run build" in frontend/ first')

SIZES = {'computer': (1360, 900), 'phone': (390, 844)}


@pytest.fixture
def new_page(page):
    """ Also notices errors that the browser writes to its console """
    page.on('console', lambda m: page.problems.append(m.text) if m.type == 'error' else None)
    return page


@pytest.mark.parametrize('size', SIZES)
def test_home(server, new_page, size):
    page = new_page
    page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
    page.goto(server + 'home')
    expect(page.get_by_role('heading', name='Home')).to_be_visible()
    expect(page.locator('dl > div', has_text='Authors').locator('dd').first).to_have_text(str(AUTHORS))
    expect(page.get_by_text('Nothing is downloading.')).to_be_visible()
    too_wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    assert too_wide <= 0, 'the page scrolls sideways'
    assert page.problems == []


def test_menu_on_a_phone(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(server + 'home')
    page.get_by_role('button', name='More').click()
    page.get_by_role('dialog').get_by_role('link', name='Settings').click()
    page.wait_for_url(server + 'config')


def test_old_and_new(server, new_page):
    page = new_page
    page.goto(server + 'home')
    page.get_by_role('link', name='Use the old version of this page').click()
    page.wait_for_url(server + 'home')
    page.locator('#sidebar').wait_for()
    page.problems.clear()  # the old pages load fonts from another site, which the tests block
    page.locator('#newVersion').click()
    page.get_by_role('heading', name='Waiting for you').wait_for()
    assert page.problems == []


def test_dark(server, new_page):
    page = new_page
    page.goto(server + 'home')
    page.locator('summary[aria-label^=Account]').click()
    page.get_by_label('Look').select_option('dark')
    page.reload()
    assert page.evaluate('getComputedStyle(document.body).backgroundColor') == 'rgb(13, 22, 20)'
    page.evaluate('localStorage.clear()')


def test_an_admin_sets_a_page_back(server, new_page):
    page = new_page
    page.goto(server + 'pageVersions')
    home = page.get_by_role('listitem').filter(has=page.get_by_role('heading', name='Home'))
    home.get_by_role('button', name='Go back to the old version').click()
    home.get_by_text('Everyone sees the old version.').wait_for()
    page.goto(server + 'home')
    page.locator('#sidebar').wait_for()
    page.problems.clear()

    page.goto(server + 'pageVersions')
    home.get_by_role('button', name='Use the new version').click()
    home.get_by_text('Everyone sees the new version.').wait_for()
    page.goto(server + 'home')
    page.get_by_role('heading', name='Waiting for you').wait_for()
    assert page.problems == []


def test_scan(server, new_page):
    page = new_page
    page.goto(server + 'home')
    page.get_by_role('button', name='Scan eBooks').click()
    page.get_by_text('eBook library scan').wait_for()
    assert page.problems == []


# BOOKS ############################################################

BOOKS = AUTHORS * BOOKS_PER_AUTHOR
BOOK_PAGES = {'books?view=all': 'Books', 'book?BookID=book1-1': 'Story 1 of 1', 'manage': 'Wanted',
              'interactiveSearch?bookid=book1-2&library=eBook': 'Choose a release',
              'editBook?bookid=book1-1': 'Edit book details'}


@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('name', BOOK_PAGES)
def test_book_pages(server, new_page, name, size):
    page = new_page
    page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
    page.goto(server + name)
    expect(page.locator('h1')).to_have_text(BOOK_PAGES[name])
    page.wait_for_load_state('networkidle')
    assert page.locator('[aria-label=Loading]').count() == 0
    too_wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    assert too_wide <= 0, 'the page scrolls sideways'
    assert page.problems == []


def test_find_a_book(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'books')
    rows = page.locator('tbody tr')
    expect(rows).to_have_count(AUTHORS * 2)  # the ones in the library
    page.get_by_role('button', name='Everything').click()
    expect(rows).to_have_count(BOOKS)
    page.get_by_role('button', name='Title').click()
    expect(rows.first).to_contain_text('Story 0 of 0')
    page.get_by_label('Filter this list').fill('story 4')
    expect(rows).to_have_count(AUTHORS)

    page.get_by_role('button', name='Columns').click()
    page.get_by_role('checkbox', name='Rating').check()
    page.get_by_label('Save this view as').fill('Fourth ones')
    page.get_by_role('button', name='Save view').click()
    page.goto(server + 'books')
    expect(rows).to_have_count(AUTHORS * 2)
    page.get_by_role('button', name='Fourth ones', exact=True).click()
    expect(rows).to_have_count(AUTHORS)
    expect(page.get_by_role('columnheader', name='Rating')).to_be_visible()
    page.get_by_role('button', name='Delete the view Fourth ones').click()
    expect(page.get_by_role('button', name='Fourth ones', exact=True)).to_have_count(0)

    # a click opens the book next to the list, and the address keeps it
    rows.first.get_by_role('link').first.click()
    panel = page.get_by_role('complementary', name='Selected book')
    expect(panel.locator('h2').first).to_contain_text('Story 4 of')
    page.reload()
    expect(panel).to_be_visible()
    assert page.problems == []


def test_get_a_book(server, new_page):
    """ Skip a book, and get it again with one click """
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'book?BookID=book0-0')
    ebook = page.get_by_role('region', name='eBook')
    ebook.get_by_role('button', name='Stop looking').click()
    page.get_by_role('dialog').get_by_role('button', name='Stop looking').click()
    expect(ebook).to_contain_text('Skipped')

    page.goto(server + 'books?view=all&q=story 0 of 0')
    page.get_by_role('button', name='Get the ebook of Story 0 of 0').click()
    page.get_by_text('Searching for Story 0 of 0.').wait_for()
    page.goto(server + 'book?BookID=book0-0')
    expect(ebook).to_contain_text('sent to the download app', timeout=20000)
    assert page.problems == []


def test_choose_a_release(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'interactiveSearch?bookid=book1-0&library=eBook')
    page.get_by_role('heading', name='2 releases pass your filters').wait_for()
    page.get_by_role('heading', name='1 release does not pass').wait_for()
    row = page.locator('tr', has_text='pdf')
    row.get_by_role('button', name=re.compile('^Block')).click()
    page.get_by_role('heading', name='1 release passes your filters').wait_for()
    page.locator('tr', has_text='epub').get_by_role('button', name=re.compile('^Download')).click()
    page.get_by_role('link', name='Back to the book').click()
    expect(page.get_by_role('region', name='eBook')).to_contain_text('Downloading')
    assert page.problems == []


def test_wanted(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'manage?library=AudioBook')
    page.get_by_label('Filter wanted books').fill('Number2')
    rows = page.locator('tbody tr')
    expect(rows).to_have_count(3)
    page.get_by_label('Select every book that is shown').check()
    page.get_by_role('toolbar').get_by_role('button', name='Stop looking').click()
    page.get_by_text('No wanted books match.').wait_for()
    page.get_by_role('button', name=re.compile('^Both')).click()
    expect(rows).to_have_count(3)
    page.goto(server + 'manage?whichStatus=Skipped&library=AudioBook')
    page.get_by_role('button', name='Remove the filter Audiobook: Skipped').wait_for()
    assert page.problems == []


def test_edit_and_remove_a_book(server, new_page):
    page = new_page
    page.goto(server + 'editBook?bookid=book2-3')
    page.get_by_label('Title', exact=True).fill('Another title')
    page.get_by_role('combobox', name='Author').fill('Nobody')
    page.get_by_role('button', name='Save').click()
    page.get_by_text('does not have this author yet').wait_for()
    page.get_by_role('combobox', name='Author').fill('Author Number2')
    page.get_by_label('Series').fill('Stories')
    page.get_by_label('Number').fill('3')
    page.get_by_role('button', name='Save').click()
    page.wait_for_url(server + 'book?BookID=book2-3')
    page.get_by_text('Book 3 of Stories').wait_for()
    page.problems.clear()  # the browser reports the answer 400 for the wrong author

    page.get_by_role('button', name='Remove').click()
    page.get_by_role('dialog').get_by_role('button', name='Remove', exact=True).click()
    expect(page.get_by_role('region', name='eBook')).to_contain_text('Ignored')
    assert page.problems == []


# AUTHORS ##########################################################

AUTHOR_PAGES = {'authors': 'Authors', 'authors?show=portraits&view=all': 'Authors',
                'authorPage?AuthorID=author1': 'Author Number1', 'authorPage?AuthorID=author1&view=series': 'Author Number1',
                'editAuthor?authorid=author1': 'Edit author details', 'bulkAddAuthors': 'Add books and authors',
                'bulkAddAuthors?tab=list': 'Add books and authors', 'bulkAddAuthors?tab=csv': 'Add books and authors'}


@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('name', AUTHOR_PAGES)
def test_author_pages(server, new_page, name, size):
    page = new_page
    page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
    page.goto(server + name)
    expect(page.locator('h1')).to_have_text(AUTHOR_PAGES[name])
    page.wait_for_load_state('networkidle')
    assert page.locator('[aria-label=Loading]').count() == 0
    too_wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    assert too_wide <= 0, 'the page scrolls sideways'
    assert page.problems == []


def test_pause_an_author(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'authors')
    rows = page.locator('tbody tr')
    expect(rows).to_have_count(AUTHORS)
    page.get_by_label('More for Author Number2').click()
    page.get_by_role('button', name='Pause', exact=True).click()
    expect(rows).to_have_count(AUTHORS - 1)
    page.get_by_role('button', name=re.compile('^Paused')).click()
    page.get_by_label('Select Author Number2').check()
    page.get_by_role('toolbar').get_by_role('button', name='Follow').click()
    page.get_by_text('There are no authors here.').wait_for()
    assert page.problems == []


def test_mark_a_few_books_as_read(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'books')
    for title in ('Story 3 of 0', 'Story 1 of 0'):
        page.get_by_label('Select %s' % title).check()
    page.get_by_role('toolbar').get_by_role('button', name='My reading').click()
    page.get_by_role('dialog').get_by_role('button', name='Read You read them already.').click()
    page.get_by_text('Marked 2 books as read.').wait_for()
    page.goto(server + 'readingList?show=read')
    for title in ('Story 3 of 0', 'Story 1 of 0'):
        page.get_by_text(title).first.wait_for()
    assert page.problems == []


def test_get_the_books_of_an_author(server, new_page):
    """ First by ticking them, on a phone, and then everything that is missing """
    page = new_page
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(server + 'authorPage?AuthorID=author1&view=wanted&tick=1')
    page.get_by_label('Select Story 2 of 1').check()
    page.get_by_role('toolbar').get_by_role('button', name='Stop looking').click()
    page.get_by_role('dialog').get_by_role('button', name='Stop looking').click()
    page.get_by_role('button', name=re.compile(r'^Skipped ?1$')).click()
    page.get_by_role('link', name=re.compile('Story 2 of 1')).wait_for()

    page.get_by_role('button', name='Get books').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_label('Start searching now').uncheck()
    dialog.get_by_role('button', name=re.compile(r'^Get \d audiobooks$')).click()
    page.get_by_text(re.compile(r'Added \d books to Wanted.')).wait_for()
    page.get_by_role('button', name='Get books').click()
    page.get_by_role('dialog').get_by_text('Only books released from now on').click()
    page.get_by_role('dialog').get_by_role('button', name='Save').click()
    page.get_by_text('Bookbag gets new audiobooks.').wait_for()
    assert page.problems == []


def test_series(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    for book, number in (('book1-3', '2'), ('book1-1', '1')):
        page.goto(server + 'editBook?bookid=' + book)
        page.get_by_label('Series').fill('Tales')
        page.get_by_label('Number').fill(number)
        page.get_by_role('button', name='Save').click()
        page.wait_for_url(server + 'book?BookID=' + book)
    page.get_by_role('link', name='Tales').click()
    expect(page.locator('h1')).to_have_text('Tales')
    expect(page.locator('tbody tr').first).to_contain_text('Story 1 of 1')
    page.goto(server + 'authorPage?AuthorID=author1')
    page.get_by_role('button', name=re.compile(r'^Series ?1$')).click()
    page.get_by_role('region', name='Tales').get_by_text('Story 3 of 1').wait_for()
    assert page.problems == []


def test_add_authors(server, new_page):
    """ The tests can't reach the book sources, so the books of a new author have to wait """
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'bulkAddAuthors')
    page.get_by_label('Name of the author').fill('Gene Wolfe')
    page.get_by_role('button', name='Search').click()
    page.get_by_role('main').get_by_role('alert').wait_for(timeout=60000)
    page.problems.clear()  # the answer 502, because no source could be reached

    page.goto(server + 'bulkAddAuthors?tab=csv')
    page.locator('input[type=file]').set_input_files({
        'name': 'books.csv', 'mimeType': 'text/csv',
        'buffer': b'Title,Author\nStory 1 of 0,Author Number0\nThe Knight,Gene Wolfe\nUntitled,\n'})
    page.get_by_text('Will be looked up').wait_for()
    page.get_by_role('button', name='Import 1 book').click()
    page.get_by_text('1 book must be looked up first.').wait_for()

    page.goto(server + 'bulkAddAuthors?tab=list')
    page.get_by_label('Author names, one on each line').fill('Author Number0\nGene Wolfe\n')
    assert page.get_by_label('Only add the authors').is_checked()
    page.get_by_role('button', name='Add 2 authors').click()
    page.get_by_text('Already there').wait_for()
    stop = page.get_by_role('button', name='Stop')
    if stop.count():
        stop.click()
    page.get_by_role('button', name='Add another list').wait_for(timeout=60000)
    assert page.problems == []


def test_edit_and_remove_an_author(server, new_page):
    page = new_page
    page.goto(server + 'editAuthor?authorid=author0')
    page.get_by_label('Name').fill('Someone Else')
    page.get_by_label('Born').fill('1931-05-07')
    page.get_by_label('New eBooks by this author').select_option('Get them')
    page.get_by_role('button', name='Save').click()
    page.wait_for_url(server + 'authorPage?AuthorID=author0')
    page.get_by_text('Born May 7, 1931').wait_for()
    page.get_by_text('Bookbag gets new eBooks.').wait_for()

    page.get_by_label('More', exact=True).click()
    page.get_by_role('button', name='Remove').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_text('Delete the files too').click()
    expect(dialog.get_by_role('button', name='Remove and delete files')).to_be_disabled()
    dialog.get_by_label('Type "Someone Else" to delete the files').fill('Someone Else')
    dialog.get_by_role('button', name='Remove and delete files').click()
    page.wait_for_url(server + 'authors')
    expect(page.get_by_text('Author Number1').first).to_be_visible()
    expect(page.get_by_text('Someone Else')).to_have_count(0)
    assert page.problems == []


# SEARCH AND REQUESTS ##############################################

SEARCH_PAGES = {'searchForAuthor': 'Add books and authors', 'search?name=Story 1': 'Search', 'bookRequests': 'Activity',
                'readingList': 'Reading list'}
FOUND = [{'id': 'hc:1', 'known': False, 'title': 'Sabriel', 'subtitle': '', 'author': 'Garth Nix', 'authorId': '',
          'released': '1995', 'cover': '', 'states': {}},
         {'id': 'book1-1', 'known': True, 'title': 'Story 1 of 1', 'subtitle': '', 'author': 'Author Number1',
          'authorId': 'author1', 'released': '2020', 'cover': '', 'states': {'ebook': 'have', 'audiobook': 'skipped'}}]


@pytest.fixture
def sources(context):
    """ The tests can't reach the book sources, so this is what they find """
    address = re.compile('/dataFindBooks')
    context.route(address, lambda route: route.fulfill(json={'books': FOUND}))
    yield
    context.unroute(address)


@pytest.fixture(scope='module')
def friend(server, context):
    """ A browser where a friend is signed in """
    answer = context.request.post(server + 'admin_users', form={
        'user': '', 'username': 'jane', 'fullname': 'Jane', 'email': 'jane@example.com', 'role': 'friend',
        'password': PASSWORD, 'password2': PASSWORD})
    assert answer.ok
    other = context.browser.new_context()
    other.set_default_timeout(10000)
    other.route(lambda url: not url.startswith(server), lambda route: route.abort())
    other.route(re.compile('/dataFindBooks'), lambda route: route.fulfill(json={'books': FOUND}))
    page = other.new_page()
    page.goto(server + 'home')
    page.get_by_label('User name').fill('jane')
    page.get_by_label('Password', exact=True).fill(PASSWORD)
    page.get_by_role('button', name='Sign in').click()
    page.get_by_role('heading', name='What would you like to read?').wait_for()
    page.problems = []
    page.on('pageerror', lambda e: page.problems.append(str(e)))
    page.on('console', lambda m: page.problems.append(m.text) if m.type == 'error' else None)
    yield page
    other.close()


@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('name', SEARCH_PAGES)
def test_search_pages(server, new_page, sources, name, size):
    page = new_page
    page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
    page.goto(server + name)
    expect(page.locator('h1')).to_have_text(SEARCH_PAGES[name])
    page.wait_for_load_state('networkidle')
    too_wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    assert too_wide <= 0, 'the page scrolls sideways'
    assert page.problems == []


def test_search_box(server, new_page, sources):
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'home')
    box = page.get_by_role('searchbox', name='Find a book or an author')
    box.fill('number2')
    found = page.get_by_role('region', name='Found')
    found.get_by_text(re.compile(r'Author, \d+ books?')).wait_for()
    box.press('ArrowDown')
    expect(found.get_by_role('link', name=re.compile('^Author Number2'))).to_be_focused()
    page.keyboard.press('Escape')
    expect(found).to_have_count(0)
    box.fill('sabriel')
    page.get_by_text('Nothing in the library matches.').wait_for()
    box.press('Enter')
    page.wait_for_url(server + 'search?name=sabriel')
    page.get_by_role('button', name='Get Sabriel').click()
    page.get_by_role('dialog').get_by_text('Let me choose the release').wait_for()
    page.get_by_role('dialog').get_by_role('button', name='Cancel').click()
    page.get_by_role('button', name='Follow Garth Nix').click()
    page.get_by_role('dialog', name='Add Garth Nix').wait_for()
    assert page.problems == []


def test_nothing_found(server, new_page, context):
    page = new_page
    page.route(re.compile('/dataFindBooks'), lambda route: route.fulfill(json={'books': []}))
    page.goto(server + 'search?name=xyz')
    page.get_by_text('No book source knows “xyz”').wait_for()
    page.get_by_role('button', name=re.compile('^Search Google Books$')).click()
    page.wait_for_url(re.compile('source=google'))
    assert page.problems == []


def test_a_friend_asks_for_books(server, friend, new_page):
    """ One that is in the library and one that isn't, and the admin stops the last one """
    page = friend
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(server + 'search?name=sabriel')
    page.get_by_role('button', name='Request Sabriel').click()
    page.get_by_role('dialog').get_by_role('button', name='Request', exact=True).click()
    page.get_by_text(re.compile('Sabriel is not there yet')).wait_for(timeout=30000)
    page.get_by_role('link', name='My requests').first.click()
    page.wait_for_url(server + 'bookRequests')
    row = page.locator('li', has_text='Sabriel')
    row.get_by_text(re.compile('Being looked up|Not found at')).wait_for()

    admin = new_page
    admin.set_viewport_size({'width': 1360, 'height': 900})
    admin.goto(server + 'bookRequests')
    admin.locator('li', has_text='Sabriel').get_by_text('asked by jane').wait_for()
    admin.get_by_role('button', name='Stop Sabriel').click()
    admin.locator('li', has_text='Sabriel').get_by_text('Stopped', exact=True).wait_for()
    page.reload()
    row.get_by_text('Stopped', exact=True).wait_for()
    page.goto(server + 'home')
    page.get_by_role('heading', name='My requests').wait_for()
    assert page.problems == [] and admin.problems == []


def test_reading_list(server, friend):
    page = friend
    page.goto(server + 'book?BookID=book1-1')
    page.get_by_role('button', name='Add to reading list').click()
    page.get_by_role('button', name='On your reading list').wait_for()
    page.goto(server + 'readingList')
    page.get_by_role('button', name='Mark as read: Story 1 of 1').click()
    page.get_by_text('Your reading list is empty.').wait_for()
    page.get_by_role('button', name=re.compile('^Read ?1$')).click()
    page.get_by_role('button', name='Read again: Story 1 of 1').wait_for()
    assert page.problems == []


# ACTIVITY #########################################################

ACTIVITY_PAGES = ('activeDownloads', 'bookSearches', 'history', 'blocklist')


@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('name', ACTIVITY_PAGES)
def test_activity_pages(server, new_page, name, size):
    page = new_page
    page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
    page.goto(server + name)
    expect(page.locator('h1')).to_have_text('Activity')
    tabs = page.get_by_role('navigation', name='Activity')
    expect(tabs.get_by_role('link')).to_have_count(5)
    expect(tabs.locator('[aria-current]')).to_be_in_viewport(ratio=0.9)
    expect(page.locator('[aria-label=Loading]')).to_have_count(0)
    too_wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    assert too_wide <= 0, 'the page scrolls sideways'
    assert page.problems == []


def test_try_another_release(server, new_page):
    """ From a failed download to another one that runs, which is then cancelled """
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'history?result=failed')
    page.get_by_role('button', name='Details of Story 4 of 1').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_text('The files did not unpack').wait_for()
    dialog.get_by_role('button', name='Try another release').click()
    page.get_by_text('Looking for another release of Story 4 of 1.').wait_for()

    tabs = page.get_by_role('navigation', name='Activity')
    tabs.get_by_role('link', name='Blocked').click()
    row = page.locator('tr', has_text='An older release')
    row.get_by_text('Only the eBook of').wait_for()
    row.get_by_role('button', name='Allow An older release again').click()
    expect(row).to_have_count(0)

    tabs.get_by_role('link', name='Downloading').click()
    row = page.locator('tr', has_text='Story 4 of 1')
    expect(row).to_contain_text('Blackhole folder', timeout=30000)
    row.get_by_role('button', name='Cancel').click()
    dialog.get_by_text('Stop looking for the book').click()
    dialog.get_by_role('button', name='Cancel download').click()
    expect(row).to_have_count(0)
    page.goto(server + 'book?BookID=book1-4')
    expect(page.get_by_role('region', name='eBook')).to_contain_text('Skipped')
    assert page.problems == []


def test_the_wrong_book_and_clear(server, new_page):
    page = new_page
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(server + 'history')
    page.get_by_role('button', name='Details of Story 1 of 2').click()
    page.get_by_role('dialog').get_by_role('button', name='This is the wrong book').click()
    page.get_by_text('Looking for another release of Story 1 of 2.').wait_for()
    page.goto(server + 'book?BookID=book2-1')
    expect(page.get_by_role('region', name='eBook')).to_contain_text(re.compile('Wanted|Downloading'))
    page.goto(server + 'history?result=failed')
    page.get_by_role('button', name='Clear history').click()
    page.get_by_role('dialog').get_by_role('button', name='Clear history').click()
    page.get_by_text('No download matches.').wait_for()
    assert page.problems == []


def test_searches(server, new_page):
    """ From the limits to a book that someone searches for by hand """
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'manage')
    page.get_by_role('button', name='Search for all now').click()
    page.get_by_role('link', name='See the searches').last.click()
    expect(page.locator('h1')).to_have_text('Activity')
    page.get_by_text('Test indexer', exact=True).wait_for()
    page.get_by_text('This indexer does not say what its limit is').wait_for()

    page.get_by_role('button', name='Pause').click()
    page.get_by_text('The searches are paused.').wait_for()
    page.get_by_role('button', name='Change pace and limits').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_label('Shortest wait in days').fill('40')
    dialog.get_by_role('button', name='Save').click()
    dialog.get_by_text('The shortest wait can not be longer').wait_for()
    page.problems.clear()  # the browser mentions the refusal
    dialog.get_by_label('Shortest wait in days').fill('10')
    dialog.get_by_label('Requests a day', exact=True).fill('5000')
    dialog.get_by_role('button', name='Save').click()
    page.get_by_text('of 5,000 requests').wait_for()
    page.get_by_role('button', name='Continue').click()
    page.get_by_text('The searches continue.').wait_for()
    page.get_by_role('button', name='Stop with books that were not found').click()
    dialog.get_by_text('These wanted books were searched for before').wait_for()
    dialog.get_by_role('button', name='Cancel').click()
    for name in ('Waiting', 'Not being searched for', 'Searched'):
        page.get_by_role('button', name=re.compile('^' + name)).click()
        expect(page.locator('[aria-label=Loading]')).to_have_count(0)
    assert page.problems == []


def test_lookups(server, new_page, friend):
    """ Everyone can look, and only an admin can change something """
    page = new_page
    page.set_viewport_size({'width': 1360, 'height': 900})
    page.goto(server + 'metadataQueue?show=all')
    page.locator('tbody tr', has_text='Sabriel').first.wait_for()
    row = page.locator('tbody tr', has_text='Sabriel').first
    if row.get_by_role('button', name='Cancel').count():
        row.get_by_role('button', name='Cancel').click()
        row.get_by_text('Cancelled').wait_for()
    row.get_by_role('button', name='Try again').click()
    page.get_by_text('Bookbag tries it again.').wait_for()

    friend.set_viewport_size({'width': 1360, 'height': 900})
    friend.goto(server + 'home')
    friend.get_by_role('link', name='Metadata queue').click()
    expect(friend.locator('h1')).to_have_text('Metadata queue')
    expect(friend.locator('[aria-label=Loading]')).to_have_count(0)
    friend.get_by_label('Show', exact=True).select_option('all')
    friend.get_by_text('Sabriel').first.wait_for()
    expect(friend.get_by_role('button', name=re.compile('Try again|Cancel'))).to_have_count(0)
    assert page.problems == [] and friend.problems == []
