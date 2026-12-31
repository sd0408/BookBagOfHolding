#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Decides who may call which part of the web interface, before it runs.

Everything that WebInterface exposes needs an admin, unless it is listed here. So a handler that someone forgets
to list is safe, and does not work for anyone else until it is added.
"""

import base64
import binascii
import hmac
import time
from urllib.parse import urlencode

import cherrypy
from cherrypy.lib.auth_basic import basic_auth

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.web import pages
from bookbagofholding.web.auth import PERM_ADMIN, Permission, get_current_user, get_user_by_username, verify_password

BROWSE = Permission.EBOOK | Permission.AUDIO

# These check the caller themselves, or have to work before anyone can sign in
PUBLIC = {
    'index', 'home', 'logout', *pages.ENTRY,
    'dataEntry', 'dataSignIn', 'dataAskLink', 'dataAskAccount', 'dataPasswordFor', 'dataNewPassword', 'dataMakeAdmin',
    'frontend',  # scripts and styles, which are the same for everyone
    'api',  # needs a key, see check_api
    'rssFeed', 'serveBook', 'serveAudio', 'serveIssue', 'serveItem',  # have the ID of a user in the address
    # old addresses, which only lead to another page
    'audio', 'audioWall', 'bookWall', 'openBook', 'pageVersions', 'switchPage', 'shutdown', 'restart',
}

# Everyone who is signed in
SIGNED_IN = {
    'profile', 'metadataQueue', 'dataSession', 'dataHome', 'dataLookups', 'dataProfile', 'dataSaveProfile', 'dataChangePassword',
    'dataOwnKey', 'dataSignOut',
}

# Users who have at least one of these permissions
PERMISSIONS = {
    BROWSE: {
        'authors', 'authorPage', 'books', 'book', 'dataBooks', 'dataBookChoices', 'dataSaveView', 'dataBook',
        'dataSetReading', 'dataAuthors', 'dataAuthor', 'dataAuthorSeries', 'seriesMembers', 'dataSeries',
        'dataSearch', 'bookRequests', 'dataRequests', 'readingList'},
    Permission.DOWNLOAD: {'downloadBook'},
    Permission.SEARCH: {
        'searchForAuthor', 'search', 'bulkAddAuthors', 'interactiveSearch', 'dataReleases', 'dataDownloadRelease',
        'dataBlockRelease', 'dataSources', 'dataFindAuthors', 'dataAddAuthor', 'dataAddAuthors', 'dataListStatus',
        'dataListEstimate', 'dataStopAuthors', 'dataFindBooks', 'dataReadCsv'},
    Permission.STATUS: {
        'dataGetBooks', 'dataSetBooks', 'dataGetAuthors', 'dataGetSeries', 'dataAddBook', 'dataImportCsv',
        'dataStopRequest', 'dataCancelDownload', 'dataRetryDownload', 'dataDeleteHistory', 'dataClearHistory',
        'dataUnblock', 'dataAnswer', 'dataMatchFile', 'dataTryFile', 'dataChangeFile'},
    Permission.FORCE: {
        'dataSearchWanted', 'dataPauseSearches', 'dataSetAuthors', 'dataRefreshAuthors', 'dataScanAuthor',
        'dataRemoveAuthors', 'maintenance', 'dataMaintenance', 'dataScan', 'dataProcessDownloads',
        'dataFindPictures'},
    Permission.EDIT: {
        'editAuthor', 'editBook', 'dataEditBook', 'dataSaveBook', 'dataCovers', 'dataSetCover', 'dataRemoveBooks',
        'dataEditAuthor', 'dataSaveAuthor', 'dataSetPortrait'},
    Permission.HISTORY: {
        'history', 'activeDownloads', 'blocklist', 'dataDownloads', 'dataRunning', 'dataProgress', 'dataHistory',
        'dataBlocked', 'bookSearches', 'dataSearches', 'dataSearchStatus'},
    Permission.MANAGE_BOOKS: {
        'manage', 'unmatchedFiles', 'dataWanted', 'bookMatches', 'dataQuestions', 'dataFiles', 'dataFileChoices',
        'exportBooks'},
    Permission.LOGS: {'logs', 'dataLogs', 'dataClearLogs', 'dataLogLevel', 'downloadLog'},
    Permission.CONFIG: {
        'config', 'dataRestart', 'dataSettings', 'dataSaveSettings', 'dataTestApp', 'dataTestSource',
        'dataCheckFolders', 'dataNames', 'dataTestCalibre', 'dataSchedules', 'dataRunTask', 'dataPauseTasks',
        'dataProviders', 'dataSaveProvider', 'dataTestProvider', 'dataRemoveProvider', 'dataUnpauseProviders',
        'dataStatus', 'dataResetCounters', 'dataSearchPace', 'dataSearchedBooks', 'dataStopSearched',
        'dataSearchHeld', 'dataLookIn'},
}

# These also need a second permission: the one for the page that they are on
ALSO = {
    Permission.HISTORY: {
        'dataCancelDownload', 'dataRetryDownload', 'dataDeleteHistory', 'dataClearHistory', 'dataUnblock'},
    Permission.MANAGE_BOOKS: {'dataSetBooks', 'dataAnswer', 'dataMatchFile', 'dataTryFile', 'dataChangeFile'},
}

# What the key of an ordinary user may do in the API. Everything else needs the key of an admin
API_PERMISSIONS = {
    BROWSE: {
        'help', 'getVersion', 'getIndex', 'getAuthor', 'getAllBooks', 'getWanted', 'getMetadataQueue'},
    Permission.SEARCH: {'findAuthor', 'findBook', 'addAuthor', 'addAuthorID'},
    Permission.STATUS: {'addBook', 'queueBook', 'unqueueBook'},
    Permission.FORCE: {'pauseAuthor', 'resumeAuthor', 'ignoreAuthor', 'refreshAuthor', 'forceBookSearch'},
}


def _listed(table, name, perms):
    return any(name in names and perms & mask for mask, names in table.items())


def api_allows(command, perms):
    """ Whether a key with these permissions may use this command """
    return perms == PERM_ADMIN or _listed(API_PERMISSIONS, command, perms)


def allows(name, user):
    """ Whether this user, or None for someone who isn't signed in, may call this handler """
    if name in PUBLIC:
        return True
    if not user:
        return False
    perms = user['Perms'] or 0
    if user['Role'] == 'admin' or perms == PERM_ADMIN or name in SIGNED_IN:
        return True
    if any(name in names and not perms & mask for mask, names in ALSO.items()):
        return False
    return _listed(PERMISSIONS, name, perms)


