#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
How people get in: signing in, the first setup, password links, and questions to an admin from people who can't sign in.
The handlers that use this are in web/entry_data.py, and web/auth.py has the passwords and sessions.

Everyone can reach this without signing in. So it never says whether an account exists, and it limits how often
someone can try.
"""

import datetime
import os
import re
import threading
import time

import cherrypy

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.common import isValidEmail, pwd_check
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import getList, utcnow
from bookbagofholding.web import settings
from bookbagofholding.web.access import failed_logins
from bookbagofholding.web.auth import create_session, create_user, get_user_by_username, get_user_count, hash_password, \
    set_password, set_session_cookie, verify_password
from bookbagofholding.web.settings import Wrong

TRIES = 5  # wrong passwords in an hour, before Bookbag stops listening to an address
STAY = 30 * 24  # hours
QUESTIONS_EACH = 3  # from one address in an hour
QUESTIONS_KEPT = 20
BAD_PASSWORD = 'The password needs at least 8 characters, without spaces.'
LOOK_FOR = 3  # seconds

_lock = threading.Lock()
_asked = []  # [(address, time)] of the questions in the last hour
_nobody = []  # the hash of a password that nobody has


# SIGN IN ##########################################################


def blocked():
    """ Whether this address had too many wrong passwords """
    return failed_logins(cherrypy.request.remote.ip) >= TRIES


def failed(about):
    """ Counts a wrong password against the address that sent it """
    remote_ip = cherrypy.request.remote.ip
    bookbagofholding.USER_BLOCKLIST.append((remote_ip, int(time.time())))
    logger.warn('Wrong password for %s from %s' % (about, remote_ip))


def find_user(username, password):
    """ The user, or None if the name or the password is wrong. The log gets the name of the user, and never the password """
    user = get_user_by_username(username)
    if not user:
        # takes as long as for a user who exists, so that the time doesn't tell which names do
        if not _nobody:
            _nobody.append(hash_password('nobody')[0])
        verify_password(password, _nobody[0], 'bcrypt')
        failed('the unknown user %r' % username[:50])
        return None
    algorithm = user['PasswordAlgorithm'] or 'md5'
    if not verify_password(password, user['Password'], algorithm):
        failed('the user %s' % user['UserName'])
        return None
    if algorithm == 'md5':
        new, algorithm = hash_password(password)
        DBConnection().action('UPDATE users SET Password=?, PasswordAlgorithm=?, PasswordChangedAt=? WHERE UserID=?',
                              (new, algorithm, datetime.datetime.now().isoformat(), user['UserID']))
        logger.info('Upgraded password hash to bcrypt for user %s' % user['UserName'])
    return user


def open_session(user, hours=None, until_closed=False):
    """ Signs a user in, in the browser that sent this request """
    remote_ip = cherrypy.request.remote.ip
    set_session_cookie(create_session(user['UserID'], remote_ip, cherrypy.request.headers.get('User-Agent', ''), hours),
                       hours, until_closed)
    DBConnection().action('UPDATE users SET LastLogin=? WHERE UserID=?',
                          (datetime.datetime.now().isoformat(), user['UserID']))
    bookbagofholding.USER_BLOCKLIST[:] = [x for x in bookbagofholding.USER_BLOCKLIST if x[0] != remote_ip]
    bookbagofholding.SHOWLOGOUT = 1
    logger.info('User %s logged in from %s' % (user['UserName'], remote_ip))


def sign_in(username, password, stay):
    if bookbagofholding.CONFIG['AUTH_METHOD'] != 'Forms':
        raise Wrong('Nobody signs in on this page now. Load it again.')
    if blocked():
        raise Wrong('Too many wrong passwords. Try again in an hour.')
    if not username.strip() or not password:
        raise Wrong('Enter your user name and password.')
    user = find_user(username.strip(), password)
    if not user:
        raise Wrong('The user name or password is not right.')
    open_session(user, STAY if stay else None, until_closed=not stay)


# PASSWORD LINKS ###################################################


def user_for_link(token):
    """ The user that a password link is for, or None if the link is wrong or too old """
    if not token:
        return None
    return DBConnection().match(
        'SELECT UserID, UserName FROM users WHERE PasswordResetToken=? AND PasswordResetExpiry > ?',
        (token, utcnow().strftime('%Y-%m-%d %H:%M:%S'))) or None


def use_link(token, password):
    """ Saves the new password, and signs them in """
    with _lock:  # a link works once
        user = user_for_link(token)
        if not user:
            raise Wrong('This link was used already, or it is too old. Ask an admin for a new one.')
        if not pwd_check(password):
            raise Wrong(BAD_PASSWORD)
        set_password(user['UserID'], password)
    logger.info('Password reset completed for user: %s' % user['UserName'])
    if bookbagofholding.CONFIG['AUTH_METHOD'] == 'Forms':
        open_session(user, until_closed=True)


# QUESTIONS TO AN ADMIN ############################################


def _may_ask():
    remote_ip, now = cherrypy.request.remote.ip, time.time()
    with _lock:
        _asked[:] = [one for one in _asked if one[1] > now - 3600]
        if sum(one[0] == remote_ip for one in _asked) >= QUESTIONS_EACH:
            raise Wrong('You asked a few times already. Try again in an hour.')
        _asked.append((remote_ip, now))


def _keep(kind, userid, username, name, email, message):
    """ Keeps the last question of everyone. Someone who sends a lot can't fill the disk """
    db = DBConnection()
    db.action('DELETE FROM account_questions WHERE Kind=? AND UserName=? COLLATE NOCASE', (kind, username))
    if db.match('SELECT count(*) AS n FROM account_questions')['n'] >= QUESTIONS_KEPT:
        logger.warn('Dropped a question from someone who can not sign in, because %s others wait' % QUESTIONS_KEPT)
        return
    db.action('INSERT INTO account_questions (Kind, UserID, UserName, Name, Email, Message, Time) '
              'VALUES (?, ?, ?, ?, ?, ?, ?)', (kind, userid, username, name, email, message, int(time.time())))


