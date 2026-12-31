#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Uses the new pages of Review and Maintenance. The order matters: each test changes the library, and the last one
restarts the application.
"""

import re

import pytest
from playwright.sync_api import expect

from test_new_pages import SIZES, new_page, pytestmark  # noqa: F401

# Maintenance is a part of the settings, so test_settings_pages.py has it
NAMES = {'bookMatches': 'Review', 'unmatchedFiles': 'Review', 'libraryUpdate': 'Library update',
         'libraryCleanup': 'Library cleanup'}


@pytest.fixture
def wide(new_page):  # noqa: F811
    new_page.set_viewport_size({'width': 1360, 'height': 900})
    return new_page


@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('name', NAMES)
def test_pages(server, new_page, name, size):  # noqa: F811
    page = new_page
    page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
    page.goto(server + name)
    expect(page.locator('h1')).to_have_text(NAMES[name])
    expect(page.locator('[aria-label=Loading]')).to_have_count(0)
    too_wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    assert too_wide <= 0, 'the page scrolls sideways'
    assert page.problems == []


def test_possible_duplicates(server, wide):
    """ With the buttons and the keys, and back again """
    page = wide
    page.goto(server + 'bookMatches')
    questions = page.get_by_role('list', name='Questions').get_by_role('button')
    expect(questions).to_have_count(2)
    page.get_by_role('button', name='Decide later').click()
    expect(questions.nth(1)).to_have_attribute('aria-current', 'true')
    page.keyboard.press('d')
    page.get_by_text('Saved. Bookbag adds Story 4 of 2. A Novel as a book of its own').wait_for()
    expect(questions).to_have_count(1)
    page.get_by_role('button', name='Undo').click()
    expect(questions).to_have_count(2)
    page.get_by_text('Story 4 of 2. A Novel').first.wait_for()
    page.get_by_role('button', name='Same book').click()
    page.get_by_text('Saved. Story 4 of 2. A Novel is the book that you have.').wait_for()
    expect(questions).to_have_count(1)
    page.reload()
    expect(questions).to_have_count(1)
    assert page.problems == []


def test_files_without_a_book(server, wide):
    page = wide
    page.goto(server + 'unmatchedFiles')
    row = page.locator('tbody tr', has_text='zz9.epub')
    row.get_by_role('button', name='More for zz9.epub').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_role('button', name='Ignore this file').click()
    expect(row).to_have_count(0)
    page.get_by_label('Show', exact=True).select_option('ignored')
    row.get_by_role('button', name='Stop ignoring').click()
    expect(row).to_have_count(0)

    page.goto(server + 'unmatchedFiles')
    page.get_by_role('button', name='Choose the book for Stry 2 of 1.epub').click()
    dialog.get_by_label('Search your library').fill('Story 2 of 1')
    dialog.get_by_role('radio', name='Story 2 of 1').check()
    dialog.get_by_role('button', name='Use this book').click()
    page.get_by_text('Saved. This file is Story 2 of 1.').wait_for()
    expect(page.locator('tbody tr')).to_have_count(1)
    page.goto(server + 'book?BookID=book1-2')
    expect(page.get_by_role('region', name='eBook')).to_contain_text('In library')
    assert page.problems == []


def test_ignore_a_few_files(server, wide):
    page = wide
    page.goto(server + 'unmatchedFiles')
    page.get_by_label('Select zz9.epub').check()
    page.get_by_role('toolbar').get_by_role('button', name='Ignore').click()
    page.get_by_text('Bookbag ignores this file from now on.').wait_for()
    expect(page.get_by_role('toolbar')).to_have_count(0)
    page.goto(server + 'unmatchedFiles?show=ignored')
    page.get_by_label('Select every file that is shown').check()
    page.get_by_role('toolbar').get_by_role('button', name='Stop ignoring').click()
    page.get_by_text('No file matches.').wait_for()
    assert page.problems == []


def test_a_wrong_address(server, wide):
    page = wide
    page.goto(server + 'nonsense')
    page.get_by_role('heading', name='There is nothing here').wait_for()
    page.get_by_role('link', name='Go to Home').click()
    page.get_by_role('heading', name='Home', exact=True).wait_for()


def test_library_cleanup(server, wide):
    page = wide
    page.goto(server + 'libraryCleanup')
    page.get_by_role('button', name='Check my folders').click()
    page.get_by_text(re.compile('Checked (just now|.* ago)')).wait_for()
    row = page.locator('tbody tr', has_text='Story 2 of 0')
    row.get_by_role('button', name='Keep').click()
    expect(row.get_by_role('button', name='Keep')).to_have_text('Kept')
    delete = page.get_by_role('button', name=re.compile(r'^Delete \d+ books?$'))
    text = delete.inner_text()
    delete.click()
    page.get_by_role('dialog').get_by_role('button', name='Delete books').click()
    expect(page.locator('tbody tr', has_text='Story 4 of 0')).to_have_count(0)
    page.get_by_role('button', name='Undo the cleanup').click()
    page.get_by_role('dialog').get_by_role('button', name='Put', exact=False).click()
    expect(page.locator('tbody tr', has_text='Story 4 of 0')).to_have_count(1)
    expect(delete).to_have_text(text)
    assert page.problems == []


def test_scan_and_export(server, wide):
    page = wide
    page.goto(server + 'maintenance')
    page.get_by_role('button', name='Scan the eBook folder').click()
    page.get_by_text(re.compile(r'^Finished .* It found \d+ new files?\.$')).wait_for(timeout=30000)
    page.get_by_role('button', name='Export a CSV file').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_label(re.compile('^Wanted')).check()
    with page.expect_download() as download:
        dialog.get_by_role('link', name='Download the list').click()
    with open(download.value.path(), encoding='utf-8') as file:
        assert 'Story 2 of 2' in file.read()
    assert page.problems == []


def test_restart(server, wide):
    page = wide
    page.goto(server + 'maintenance')
    page.get_by_role('button', name='Restart or shut down').click()
    page.get_by_role('dialog').get_by_role('button', name='Restart', exact=True).click()
    page.get_by_role('dialog', name='Bookbag is restarting').wait_for()
    page.get_by_role('dialog').wait_for(state='detached', timeout=60000)
    page.get_by_role('button', name='Scan the eBook folder').wait_for()
