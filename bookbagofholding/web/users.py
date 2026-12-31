#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
The accounts of the new Users page. The handlers that use this are in web/settings_data.py, and web/auth.py has the
passwords, sessions and roles. An admin never types a password for someone else: they give them a link instead.
"""

import datetime
import secrets

from bookbagofholding import logger
from bookbagofholding.database import DBConnection
from bookbagofholding.common import isValidEmail
from bookbagofholding.formatter import utcnow
from bookbagofholding.web.auth import PERM_ADMIN, ROLE_PERMISSIONS, create_user, revoke_user_sessions
from bookbagofholding.web.settings import Wrong

LINK_WORKS = 24  # hours


def _is_admin(row):
    return row['Role'] == 'admin' or row['Perms'] == PERM_ADMIN


def show(user):
    rows = DBConnection().select('SELECT UserID, UserName, Name, Email, Role, Perms, LastLogin, BookType FROM users '
                                 'ORDER BY UserName COLLATE NOCASE')
    return [{'id': row['UserID'], 'username': row['UserName'], 'name': row['Name'] or '', 'email': row['Email'] or '',
             'role': 'admin' if _is_admin(row) else row['Role'] or 'guest', 'lastLogin': row['LastLogin'] or '',
             # an earlier version could give someone other permissions than their role has
             'custom': not _is_admin(row) and row['Perms'] != ROLE_PERMISSIONS.get(row['Role'] or 'guest'),
             'you': row['UserID'] == user['UserID']} for row in rows]


def _find(id):
    row = DBConnection().match('SELECT * FROM users WHERE UserID=?', (id,))
    if not row:
        raise Wrong('This user does not exist any more.')
    return row


def _keep_an_admin(row):
    if _is_admin(row) and sum(_is_admin(one) for one in DBConnection().select('SELECT Role, Perms FROM users')) < 2:
        raise Wrong('This is the only admin. Make someone else an admin first.')


def check_name(username, id):
    """ Raises Wrong if the user with this id can't have this name """
    if not username:
        raise Wrong('Enter a user name.')
    if DBConnection().match('SELECT UserID FROM users WHERE UserName=? COLLATE NOCASE AND UserID != ?', (username, id)):
        raise Wrong('There is a user with this name already.')


def save(id, username, name, email, role):
    """ Changes a user, or adds one without an id. Returns the id """
    username, name, email = username.strip(), ' '.join(name.split()), email.strip()
    check_name(username, id)
    if email and not isValidEmail(email):
        raise Wrong('This is not an email address.')
    if role not in ROLE_PERMISSIONS:
        raise Wrong('Choose a role.')
    db = DBConnection()
    if not id:
        # nobody knows this password, so they need a link
        id = create_user(username, secrets.token_urlsafe(32), email, name, role)
        logger.info('Added the user %s as %s' % (username, role))
        return id
    row = _find(id)
    perms = row['Perms']
    if role != ('admin' if _is_admin(row) else row['Role'] or 'guest'):
        if role != 'admin':
            _keep_an_admin(row)
        perms = ROLE_PERMISSIONS[role]
        logger.info('%s is now %s' % (username, role))
    db.action('UPDATE users SET UserName=?, Name=?, Email=?, Role=?, Perms=? WHERE UserID=?',
              (username, name or username, email, role, perms, id))
    return id


def delete(user, id):
    row = _find(id)
    if id == user['UserID']:
        raise Wrong('You can not delete your own account.')
    _keep_an_admin(row)
    revoke_user_sessions(id)
    DBConnection().action('DELETE FROM users WHERE UserID=?', (id,))
    logger.info('Deleted the user %s' % row['UserName'])


def password_link(id):
    """ The address where this user can choose a password. It works once. Never log it """
    row = _find(id)
    token = secrets.token_urlsafe(32)
    until = utcnow() + datetime.timedelta(hours=LINK_WORKS)
    DBConnection().action('UPDATE users SET PasswordResetToken=?, PasswordResetExpiry=? WHERE UserID=?',
                          (token, until.strftime('%Y-%m-%d %H:%M:%S'), id))
    DBConnection().action("DELETE FROM account_questions WHERE UserID=? AND Kind='password'", (id,))
    logger.info('Made a password link for the user %s' % row['UserName'])
    return 'resetPassword?token=' + token
