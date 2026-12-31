#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Uses the new pages for getting in: the first setup, signing in, password links, asking for an account, and the profile.
"""

import os
import re

import pytest
from playwright.sync_api import expect, sync_playwright

from conftest import PASSWORD
from test_new_pages import SIZES, pytestmark  # noqa: F401

SHOTS = os.environ.get('SCREENSHOTS')  # a folder, to look at the pages
NEW = 'a-new-password'
OUTSIDE = {'signIn': 'Bookbag of Holding', 'forgotPassword': 'Forgot your password?', 'askAccess': 'Ask for an account'}


def labelled(name):
    """ A label also has the hint below its input """
    return re.compile('^%s(At least|$)' % name)


def check(page, name):
    """ In both sizes. The page must not scroll sideways """
    for size in reversed(SIZES):
        page.set_viewport_size(dict(zip(('width', 'height'), SIZES[size])))
        page.wait_for_timeout(300)
        if SHOTS:
            page.screenshot(path='%s/%s-%s.png' % (SHOTS, name, size), full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth') <= 0, size
    assert page.problems == []


@pytest.fixture(scope='module')
def browser(server):
    """ Makes a browser where nobody is signed in """
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(executable_path=os.environ.get('BROWSER_PATH'))

        def visitor():
            context = chromium.new_context()
            context.set_default_timeout(10000)
            context.route(lambda url: not url.startswith(server), lambda route: route.abort())
            page = context.new_page()
            page.problems = []
            page.on('pageerror', lambda e: page.problems.append(str(e)))
            # the browser also reports every refusal, such as for a wrong password
            page.on('console', lambda m: page.problems.append(m.text) if m.type == 'error' and
                    'status of 400' not in m.text else None)
            return page
        yield visitor
        chromium.close()


@pytest.fixture(scope='module')
def owner(server, browser):
    """ Does the first setup, which only works once """
    page = browser()
    heading, following = page.get_by_role('heading', level=1), page.get_by_role('button', name='Continue')
    page.goto(server + 'books')
    page.wait_for_url(server + 'setup')
    expect(heading).to_have_text('Make your admin account')
    check(page, 'setup1')
    page.get_by_label('User name').fill('owner')
    page.get_by_label(labelled('Password')).fill(PASSWORD)
    page.get_by_label('Password again', exact=True).fill('something-else')
    following.click()
    expect(page.locator('main').get_by_role('alert')).to_have_text('The two passwords are different.')
    page.get_by_label('Password again', exact=True).fill(PASSWORD)
    following.click()

    expect(heading).to_have_text('Connect Hardcover')
    following.click()
    expect(page.locator('main').get_by_role('alert')).to_contain_text('Paste your token first')
    page.get_by_label('Token', exact=True).fill('not-a-real-token')
    page.get_by_role('button', name='Test').click()
    page.get_by_text('Hardcover is not answering').wait_for()
    check(page, 'setup2')
    following.click()

    expect(heading).to_have_text('Where are your books?')
    page.get_by_text('Found, 2 eBook files.').wait_for()
    downloads = page.get_by_label('Finished downloads')
    downloads.fill('/not/there')
    page.get_by_text('Bookbag can not find this folder.').wait_for()
    check(page, 'setup3')
    following.click()
    expect(page.locator('main').get_by_role('alert')).to_contain_text('can not find /not/there')
    downloads.fill('')
    following.click()

    expect(heading).to_have_text('How do you download?')
    expect(page.locator('main')).to_contain_text('Test indexer')
    page.get_by_role('button', name='Choose a download app').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_role('button', name='SABnzbd').click()
    dialog.get_by_label('Host').fill('sab.example')
    dialog.get_by_role('button', name='Save').click()
    expect(page.locator('main')).to_contain_text('SABnzbd')
    check(page, 'setup4')
    page.get_by_role('button', name='Back').click()
    expect(heading).to_have_text('Where are your books?')
    page.go_back()
    expect(heading).to_have_text('How do you download?')
    following.click()

    expect(heading).to_have_text('Bookbag is ready')
    page.get_by_text('Your folders are being scanned').wait_for()
    check(page, 'setup5')
    page.get_by_role('link', name='Go to Home').click()
    page.get_by_role('heading', name='Home').wait_for()
    return page


def test_setup_happens_once(server, browser, owner):
    page = browser()
    page.goto(server + 'setup')
    page.wait_for_url(server + 'signIn')
    owner.goto(server + 'setup')
    expect(owner.get_by_role('heading', level=1)).to_have_text('Connect Hardcover')


@pytest.mark.parametrize('name', OUTSIDE)
def test_pages_without_signing_in(server, browser, owner, name):
    page = browser()
    page.goto(server + name)
    expect(page.get_by_role('heading', level=1)).to_have_text(OUTSIDE[name])
    page.wait_for_load_state('networkidle')
    check(page, name)


def test_sign_in(server, browser, owner):
    page = browser()
    page.goto(server + 'books?view=wanted')
    page.wait_for_url(re.compile('signIn'))
    page.get_by_label('User name').fill('owner')
    page.get_by_label(labelled('Password')).fill('wrong-password')
    page.keyboard.press('Enter')
    expect(page.locator('main').get_by_role('alert')).to_have_text('The user name or password is not right.')
    check(page, 'signInWrong')
    page.get_by_label(labelled('Password')).fill(PASSWORD)
    page.get_by_label('Stay signed in').check()
    page.get_by_role('button', name='Sign in').click()
    page.wait_for_url(server + 'books?view=wanted')
    page.get_by_role('heading', name='Books', exact=True).first.wait_for()
    cookie, = (c for c in page.context.cookies() if c['name'] == 'll_uid')
    assert cookie['expires'] > 0 and cookie['httpOnly']
    page.locator('summary[aria-label^=Account]').click()
    page.get_by_role('link', name='Sign out').click()
    page.wait_for_url(server + 'signIn')
    page.get_by_role('link', name='Use the old version of this page').click()
    page.locator('#newVersion').click()
    page.get_by_label('Stay signed in').wait_for()


def test_a_new_friend(server, browser, owner):
    """ Asks for an account, gets a link, and changes the profile """
    page = browser()
    page.goto(server + 'signIn')
    page.get_by_role('link', name='Ask for an account').click()
    page.get_by_label('Full name').fill('Jo Doe')
    page.get_by_label('User name you would like').fill('jo')
    page.get_by_label('Email').fill('jo@example.com')
    page.get_by_label('Message').fill('Hello')
    page.get_by_role('button', name='Send').click()
    page.get_by_text('An admin sees your question now').wait_for()

    owner.goto(server + 'home')
    owner.get_by_text('Someone can not sign in').wait_for()
    owner.get_by_role('link', name='Open users').click()
    owner.get_by_text('asks for an account with the user name jo').wait_for()
    check(owner, 'userAdmin')
    owner.get_by_role('button', name='Add jo').click()
    dialog = owner.get_by_role('dialog')
    expect(dialog.get_by_label('Email')).to_have_value('jo@example.com')
    dialog.get_by_role('button', name='Add', exact=True).click()
    link = dialog.get_by_label('Password link').input_value()
    dialog.get_by_role('button', name='Close').last.click()
    expect(owner.get_by_text('asks for an account')).to_have_count(0)

    page.goto(link)
    page.get_by_text('This is for the user jo').wait_for()
    check(page, 'resetPassword')
    page.get_by_label(labelled('New password')).fill(PASSWORD)
    page.get_by_label('New password again', exact=True).fill(PASSWORD)
    page.get_by_role('button', name='Save and sign in').click()
    page.get_by_role('heading', name='What would you like to read?').wait_for()
    page.goto(link)
    page.get_by_text('This link was used already').wait_for()

    page.goto(server + 'profile')
    details = page.get_by_role('form', name='Details')
    expect(details.get_by_label('Full name')).to_have_value('Jo Doe')
    details.get_by_label('Full name').fill('Jo D')
    details.get_by_role('radio', name='EPUB').check()
    details.get_by_role('button', name='Save').click()
    page.get_by_text('Saved your profile.').wait_for()
    page.locator('summary[aria-label="Account of Jo D"]').wait_for()
    page.get_by_role('button', name='Make a new key').click()
    assert re.fullmatch('[0-9a-f]{32}', page.get_by_label('Your new key', exact=True).input_value())
    assert page.get_by_label('Feed address for eBooks', exact=True).input_value().startswith(server + 'rssFeed?type=eBook&user=')
    check(page, 'profile')
    password = page.get_by_role('form', name='Password')
    password.get_by_label('Current password', exact=True).fill('wrong-password')
    password.get_by_label(labelled('New password')).fill(NEW)
    password.get_by_role('button', name='Change password').click()
    expect(password.get_by_role('alert')).to_have_text('The current password is not right.')
    password.get_by_label('Current password', exact=True).fill(PASSWORD)
    password.get_by_role('button', name='Change password').click()
    page.get_by_text('Changed your password.').wait_for()

    other = browser()
    other.goto(server + 'home')
    other.get_by_label('User name').fill('jo')
    other.get_by_label(labelled('Password')).fill(NEW)
    other.get_by_role('button', name='Sign in').click()
    other.get_by_role('heading', name='What would you like to read?').wait_for()
    page.reload()
    page.get_by_role('button', name='Sign out everywhere else').click()
    page.get_by_text('Signed out there.').wait_for()
    other.goto(server + 'books')
    other.wait_for_url(re.compile('signIn'))
    assert page.problems == []


def test_a_forgotten_password(server, browser, owner):
    page = browser()
    page.goto(server + 'forgotPassword')
    page.get_by_label('User name').fill('jo')
    page.get_by_label('Email').fill('jo@example.com')
    page.get_by_role('button', name='Ask for a link').click()
    page.get_by_text('If this matches an account').wait_for()
    owner.goto(server + 'userAdmin')
    owner.get_by_role('button', name='Make a password link for jo').click()
    assert owner.get_by_role('dialog').get_by_label('Password link').input_value().startswith(server + 'resetPassword?token=')
    expect(owner.get_by_text('forgot the password')).to_have_count(0)
    assert owner.problems == []
