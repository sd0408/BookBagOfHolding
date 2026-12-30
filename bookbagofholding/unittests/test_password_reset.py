#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.

"""The Docker image's startup order.

s6-overlay runs services at the same time unless a file in dependencies.d says that one waits for another.
"""

from pathlib import Path

import pytest

SERVICES = Path(__file__).resolve().parents[2] / 'docker/root/etc/s6-overlay/s6-rc.d'



"""
Checks who can set a new password, and that nobody else can.
"""

import os
import subprocess
import sys
from unittest.mock import patch

import cherrypy
import pytest

import bookbagofholding
from bookbagofholding.database import DBConnection
from bookbagofholding.web import auth
from bookbagofholding.webServe import WebInterface

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OLD, NEW = 'old-password', 'new-password'
NEW_USER = {'user': '', 'username': 'mallory', 'fullname': 'Mallory', 'email': 'm@example.com', 'role': 'admin',
            'password': NEW}
CHANGE = {'user': 'boss', 'username': 'boss', 'fullname': 'boss', 'email': '', 'password': NEW}
ACCOUNT_ACTIONS = [('adminResetPassword', {'username': 'boss'}), ('admin_users', NEW_USER), ('admin_users', CHANGE),
                   ('admin_delete', {'user': 'reader'}), ('admin_userdata', {'user': 'boss'}),
                   ('saveUsers', {}), ('loadUsers', {})]


@pytest.fixture
def web(api_config, temp_db):
    """ An admin and a guest who both have a session. Nobody is signed in until a test says so """
    api_config['AUTH_METHOD'] = 'Forms'
    auth.create_user('boss', OLD, email='boss@example.com', role='admin')
    auth.create_user('reader', OLD, email='reader@example.com', role='guest')
    self = WebInterface()
    self.sessions = {name: auth.create_session(user(name)['UserID']) for name in ('boss', 'reader')}
    with patch('cherrypy.request') as request, patch('cherrypy.response') as response, \
            patch.object(bookbagofholding, 'UPDATE_MSG', ''), \
            patch('bookbagofholding.web.auth.get_session_from_cookie', side_effect=lambda: self.session):
        request.cookie = {}
        response.status = 200
        self.session, self.response = None, response
        yield self


def user(name):
    return auth.get_user_by_username(name)


def can_sign_in(name, password):
    row = user(name)
    return auth.verify_password(password, row['Password'], row['PasswordAlgorithm'])


def make_link(web, name='reader'):
    """ The token of a reset link that an admin makes, before they sign out """
    web.session = web.sessions['boss']
    link = web.adminResetPassword(name)
    web.session = None
    assert link.startswith('resetPassword?token=')
    return link.split('=')[1]


@pytest.mark.parametrize('who', [None, 'reader'])
@pytest.mark.parametrize('action, args', ACCOUNT_ACTIONS)
def test_only_admins_manage_accounts(web, who, action, args):
    before = [tuple(row) for row in DBConnection().select('SELECT * FROM users')]
    web.session = web.sessions.get(who)
    with patch('bookbagofholding.webServe.dump_table') as dump, patch('bookbagofholding.webServe.restore_table') as load:
        assert getattr(web, action)(**args) == 'Only admins can manage user accounts.'
    assert web.response.status == 403
    assert not dump.called and not load.called
    assert [tuple(row) for row in DBConnection().select('SELECT * FROM users')] == before


def test_only_admins_see_the_users_page(web):
    for who in (None, 'reader'):
        web.session = web.sessions.get(who)
        with pytest.raises(cherrypy.HTTPRedirect):
            web.userAdmin()
    web.session = web.sessions['boss']
    assert 'Manage User Accounts' in web.userAdmin()


def test_visitors_cannot_request_a_reset(web):
    assert not hasattr(web, 'requestPasswordReset') and not hasattr(web, 'password_reset')
    page = web.forgotPassword(message='<b>x</b>')
    assert 'Ask an admin' in page and '--reset-password' in page
    assert '<form' not in page and '<b>x' not in page


