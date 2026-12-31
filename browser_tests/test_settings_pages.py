#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Uses the new pages of the settings: every section, providers, download apps, users, the log and the status.
"""

import os
import re

import pytest
from playwright.sync_api import expect

from test_care_pages import wide  # noqa: F401
from test_new_pages import SIZES, new_page, pytestmark  # noqa: F401

SECTIONS = {'general': 'General', 'folders': 'Library folders', 'sources': 'Book sources', 'providers': 'Search providers',
            'apps': 'Download apps', 'filters': 'Filters and quality', 'new': 'New books and authors', 'schedules': 'Schedules',
            'names': 'File names', 'calibre': 'Calibre', 'access': 'Sign-in and access', 'status': 'System status'}
PAGES = {**{'config?section=' + name: title for name, title in SECTIONS.items()},
         'userAdmin': 'Users', 'logs': 'Logs', 'maintenance': 'Maintenance', 'pageVersions': 'New pages'}
SHOTS = os.environ.get('SCREENSHOTS')  # a folder, to look at the pages


@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('name', PAGES)
def test_sections(server, new_page, name, size):  # noqa: F811
    page = new_page
    page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
    page.goto(server + name)
    title = page.get_by_role('heading', name=PAGES[name], exact=True, level=2 if size == 'computer' else 1)
    expect(title).to_be_visible()
    if size == 'computer':
        expect(page.locator('nav[aria-label="Settings sections"] [aria-current=page]')).to_have_text(PAGES[name])
    else:
        expect(page.get_by_role('link', name='Settings').first).to_be_visible()
    expect(page.locator('main .animate-pulse')).to_have_count(0)
    if SHOTS:
        page.wait_for_timeout(500)
        page.screenshot(path='%s/%s-%s.png' % (SHOTS, PAGES[name].replace(' ', ''), size), full_page=True)
    too_wide = page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
    assert too_wide <= 0, 'the page scrolls sideways'
    assert page.problems == []


def test_list_of_sections_on_a_phone(server, new_page):  # noqa: F811
    page = new_page
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(server + 'config')
    page.get_by_role('navigation', name='Settings sections').get_by_role('link', name='Filters and quality').click()
    expect(page.locator('h1')).to_have_text('Filters and quality')
    page.locator('main').get_by_role('link', name='Settings').click()
    expect(page.locator('h1')).to_have_text('Settings')
    assert page.problems == []


def test_change_a_setting(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'config')
    page.get_by_label('Find a setting').fill('lowest download')
    page.get_by_role('link', name='Lowest score to download').click()
    score = page.get_by_label('Lowest score to download')
    expect(score).to_be_focused()
    before = score.input_value()
    score.fill('101')
    bar = page.get_by_role('region', name='Changes that are not saved')
    expect(bar).to_contain_text('1 change not saved: Lowest score to download')
    bar.get_by_role('button', name='Save changes').click()
    expect(bar.get_by_role('alert')).to_contain_text('from 0 to 100')
    score.fill('77')
    bar.get_by_role('button', name='Save changes').click()
    page.get_by_text('Saved your changes.').wait_for()
    expect(bar).to_have_count(0)
    page.reload()
    expect(score).to_have_value('77')
    score.fill('5')
    bar.get_by_role('button', name='Undo').click()
    expect(score).to_have_value('77')
    score.fill(before)
    bar.get_by_role('button', name='Save changes').click()
    page.get_by_text('Saved your changes.').wait_for()
    page.problems = [p for p in page.problems if '400' not in p]
    assert page.problems == []


def test_restart_is_needed(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'config?section=general')
    page.get_by_label('Files to keep').fill('9')
    page.get_by_role('button', name='Save changes').click()
    page.get_by_text('Restart Bookbag to use what you changed: Files to keep.').wait_for()
    page.locator('main').get_by_role('link', name='Restart').click()
    expect(page.get_by_role('dialog')).to_contain_text('Restart')


def test_download_app(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'config?section=apps')
    page.get_by_role('button', name='Add an app').click()
    page.get_by_role('dialog').get_by_role('button', name='SABnzbd').click()
    app = page.get_by_role('region', name='SABnzbd')
    app.get_by_label('Host').fill('127.0.0.1')
    app.get_by_label('Port').fill('9')
    app.get_by_role('textbox', name='API key').fill('not-a-key')
    app.get_by_role('button', name='Test SABnzbd').click()
    expect(app.get_by_role('status')).to_be_visible(timeout=30000)
    page.get_by_role('button', name='Save changes').click()
    page.get_by_text('Saved your changes.').wait_for()
    page.reload()
    expect(app.get_by_role('textbox', name='API key')).to_have_value('')
    expect(app.get_by_role('textbox', name='API key')).to_have_attribute('placeholder', re.compile('Saved'))
    app.get_by_role('button', name='Remove SABnzbd').click()
    expect(app).to_have_count(0)
    page.get_by_role('button', name='Save changes').click()
    page.get_by_text('Saved your changes.').wait_for()
    assert page.problems == []


def test_providers(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'config?section=providers')
    dialog = page.get_by_role('dialog')
    address = page.locator('tbody tr', has_text='Test indexer')
    address.get_by_role('button', name='Edit Test indexer').click()
    dialog.get_by_role('button', name='Test', exact=True).click()
    expect(dialog.get_by_role('status')).to_contain_text('It works.')
    host = dialog.get_by_label('Address').input_value()
    dialog.get_by_role('button', name='Close').click()

    page.get_by_role('button', name='Add a provider').click()
    dialog.get_by_role('button', name='Torznab').click()
    dialog.get_by_label('Name').fill('Another one')
    dialog.get_by_label('Address').fill(host + '/other')
    dialog.get_by_label('Searches a day').fill('20')
    dialog.get_by_role('button', name='Save').click()
    row = page.locator('tbody tr', has_text='Another one')
    expect(row).to_contain_text('0 of 20')
    row.get_by_role('button', name='Edit Another one').click()
    dialog.get_by_role('button', name='Remove').click()
    expect(row).to_have_count(0)
    assert page.problems == []


def test_sources_and_names(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'config?section=sources')
    page.get_by_role('button', name='Ask Google Books earlier').click()
    expect(page.locator('#SOURCE_ORDER li').nth(1)).to_contain_text('2. Google Books')
    page.get_by_role('button', name='Undo').click()
    expect(page.locator('#SOURCE_ORDER li').nth(1)).to_contain_text('2. Open Library')

    page.goto(server + 'config?section=names')
    field = page.get_by_label('eBook file')
    field.fill('$Title ')
    page.get_by_role('button', name='Year').click()
    expect(field).to_have_value('$Title $PubYear')
    expect(page.locator('#EBOOK_DEST_FILE')).to_contain_text(re.compile(r'Example: The Fellowship of the Ring \d{4}\.epub'))
    page.get_by_role('button', name='Undo').click()
    assert page.problems == []


def test_users(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'userAdmin')
    dialog = page.get_by_role('dialog')
    page.get_by_role('button', name='Add a user').click()
    dialog.get_by_label('User name').fill('reader')
    dialog.get_by_role('button', name='Add', exact=True).click()
    link = dialog.get_by_label('Password link').input_value()
    assert link.startswith(server + 'resetPassword?token=')
    dialog.get_by_role('button', name='Close').last.click()
    row = page.locator('tbody tr', has_text='reader')
    expect(row).to_contain_text('Friend')
    expect(row).to_contain_text('Never')
    row.get_by_role('button', name='Edit reader').click()
    dialog.get_by_role('radio', name='Guest').check()
    dialog.get_by_role('button', name='Save').click()
    expect(row).to_contain_text('Guest')
    row.get_by_role('button', name='Edit reader').click()
    dialog.get_by_role('button', name='Delete user').click()
    dialog.get_by_role('button', name='Delete user').click()
    expect(row).to_have_count(0)
    assert page.problems == []


def test_logs(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'logs')
    messages = page.get_by_role('list', name='Messages').get_by_role('listitem')
    expect(messages.first).to_be_visible()
    page.get_by_label('Find a message').fill('nothing has these words')
    expect(page.get_by_text('No message matches this.')).to_be_visible()
    page.goto(server + 'logs')
    with page.expect_download() as download:
        page.get_by_role('link', name='Save a copy').click()
    assert re.fullmatch(r'bookbag-log-[\d-]+\.zip', download.value.suggested_filename)
    page.get_by_role('button', name='Clear').click()
    page.get_by_role('button', name='Clear the log').click()
    expect(page.get_by_role('dialog')).to_have_count(0)
    assert page.problems == []


def test_schedules(server, wide):  # noqa: F811
    page = wide
    page.goto(server + 'config?section=schedules')
    page.get_by_role('button', name='Run now: Read wish lists').click()
    page.get_by_text('Started: Read wish lists.').wait_for()
    row = page.locator('main li', has_text='Read wish lists')
    expect(row).to_contain_text('last just now')
    page.get_by_role('button', name='Pause every task').click()
    page.get_by_text('Every task is paused').wait_for()
    expect(page.locator('main li', has_text='Update the authors')).to_contain_text('Paused')
    page.get_by_role('button', name='Restart every task').click()
    expect(page.locator('main li', has_text='Update the authors')).to_contain_text('Next in')
    assert page.problems == []
