#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Decides who sees the old or the new version of a page, and sends the files of the new one.

The new pages are in frontend/, and "npm run build" there writes them to data/frontend as plain files. A page is new for
everyone as soon as it is in PAGES. If something is wrong with it, an admin can set it back to the old version for
everyone, and still open the new one. Everyone can go back to the old version for themselves.
"""

import functools
import mimetypes
import os
from urllib.parse import urlencode

import cherrypy

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.formatter import getList
from bookbagofholding.web.auth import PERM_ADMIN, get_current_user, get_user_count

# The handlers that have a new version, and what to call them. Each needs a page with the same name in frontend/app
PAGES = {
    'home': 'Home',
    'books': 'Books',
    'authors': 'Authors',
    'authorPage': 'Author',
    'editAuthor': 'Edit an author',
    'bulkAddAuthors': 'Add authors',
    'manage': 'Wanted books',
    'search': 'Search',
    'searchForAuthor': 'Add a book',
    'interactiveSearch': 'Choose a release',
    'activeDownloads': 'Activity, downloading',
    'history': 'Activity, history',
    'blocklist': 'Activity, blocked releases',
    'metadataQueue': 'Metadata queue',
    'bookMatches': 'Review, possible duplicates',
    'unmatchedFiles': 'Review, files without a book',
    'libraryUpdate': 'Library update',
    'libraryCleanup': 'Library cleanup',
    'profile': 'Your profile',
    'config': 'Settings',
    'userAdmin': 'Users',
    'logs': 'Logs',
    'signIn': 'Sign in',
    'forgotPassword': 'Forgotten password',
    'resetPassword': 'Choose a new password',
    'setup': 'First setup',
}

ENTRY = ('signIn', 'forgotPassword', 'resetPassword', 'setup')  # people open these before they can sign in

OLD, NEW = 'old', 'new'
COOKIE = 'bookbag_pages'  # what someone chose for themselves, like "home-old.books-new"
COOKIE_AGE = 365 * 24 * 3600
ROOT = '/__BOOKBAG_ROOT__'  # stands in the files where HTTP_ROOT belongs, because that isn't known when they are built
TEXT = ('.html', '.js', '.css')


def is_admin(user):
    return bool(user) and (user['Role'] == 'admin' or user['Perms'] == PERM_ADMIN)


def folder():
    return os.path.join(str(bookbagofholding.PROG_DIR), 'data', 'frontend')


def built(page):
    """ Whether the files of the new version are there. They are not in a copy of the source code """
    return os.path.isfile(os.path.join(folder(), page + '.html'))


def switched_on():
    """ The pages that are new for everyone """
    old = getList(bookbagofholding.CONFIG.get('OLD_PAGES', ''))
    return [page for page in PAGES if page not in old]


def set_default(page, version):
    """ Saves which version of a page people see. Only call this for an admin """
    on = switched_on()
    old = [name for name in PAGES if (version == OLD if name == page else name not in on)]
    bookbagofholding.CONFIG['OLD_PAGES'] = ', '.join(old)
    bookbagofholding.config_write('General')
    logger.info('The %s version of the page "%s" is now the default' % (version, page))


def choices():
    """ What this person chose, as {page: version} """
    cookie = cherrypy.request.cookie.get(COOKIE)
    found = {}
    for choice in (cookie.value if cookie else '').split('.'):
        page, _, version = choice.partition('-')
        if page in PAGES and version in (OLD, NEW):
            found[page] = version
    return found


def choose(page, version):
    """ Remembers in this browser which version of a page to show """
    # a choice that matches the default is forgotten, so that the person follows the next change of the admin
    default = NEW if page in switched_on() else OLD
    wanted = {**choices(), page: version}
    if version == default:
        del wanted[page]
    cherrypy.response.cookie[COOKIE] = '.'.join('%s-%s' % item for item in wanted.items())
    cherrypy.response.cookie[COOKIE].update({'path': '/', 'httponly': True, 'samesite': 'Lax',
                                             'max-age': COOKIE_AGE if wanted else 0})


def may_see_new(page, user):
    return page in PAGES and built(page) and (page in switched_on() or is_admin(user))


def version(page, user):
    """ Which version of a page to show to this user """
    if not may_see_new(page, user):
        return OLD
    return choices().get(page) or (NEW if page in switched_on() else OLD)


def signed_in():
    """ The user, or None while Bookbag has to show its page for signing in, the first setup or an upgrade """
    if bookbagofholding.UPDATE_MSG or not get_user_count():
        return None
    return get_current_user()


def _way_in(page, user, to):
    """ Goes to another page, if this one makes no sense before or after signing in """
    root = cherrypy.request.script_name + '/'
    if user:
        if page == 'signIn':
            raise cherrypy.HTTPRedirect(root + 'home')
        return
    other = 'signIn' if get_user_count() else 'setup'
    # until the first setup, nobody has to sign in, so people also get to the other pages
    if (other == 'setup' or page == 'home') and page != other and version(other, None) == NEW:
        raise cherrypy.HTTPRedirect(root + other + ('?' + urlencode({'to': to}) if to and other == 'signIn' else ''))


def switchable(handler):
    """ For a handler in PAGES. Sends the new version of the page instead, if this person should see it """
    page = handler.__name__

    @functools.wraps(handler)
    def choose_version(self, *args, **kwargs):
        if not bookbagofholding.UPDATE_MSG:
            user = signed_in()
            _way_in(page, user, kwargs.get('to'))
            if (user or page in ENTRY) and version(page, user) == NEW:
                return page_file(page)
        return handler(self, *args, **kwargs)
    return choose_version


def link_to_new():
    """ Where the old version of the page that is being made links to, or an empty string without a new version """
    page = cherrypy.request.path_info.strip('/')
    if page not in PAGES or not may_see_new(page, signed_in()):
        return ''
    return 'switchPage?' + urlencode({**cherrypy.request.params, 'page': page, 'version': NEW}, doseq=True)


def _with_root(path):
    with open(path, 'rb') as f:
        content = f.read()
    if path.endswith(TEXT):
        content = content.replace(ROOT.encode(), cherrypy.request.script_name.encode())
    return content


def page_file(page):
    """ The html of a new page. It is the same for everyone, and asks web/data.py for what is on it """
    cherrypy.response.headers['Content-Type'] = 'text/html;charset=utf-8'
    cherrypy.response.headers['Cache-Control'] = 'no-store'  # it depends on the switch
    return _with_root(os.path.join(folder(), page + '.html'))


def asset(parts):
    """ A script, style sheet or font of the new pages """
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
