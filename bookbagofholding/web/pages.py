#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
The pages of Bookbag, and the scripts, styles and fonts on them.

They are in frontend/, and "npm run build" there writes them to data/frontend as plain files. A page is the same for
everyone, and asks the handlers in the *_data.py files for what is on it.
"""

import mimetypes
import os
from urllib.parse import urlencode

import cherrypy

import bookbagofholding
from bookbagofholding.web import errors
from bookbagofholding.web.auth import PERM_ADMIN, get_current_user, get_user_count

# Each needs a folder with the same name in frontend/app, and a line in web/access.py unless it's only for admins
PAGES = (
    'home', 'books', 'book', 'editBook', 'seriesMembers', 'authors', 'authorPage', 'editAuthor', 'bulkAddAuthors',
    'search', 'searchForAuthor', 'interactiveSearch', 'manage', 'readingList', 'bookRequests', 'activeDownloads',
    'bookSearches', 'history', 'blocklist', 'metadataQueue', 'bookMatches', 'unmatchedFiles', 'maintenance',
    'libraryUpdate', 'libraryCleanup', 'profile', 'config', 'userAdmin', 'logs')
ENTRY = ('signIn', 'askAccess', 'forgotPassword', 'resetPassword', 'setup')  # people open these before they can sign in

ROOT = '/__BOOKBAG_ROOT__'  # stands in the files where HTTP_ROOT belongs, because that isn't known when they are built
TEXT = ('.html', '.js', '.css')


def is_admin(user):
    return bool(user) and (user['Role'] == 'admin' or user['Perms'] == PERM_ADMIN)


def folder():
    return os.path.join(str(bookbagofholding.PROG_DIR), 'data', 'frontend')


def signed_in():
    """ The user, or None while Bookbag has to show its page for signing in, the first setup or an upgrade """
    if bookbagofholding.UPDATE_MSG or not get_user_count():
        return None
    return get_current_user()


def _instead(page, to):
    """ The page to open instead of this one, before or after signing in. Or an empty string """
    if page == 'askAccess' and not bookbagofholding.CONFIG['ASK_ACCOUNT']:
        return 'home'
    if signed_in():
        return 'home' if page == 'signIn' else ''
    if not get_user_count():
        return '' if page == 'setup' else 'setup'
    return '' if page in ENTRY else 'signIn' + ('?' + urlencode({'to': to}) if to else '')


def show(page, to=None):
    cherrypy.response.headers['Content-Type'] = 'text/html;charset=utf-8'
    cherrypy.response.headers['Cache-Control'] = 'no-store'
    if bookbagofholding.UPDATE_MSG:
        return errors.upgrading()
    instead = _instead(page, to)
    if instead:
        raise cherrypy.HTTPRedirect(cherrypy.request.script_name + '/' + instead)
    path = os.path.join(folder(), page + '.html')
    if not os.path.isfile(path):  # they are not in a copy of the source code
        return errors.not_built()
    return _with_root(path)


def _handler(page):
    def handler(self, to=None, **_):
        return show(page, to)
    handler.__name__ = page  # web/access.py asks for it
    handler.exposed = True
    return handler


class PageHandlers:
    """ Has a handler for every page. WebInterface inherits them """


for _page in PAGES + ENTRY:
    setattr(PageHandlers, _page, _handler(_page))


def _with_root(path):
    with open(path, 'rb') as f:
        content = f.read()
    if path.endswith(TEXT):
        content = content.replace(ROOT.encode(), cherrypy.request.script_name.encode())
    return content


def asset(parts):
    """ A script, style sheet or font of the pages """
    root = os.path.realpath(folder())
    path = os.path.realpath(os.path.join(root, *parts))
    if not parts or not path.startswith(root + os.sep) or not os.path.isfile(path) or path.endswith('.html'):
        raise cherrypy.NotFound()
    kind = mimetypes.guess_type(path)[0] or 'application/octet-stream'
    # Next.js puts a hash of the content in these names
    if parts[:2] == ('_next', 'static'):
        cherrypy.response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    cherrypy.response.headers['Content-Type'] = kind + (';charset=utf-8' if path.endswith(TEXT) else '')
    return _with_root(path)
