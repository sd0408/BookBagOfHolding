#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Opens the new pages from frontend/, on a computer and on a phone, and uses the switch between the old and the new ones.
"""

import os

import pytest
from playwright.sync_api import expect

from conftest import AUTHORS, ROOT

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
    page.get_by_role('button', name='Go back to the old version').click()
    page.get_by_text('Everyone sees the old version.').wait_for()
    page.goto(server + 'home')
    page.locator('#sidebar').wait_for()
    page.problems.clear()

    page.goto(server + 'pageVersions')
    page.get_by_role('button', name='Use the new version').click()
    page.get_by_text('Everyone sees the new version.').wait_for()
    page.goto(server + 'home')
    page.get_by_role('heading', name='Waiting for you').wait_for()
    assert page.problems == []


def test_scan(server, new_page):
    page = new_page
    page.goto(server + 'home')
    page.get_by_role('button', name='Scan eBooks').click()
    page.get_by_text('eBook library scan').wait_for()
    assert page.problems == []