def failed_logins(remote_ip):
    """ How often this address had a wrong password in the last hour. At 5 it is blocked """
    limit = int(time.time()) - 60 * 60
    bookbagofholding.USER_BLOCKLIST[:] = [x for x in bookbagofholding.USER_BLOCKLIST if x[1] > limit]
    return sum(1 for item in bookbagofholding.USER_BLOCKLIST if item[0] == remote_ip)


def _basic_user():
    """ The user whose name and password an e-reader app sent, or None """
    kind, _, encoded = cherrypy.request.headers.get('Authorization', '').partition(' ')
    remote_ip = cherrypy.request.remote.ip
    if kind.lower() != 'basic' or failed_logins(remote_ip) >= 5:
        return None
    try:
        name, _, password = base64.b64decode(encoded).decode('utf-8').partition(':')
    except (binascii.Error, UnicodeDecodeError):
        return None
    user = get_user_by_username(name)
    if user and verify_password(password, user['Password'], user['PasswordAlgorithm'] or 'md5'):
        return user
    bookbagofholding.USER_BLOCKLIST.append((remote_ip, int(time.time())))
    logger.warn("Failed OPDS login attempt from %s" % remote_ip)
    return None


def _refuse(status, message):
    cherrypy.response.status = status
    cherrypy.request.handler = lambda *args, **kwargs: message


def _knows_password(_, name, password):
    config = bookbagofholding.CONFIG
    return all(hmac.compare_digest(given.encode(), right.encode()) for given, right in (
        (name, config['HTTP_USER']), (password, config['HTTP_PASS'])))


def check_access():
    """ Runs before every handler. Refuses the request, or does nothing """
    request = cherrypy.request
    handler = getattr(request.handler, 'callable', None)
    if handler is None:
        if not isinstance(request.handler, cherrypy.HTTPError):  # a static file, or an address that doesn't exist
            _refuse(403, 'Not allowed')
        return
    name = getattr(handler, '__name__', '')

    # CherryPy only asks for this password if it was there when Bookbag started
    if bookbagofholding.CONFIG.get('AUTH_METHOD') == 'Basic' and bookbagofholding.CONFIG.get('HTTP_PASS') and name != 'api' \
            and not request.config.get('tools.auth_basic.on'):
        basic_auth('Bookbag of Holding', _knows_password)

    if name == 'opds':
        # With "OPDS requires credentials", CherryPy has already checked those
        if request.config.get('tools.auth_basic.on'):
            return
        user = get_current_user() or _basic_user()
        if not user:
            cherrypy.response.headers['WWW-Authenticate'] = 'Basic realm="Bookbag of Holding", charset="UTF-8"'
            _refuse(401, 'Sign in with your Bookbag of Holding user name and password.')
        elif not (user['Role'] == 'admin' or (user['Perms'] or 0) & Permission.DOWNLOAD):
            _refuse(403, 'Your account may not download books.')
        return

    if name in PUBLIC:
        return
    user = get_current_user()
    if allows(name, user):
        return
    logger.debug("Refused %s for %s" % (name, user['UserName'] if user else 'someone who is not signed in'))
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        _refuse(403 if user else 401, 'Your account may not do this.' if user else 'Please sign in first.')
    else:
        # shows the sign-in page to someone who isn't signed in
        back = ''
        if not user and request.method == 'GET' and name in pages.PAGES:
            back = '?' + urlencode({'to': name + ('?' + request.query_string if request.query_string else '')})
        raise cherrypy.HTTPRedirect(request.script_name + '/home' + back)


# After basic authentication, which has priority 1, and before every tool that replaces the handler
cherrypy.tools.access = cherrypy.Tool('before_handler', check_access, name='access', priority=2)