def ask_for_link(username, email):
    """ Never tells whether there is such an account """
    username, email = username.strip()[:100], email.strip()[:200]
    if not username or not email:
        raise Wrong('Enter your user name and email.')
    _may_ask()
    user = DBConnection().match('SELECT UserID, UserName, Name, Email FROM users WHERE UserName=? COLLATE NOCASE',
                                (username,))
    # an account can be without an email, and then an admin has to find out who is asking
    if user and (user['Email'] or email).lower() == email.lower():
        _keep('password', user['UserID'], user['UserName'], user['Name'] or '', email,
              '' if user['Email'] else 'This account has no email, so ask them if this is really their question.')
        logger.info('The user %s asks for a password link' % user['UserName'])
    else:
        logger.info('Someone asked for a password link, but the user name and email do not match an account')


def ask_for_account(username, name, email, message):
    if not bookbagofholding.CONFIG['ASK_ACCOUNT']:
        raise Wrong('This Bookbag does not take questions for an account.')
    username, name, email = username.strip()[:50], ' '.join(name.split())[:100], email.strip()[:200]
    if not username or not name:
        raise Wrong('Enter your name and the user name you would like.')
    if not isValidEmail(email):
        raise Wrong('This is not an email address.')
    _may_ask()
    _keep('account', None, username, name, email, message.strip()[:1000])
    logger.info('Someone asks for an account')


def questions():
    """ Only for admins """
    return [{'id': row['QuestionID'], 'kind': row['Kind'], 'userId': row['UserID'] or '', 'username': row['UserName'],
             'name': row['Name'], 'email': row['Email'], 'message': row['Message'], 'time': row['Time']}
            for row in DBConnection().select('SELECT * FROM account_questions ORDER BY Time DESC, QuestionID DESC')]


def count_questions():
    return DBConnection().match('SELECT count(*) AS n FROM account_questions')['n']


def forget_question(id):
    DBConnection().action('DELETE FROM account_questions WHERE QuestionID=?', (id,))


# FIRST SETUP ######################################################


def make_admin(username, password):
    """ The first account. After that, only an admin can add others """
    username = username.strip()
    if len(username) < 3:
        raise Wrong('The user name needs at least 3 characters.')
    if not pwd_check(password):
        raise Wrong(BAD_PASSWORD)
    with _lock:
        if bookbagofholding.UPDATE_MSG:
            raise Wrong('Bookbag is still starting. Try again in a moment.')
        if get_user_count():
            raise Wrong('Someone made the first account already. Sign in with it.')
        create_user(username, password, role='admin')
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'Forms'
    bookbagofholding.config_write('General')
    logger.info("Initial setup: made the admin account '%s'" % username)
    open_session(get_user_by_username(username), until_closed=True)


def look_in(kind, path):
    """ What a folder has, so that someone sees whether it is the right one """
    path = path.strip()
    if not path:
        raise Wrong('Enter a folder first.')
    # finished downloads can be in several folders
    paths = [one.strip() for one in path.split(',') if one.strip()] if kind == 'downloads' else [path]
    problem = next(filter(None, map(settings.folder_problem, paths)), '')
    if problem or kind == 'downloads':
        return {'problem': problem, 'found': 0, 'more': False}
    setting = 'AUDIOBOOK_TYPE' if kind == 'audiobook' else 'EBOOK_TYPE'
    types = tuple('.' + name for name in getList(bookbagofholding.CONFIG[setting]))
    found, until = 0, time.time() + LOOK_FOR
    for _, _, files in os.walk(path):
        here = sum(name.lower().endswith(types) for name in files)
        found += min(here, 1) if kind == 'audiobook' else here  # an audiobook is a folder with parts
        if time.time() > until:
            return {'problem': '', 'found': found, 'more': True}
    return {'problem': '', 'found': found, 'more': False}


def safe_address(address):
    """ Where to go after signing in, if it is a page of Bookbag. Otherwise an empty text """
    return address if re.fullmatch(r'[A-Za-z]{1,40}(\?[^\s\\#]{0,1000})?', address or '') else ''
