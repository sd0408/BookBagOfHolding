#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests --reset-password, for an admin who can't sign in. The other ways are in test_web_entry.py and test_web_settings.py.
"""

import os
import subprocess
import sys
from unittest.mock import patch

import pytest

from bookbagofholding.database import DBConnection
from bookbagofholding.web import auth

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OLD, NEW = 'old-password', 'new-password'


@pytest.fixture
def session(temp_db):
    """ Of an admin. There is a guest too """
    auth.create_user('boss', OLD, email='boss@example.com', role='admin')
    auth.create_user('reader', OLD, email='reader@example.com', role='guest')
    return auth.create_session(user('boss')['UserID'])


def user(name):
    return auth.get_user_by_username(name)


def can_sign_in(name, password):
    row = user(name)
    return auth.verify_password(password, row['Password'], row['PasswordAlgorithm'])


class TestCommandLine:
    @staticmethod
    def run(datadir, name):
        return subprocess.run([sys.executable, 'BookBagOfHolding.py', '--datadir', str(datadir),
                               '--reset-password', name], cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_sets_the_password(self, session):
        with patch('getpass.getpass', return_value=NEW):
            assert 'has been changed' in auth.reset_password_prompt('boss')
        assert can_sign_in('boss', NEW) and not auth.get_user_by_session(session)

    @pytest.mark.parametrize('answers', [['short'], [NEW, 'something-else']])
    def test_refuses_a_bad_password(self, session, answers):
        with patch('getpass.getpass', side_effect=answers), pytest.raises(SystemExit, match='Nothing was changed'):
            auth.reset_password_prompt('boss')
        assert can_sign_in('boss', OLD)

    def test_does_not_start_the_application(self, session, tmp_path):
        source = DBConnection()
        source.action("VACUUM INTO '%s'" % (tmp_path / 'bookbagofholding.db'))
        result = self.run(tmp_path, 'nobody')
        assert result.returncode and "There is no user 'nobody'. The users are: boss, reader" in result.stderr
        assert 'starting up' not in result.stdout

    def test_needs_a_database(self, tmp_path):
        result = self.run(tmp_path, 'boss')
        assert result.returncode and 'There is no database' in result.stderr
        assert not list(tmp_path.iterdir())
