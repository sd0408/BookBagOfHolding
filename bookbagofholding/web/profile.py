#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What people see and change about their own account. The handlers that use this are in web/entry_data.py.
"""

import datetime
import hashlib

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.common import isValidEmail, pwd_check
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import getList
from bookbagofholding.web import entry, users
from bookbagofholding.web.auth import get_session_from_cookie, get_user_by_id, get_user_sessions, revoke_session, \
    revoke_user_sessions, set_password, verify_password
from bookbagofholding.web.settings import Wrong


def _account(user):
    """ Their row in users. Without accounts, everyone is an admin who has none """
    row = user and get_user_by_id(user['UserID'])
    if not row:
        raise Wrong('You use Bookbag without an account, so there is nothing to change.')
    return row


def own_password():
    """ Whether people sign in on the page of Bookbag. Otherwise something else knows their name and password """
    return bookbagofholding.CONFIG['AUTH_METHOD'] == 'Forms'


def _short(sessionid):
    """ The browser never gets the ID of a session, because that is all someone needs to use it """
    return hashlib.sha256(sessionid.encode()).hexdigest()[:16]


def _seconds(started):
    try:
        return int(datetime.datetime.fromisoformat(started).timestamp())
    except (TypeError, ValueError):
        return 0


def show(user):
    try:
        row = _account(user)
    except Wrong:
        return {'account': None}
    here = get_session_from_cookie()
    config = bookbagofholding.CONFIG
    return {
        'account': {'id': row['UserID'], 'username': row['UserName'], 'name': row['Name'] or '', 'email': row['Email'] or '',
                    'bookType': row['BookType'] or ''},
        'bookTypes': getList(config['EBOOK_TYPE']),
        'ownPassword': own_password(),
        'key': bool(row['ApiKey']),
        'api': bool(config['API_ENABLED']),
        'catalog': 'off' if not config['OPDS_ENABLED'] else 'shared' if config['OPDS_AUTHENTICATION'] else 'own',
        'audio': bool(bookbagofholding.SHOW_AUDIO),
        'sessions': [{'id': _short(one['SessionID']), 'started': _seconds(one['CreatedAt']), 'browser': one['UserAgent'] or '',
                      'address': one['IPAddress'] or '', 'here': one['SessionID'] == here}
                     for one in get_user_sessions(row['UserID'])] if own_password() else [],
    }


def save(user, username, name, email, booktype):
    row = _account(user)
    username, name, email = username.strip(), ' '.join(name.split()), email.strip()
    if username != row['UserName']:
        if not own_password():
            raise Wrong('Your user name comes from the way you sign in, so it can not change here.')
        users.check_name(username, row['UserID'])
    if email and not isValidEmail(email):
        raise Wrong('This is not an email address.')
    if booktype and booktype != row['BookType'] and booktype not in getList(bookbagofholding.CONFIG['EBOOK_TYPE']):
        raise Wrong('There is no such file type.')
    DBConnection().action('UPDATE users SET UserName=?, Name=?, Email=?, BookType=? WHERE UserID=?',
                          (username, name or username, email, booktype, row['UserID']))
    logger.info('%s changed their profile' % username)


def change_password(user, current, new):
    """ Signs them out everywhere else """
    row = _account(user)
    if not own_password():
        raise Wrong('You do not sign in with a password of Bookbag.')
    if entry.blocked():
        raise Wrong('Too many wrong passwords. Try again in an hour.')
    if not verify_password(current, row['Password'], row['PasswordAlgorithm'] or 'md5'):
        entry.failed('the user %s, on the profile page' % row['UserName'])
        raise Wrong('The current password is not right.')
    if not pwd_check(new):
        raise Wrong(entry.BAD_PASSWORD)
    set_password(row['UserID'], new, get_session_from_cookie())
    logger.info('%s changed their password' % row['UserName'])


def sign_out(user, which):
    """ In another browser, or everywhere else with "others" """
    row, here = _account(user), get_session_from_cookie()
    if which == 'others':
        revoke_user_sessions(row['UserID'], here)
        return
    for one in get_user_sessions(row['UserID']):
        if _short(one['SessionID']) == which and one['SessionID'] != here:
            revoke_session(one['SessionID'])
            return
    raise Wrong('That browser is signed out already.')