def test_reset_link(web):
    with patch('bookbagofholding.webServe.logger') as logger:
        token = make_link(web)
        page = web.resetPassword(token)
        assert 'Set New Password' in page and token in page and 'reader' in page
        assert 'do not match' in web.doResetPassword(token, NEW, 'something-else')
        assert 'at least 8' in web.doResetPassword(token, 'short', 'short')
        assert can_sign_in('reader', OLD)
        assert 'successful' in web.doResetPassword(token, NEW, NEW)
        assert token not in str(logger.mock_calls)
    assert can_sign_in('reader', NEW)
    assert not auth.get_user_by_session(web.sessions['reader'])
    assert auth.get_user_by_session(web.sessions['boss'])
    # it works once
    assert 'wrong or has expired' in web.doResetPassword(token, OLD, OLD)
    assert can_sign_in('reader', NEW)


@pytest.mark.parametrize('expiry', ['2020-01-01 00:00:00', '', None])
def test_expired_link(web, expiry):
    token = make_link(web)
    DBConnection().action('UPDATE users SET PasswordResetExpiry=?', (expiry,))
    for page in (web.resetPassword(token), web.doResetPassword(token, NEW, NEW)):
        assert 'wrong or has expired' in page and 'Set New Password' not in page
    assert can_sign_in('reader', OLD)


@pytest.mark.parametrize('token', ['', 'wrong'])
def test_wrong_link(web, token):
    assert 'wrong or has expired' in web.resetPassword(token)
    assert 'wrong or has expired' in web.doResetPassword(token, NEW, NEW)


@pytest.mark.parametrize('name', ['reader', 'boss'])
def test_admin_sets_a_password(web, name):
    """ On the Users page. Admins who change their own stay signed in """
    web.session = web.sessions['boss']
    result = web.admin_users(user=name, username=name, fullname=name, email=user(name)['Email'], password=NEW)
    assert 'password' in result
    assert can_sign_in(name, NEW)
    assert not auth.get_user_by_session(web.sessions['reader']) == (name == 'reader')
    assert auth.get_user_by_session(web.sessions['boss'])


def test_new_users_get_a_strong_hash(web):
    web.session = web.sessions['boss']
    assert 'New user added' in web.admin_users(**dict(NEW_USER, email='m@example.com'))
    assert user('mallory')['PasswordAlgorithm'] == 'bcrypt' and can_sign_in('mallory', NEW)


class TestCommandLine:
    @staticmethod
    def run(datadir, name):
        return subprocess.run([sys.executable, 'BookBagOfHolding.py', '--datadir', str(datadir),
                               '--reset-password', name], cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_sets_the_password(self, web):
        with patch('getpass.getpass', return_value=NEW):
            assert 'has been changed' in auth.reset_password_prompt('boss')
        assert can_sign_in('boss', NEW) and not auth.get_user_by_session(web.sessions['boss'])

    @pytest.mark.parametrize('answers', [['short'], [NEW, 'something-else']])
    def test_refuses_a_bad_password(self, web, answers):
        with patch('getpass.getpass', side_effect=answers), pytest.raises(SystemExit, match='Nothing was changed'):
            auth.reset_password_prompt('boss')
        assert can_sign_in('boss', OLD)

    def test_does_not_start_the_application(self, web, tmp_path):
        source = DBConnection()
        source.action("VACUUM INTO '%s'" % (tmp_path / 'bookbagofholding.db'))
        result = self.run(tmp_path, 'nobody')
        assert result.returncode and "There is no user 'nobody'. The users are: boss, reader" in result.stderr
        assert 'starting up' not in result.stdout

    def test_needs_a_database(self, tmp_path):
        result = self.run(tmp_path, 'boss')
        assert result.returncode and 'There is no database' in result.stderr
        assert not list(tmp_path.iterdir())
