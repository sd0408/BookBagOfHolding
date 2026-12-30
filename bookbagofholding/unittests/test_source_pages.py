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
Tests for the pages where an admin sets up the metadata sources.

Tests cover:
- the token in the first-run setup
- saving and testing the settings, without ever showing the token
- the reminders for admins
"""

import datetime
from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import metadata_jobs
from bookbagofholding.metadata import google as google_books, hardcover, openlibrary
from bookbagofholding.web.auth import get_user_count
from bookbagofholding.webServe import WebInterface

TOKEN = 'abcdefghij.secret-secret_secret.wxyz'
FORM = {'username': 'admin', 'password': 'password1', 'password2': 'password1', 'hc_token': 'Bearer ' + TOKEN}


@pytest.fixture
def web(google):
    self = WebInterface()
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'Forms'
    user = {'UserID': 'u1', 'UserName': 'u1', 'Name': 'u1', 'Perms': 65535, 'Role': 'admin'}
    with patch('cherrypy.request') as request, patch('cherrypy.response') as response, \
            patch('bookbagofholding.web.auth.get_session_from_cookie', return_value='s1'), \
            patch('bookbagofholding.web.auth.get_user_by_session', return_value=user), \
            patch.object(bookbagofholding, 'config_write') as write:
        request.cookie = {}
        request.method = 'POST'
        self.request, self.response, self.write, self.user = request, response, write, user
        yield self


def answer(works, message='Message'):
    return patch.object(hardcover, 'test_token', return_value=(works, message))


class TestSetup:
    def test_new_installation_starts_with_setup(self, web):
        assert get_user_count() == 0
        assert 'name="hc_token"' in web.home()

    @pytest.mark.parametrize('works, users, text', [
        (True, 1, 'account has been created'), (False, 0, 'Message'), (None, 1, 'tested later')])
    def test_token(self, web, works, users, text):
        with answer(works) as test:
            page = web.setupComplete(**FORM)
        test.assert_called_once_with(TOKEN)
        assert text in page and TOKEN not in page
        assert get_user_count() == users
        assert bookbagofholding.CONFIG['HC_TOKEN'] == (TOKEN if users else '')

    def test_token_is_required(self, web):
        page = web.setupComplete(**dict(FORM, hc_token=''))
        assert 'enter your Hardcover token' in page and 'value="admin"' in page
        assert get_user_count() == 0


class TestSettings:
    @pytest.mark.parametrize('typed, saved', [('', TOKEN), ('  ', TOKEN), ('Bearer new', 'new')])
    def test_empty_token_keeps_the_old_one(self, web, typed, saved):
        hardcover.set_token(TOKEN)
        with patch('bookbagofholding.webServe.checkRunningJobs'), patch.object(web, 'config', create=True), \
                pytest.raises(Exception):  # the redirect
            web.configUpdate(hc_token=typed, source_order='google, hardcover')
            raise Exception
        assert bookbagofholding.CONFIG['HC_TOKEN'] == saved
        assert bookbagofholding.CONFIG['HC_EXPIRES']
        assert bookbagofholding.CONFIG['SOURCE_ORDER'] == 'google, hardcover'

    def test_page_does_not_have_the_token(self, web):
        from bookbagofholding.web.auth import create_user
        create_user('u1', 'password1', role='admin')
        hardcover.set_token(TOKEN)
        page = web.config()
        assert 'name="hc_token" value=""' in page
        assert TOKEN not in page and 'secret' not in page and 'wxyz' in page

    @pytest.mark.parametrize('works', [True, False])
    def test_testing(self, web, works):
        with answer(works), patch('bookbagofholding.webServe.release') as release:
            data = web.testSource('hardcover', TOKEN)
        assert data['success'] is works and TOKEN not in str(data)
        assert bool(bookbagofholding.CONFIG['HC_TOKEN']) is release.called is web.write.called is works
        with patch.object(openlibrary, 'test', return_value=(works, '')):
            assert web.testSource('openlibrary', 'me@example.com')['success'] is works
        assert bool(bookbagofholding.CONFIG['OL_CONTACT']) is works
        with patch.object(google_books, 'test', return_value=(works, '')):
            assert web.testSource('google', 'new-key')['success'] is works
        assert bookbagofholding.CONFIG['GB_API'] == ('new-key' if works else 'test-key')
        assert not web.testSource('other')['success']

    def test_only_admins(self, web):
        web.user.update({'Perms': 4320, 'Role': 'guest'})
        assert not web.testSource('hardcover', TOKEN)['success'] and web.response.status == 403
        web.user.update({'Perms': 65535, 'Role': 'admin'})
        web.request.method = 'GET'
        assert not web.testSource('hardcover', TOKEN)['success']


def test_google_key(google):
    google.library = {'Alma Quill': ['Ink']}
    assert google_books.test('new-key')[0] is True
    assert google_books.test(' ')[0] is False
    google.limit = 0
    assert 'daily limit' in google_books.test('new-key')[1]
    assert bookbagofholding.CONFIG['GB_API'] == 'test-key'


class TestReminders:
    @pytest.fixture(autouse=True)
    def user(self, web):
        from bookbagofholding.web.auth import create_user
        create_user('u1', 'password1', role='admin')

    @pytest.mark.parametrize('token, days, key', [
        ('', 0, 'missing'), (TOKEN, 100, None), (TOKEN, 20, '-30'), (TOKEN, 5, '-7')])
    def test_admins_see_them(self, web, token, days, key):
        expires = datetime.date.today() + datetime.timedelta(days=days)
        bookbagofholding.CONFIG.update({'HC_TOKEN': token, 'HC_EXPIRES': expires.isoformat()})
        page = web.metadataQueue()
        assert ('id="sourceReminder"' in page) == bool(key)
        if key:
            assert '%s"' % key in page.split('data-key="')[1].split('>')[0]
        web.user.update({'Perms': 4320, 'Role': 'guest'})
        assert 'id="sourceReminder"' not in web.metadataQueue()

    def test_rejected_cannot_be_dismissed(self, web):
        bookbagofholding.CONFIG['HC_TOKEN'] = TOKEN
        hardcover._rejected.update({'token': TOKEN, 'until': 2 ** 40})
        page = web.metadataQueue()
        assert 'rejected the token' in page and 'id="sourceReminderClose"' not in page


def test_api_hides_the_token(google):
    from bookbagofholding.api import Api
    hardcover.set_token(TOKEN)
    api = Api()
    api._readCFG(name='hc_token', group='API')
    assert 'secret' not in api.data


def test_clearing_a_pause_releases_the_queue(web):
    hardcover.gate.pause(1000, 'x')
    with patch('bookbagofholding.webServe.release') as release:
        assert web.clearblocked() == 'Cleared 1 blocked provider'
    release.assert_called_once()
    assert not hardcover.gate.paused_until() and metadata_jobs.held() == ''
