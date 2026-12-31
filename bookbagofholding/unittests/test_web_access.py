#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Sends requests through CherryPy, to check who gets past the door in web/access.py.
"""

import base64
import functools
import io
import re
from unittest.mock import patch

import cherrypy
import pytest

import bookbagofholding
from bookbagofholding.api import Api, cmd_dict
from bookbagofholding.database import DBConnection
from bookbagofholding.web import access, auth
from bookbagofholding.webServe import WebInterface

HANDLERS = sorted(name for name in dir(WebInterface) if getattr(getattr(WebInterface, name), 'exposed', False))
PRIVATE = [name for name in HANDLERS if name not in access.PUBLIC and name != 'opds']
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
PASSWORD = 'a-password'


def stub(handler):
    """ Does nothing, but keeps the name and the tools of the real one """
    @functools.wraps(handler)
    def reached(self, *args, **kwargs):
        return 'REACHED'
    del reached.__wrapped__
    return reached


class Stubs(WebInterface):
    pass


for _name in HANDLERS:
    setattr(Stubs, _name, stub(getattr(WebInterface, _name)))


class Site:
    """ Every role has a user with the same name, who is signed in """
    def __init__(self, root):
        self.users, self.sessions = {}, {}
        for role in auth.ROLE_PERMISSIONS:
            self.users[role] = auth.create_user(role, PASSWORD, role=role)
            self.sessions[role] = auth.create_session(self.users[role])
        self.app = cherrypy.Application(root, '', {'/opds': {}})

    def get(self, path, role=None, method='GET', **environ):
        path, _, query = path.partition('?')
        answer = {}
        env = {'REQUEST_METHOD': method, 'SCRIPT_NAME': '', 'PATH_INFO': path, 'QUERY_STRING': query,
               'SERVER_NAME': 'books', 'SERVER_PORT': '80', 'SERVER_PROTOCOL': 'HTTP/1.1', 'HTTP_HOST': 'books',
               'REMOTE_ADDR': '10.0.0.1', 'CONTENT_LENGTH': '0', 'wsgi.url_scheme': 'http',
               'wsgi.input': io.BytesIO(), 'wsgi.errors': io.StringIO(), 'wsgi.version': (1, 0),
               'wsgi.multithread': True, 'wsgi.multiprocess': False, 'wsgi.run_once': False}
        if role:
            env['HTTP_COOKIE'] = 'll_uid=' + self.sessions[role]
        env.update(environ)

        def start(status, headers, exc_info=None):
            answer.update(status=int(status.split()[0]), headers=dict(headers))
        body = self.app(env, start)
        answer['body'] = b''.join(body).decode()
        body.close()
        return answer


@pytest.fixture
def stubs(api_config, temp_db, monkeypatch):
    api_config['AUTH_METHOD'] = 'Forms'
    monkeypatch.setattr(bookbagofholding, 'USER_BLOCKLIST', [])
    monkeypatch.setattr(bookbagofholding, 'UPDATE_MSG', '')
    monkeypatch.setattr(access.pages, 'built', lambda page: False)
    return Site(Stubs())


@pytest.fixture
def site(stubs):
    stubs.app = cherrypy.Application(WebInterface(), '', {'/opds': {}})
    return stubs


def test_nothing_runs_for_someone_who_is_not_signed_in(stubs):
    assert len(PRIVATE) > 100
    for name in PRIVATE:
        for method in ('GET', 'POST'):
            answer = stubs.get('/' + name, method=method)
            assert (answer['status'], answer['headers']['Location']) == (303, 'http://books/home'), name
            assert 'REACHED' not in answer['body']
        answer = stubs.get('/' + name, **AJAX)
        assert answer['status'] == 401 and 'REACHED' not in answer['body'], name
        assert stubs.get('/' + name, HTTP_COOKIE='ll_uid=' + stubs.users['admin'])['status'] == 303, name


def test_admins_can_use_everything(stubs):
    for name in HANDLERS:
        assert 'REACHED' in stubs.get('/' + name, 'admin')['body'], name


def test_every_name_in_the_lists_exists():
    listed = access.PUBLIC | access.SIGNED_IN | set().union(*access.PERMISSIONS.values())
    assert listed <= set(HANDLERS)
    assert set().union(*access.API_PERMISSIONS.values()) <= set(cmd_dict)


@pytest.mark.parametrize('role, can, cannot', [
    ('readonly', ['authors', 'books', 'metadataQueue'],
     ['manage', 'addBook', 'markBooks', 'search', 'config']),
    ('guest', ['authors', 'getBooks', 'openBook', 'requestBook', 'profile', 'user_update'],
     ['search', 'addAuthor', 'addBook', 'markBooks', 'manage', 'getHistory', 'getLog', 'config', 'configUpdate']),
    ('friend', ['search', 'addAuthor', 'addBook', 'markBooks', 'snatchBook', 'bulkAddAuthors'],
     ['removeAuthor', 'libraryScan', 'editBook', 'getHistory', 'getLog', 'configUpdate', 'shutdown', 'generateAPI',
      'markAuthors', 'cancelAllDownloads', 'clearhistory', 'clearBlocklist', 'markUnmatchedFiles']),
    ('manager', ['removeAuthor', 'libraryScan', 'editBook', 'getHistory', 'manage', 'matchUnmatchedFile',
                 'markAuthors', 'cancelAllDownloads', 'clearhistory'],
     ['getLog', 'configUpdate', 'shutdown', 'generateAPI', 'admin_users', 'libraryCleanupAction', 'loadUsers']),
])
def test_roles(stubs, role, can, cannot):
    for name in can:
        assert 'REACHED' in stubs.get('/' + name, role)['body'], name
    for name in cannot:
        assert stubs.get('/' + name, role, **AJAX)['status'] == 403, name
        assert stubs.get('/' + name, role)['status'] == 303, name


def test_reading_list(stubs):
    """ Guests can't change the status of a book, but they can mark it as read """
    assert 'REACHED' in stubs.get('/markBooks?action=Read&b1=on', 'guest')['body']
    for query in ('?action=Remove&b1=on', '?action=Remove&action=Read&b1=on', ''):
        assert 'REACHED' not in stubs.get('/markBooks' + query, 'guest')['body']


def test_friends_can_not_delete(site, tmp_path):
    """ Also not with the action in the path instead of the query """
    file = tmp_path / 'Author' / 'Book' / 'book.epub'
    file.parent.mkdir(parents=True)
    file.write_text('x')
    myDB = DBConnection()
    myDB.action("INSERT INTO authors (AuthorID, AuthorName, Status) VALUES ('a1', 'Author', 'Active')")
    myDB.action("INSERT INTO books (BookID, AuthorID, BookName, Status, BookFile) VALUES ('b1', 'a1', 'Book', 'Open', ?)",
                (str(file),))

    def status(table):
        return myDB.match('SELECT Status FROM %s' % table)['Status']
    for address in ('/markBooks?action=Delete&b1=on', '/markBooks?action=Remove&b1=on', '/markBooks/a1/Delete?b1=on',
                    '/markAuthors?action=Delete&a1=on', '/markAuthors/Delete?a1=on', '/markAuthors?action=Paused&a1=on'):
        site.get(address, 'friend')
        assert (file.exists(), status('books'), status('authors')) == (True, 'Open', 'Active'), address
    assert site.get('/markBooks?action=Delete&b1=on', 'friend')['status'] == 403
    site.get('/markBooks?action=Skipped&b1=on', 'friend')
    assert status('books') == 'Skipped'
    for role in ('friend', 'guest'):
        assert 'value="Delete"' not in site.get('/authors', role)['body']
    site.get('/markAuthors?action=Delete&a1=on', 'manager')
    assert not file.exists() and not myDB.match('SELECT AuthorID FROM authors')


def test_new_handlers_need_an_admin():
    guest = {'Role': 'manager', 'Perms': auth.PERM_MANAGER}
    assert not access.allows('somethingNew', guest) and not access.allows('somethingNew', None)
    assert access.allows('somethingNew', {'Role': 'admin', 'Perms': auth.PERM_ADMIN})


def test_no_sign_in(stubs, api_config):
    """ With authentication off, everyone is an admin """
    api_config['AUTH_METHOD'] = 'None'
    assert 'REACHED' in stubs.get('/configUpdate')['body']


def test_static_files_and_wrong_addresses(tmp_path, stubs):
    (tmp_path / 'x.css').write_text('body {}')
    stubs.app.merge({'/css': {'tools.staticdir.on': True, 'tools.staticdir.dir': str(tmp_path)}})
    assert stubs.get('/css/x.css')['body'] == 'body {}'
    assert stubs.get('/nothing-here')['status'] == 404


def test_pages(site):
    """ The real ones """
    assert 'Please log in' in site.get('/home')['body']
    assert '--reset-password' in site.get('/forgotPassword')['body']
    assert 'class="login-title"' in site.get('/resetPassword?token=x')['body']
    assert site.get('/getLog', **AJAX)['body'] == '"Please sign in first."'
    assert 'Bookbag' in site.get('/authors', 'guest')['body']


@pytest.mark.parametrize('query, role, status', [
    ('', None, 403), ('&user=wrong', None, 403), ('&user={guest}', None, 200), ('', 'guest', 200)])
def test_rss_feed(site, query, role, status):
    answer = site.get('/rssFeed?type=eBook' + query.format(**site.users), role)
    assert answer['status'] == status
    assert ('<rss' in answer['body']) == (status == 200)
    assert not role or site.sessions[role] not in answer['body']


class TestOpds:
    @staticmethod
    def login(name, password=PASSWORD):
        return {'HTTP_AUTHORIZATION': 'Basic ' + base64.b64encode((name + ':' + password).encode()).decode()}

    def test_needs_an_account(self, stubs):
        answer = stubs.get('/opds')
        assert answer['status'] == 401 and answer['headers']['Www-Authenticate'].startswith('Basic ')
        for wrong in (self.login('guest', 'wrong'), self.login('nobody'), self.login('', ''),
                      {'HTTP_AUTHORIZATION': 'Basic %%%'}, {'HTTP_AUTHORIZATION': 'Bearer x'}):
            assert stubs.get('/opds', **wrong)['status'] == 401
        assert 'REACHED' in stubs.get('/opds', **self.login('guest'))['body']
        assert 'REACHED' in stubs.get('/opds', 'guest')['body']
        assert stubs.get('/opds', **self.login('readonly'))['status'] == 403

    def test_blocks_guessing(self, stubs):
        for _ in range(5):
            stubs.get('/opds', **self.login('guest', 'wrong'))
        assert stubs.get('/opds', **self.login('guest'))['status'] == 401

    def test_its_own_password(self, stubs):
        """ CherryPy checks the OPDS name and password from the settings """
        stubs.app.merge({'/opds': {
            'tools.auth_basic.on': True, 'tools.auth_basic.realm': 'x',
            'tools.auth_basic.checkpassword': cherrypy.lib.auth_basic.checkpassword_dict({'reader': 'secret'})}})
        assert 'REACHED' in stubs.get('/opds', **self.login('reader', 'secret'))['body']
        assert stubs.get('/opds', **self.login('guest'))['status'] == 401


class TestApiKeys:
    @staticmethod
    def call(key, cmd, **kwargs):
        api = Api()
        api.checkParams(apikey=key, cmd=cmd, **kwargs)
        with patch('cherrypy.request'):
            return api.fetchData

    def test_users_only_do_what_their_role_allows(self, site):
        keys = {role: auth.generate_user_api_key(site.users[role]) for role in ('guest', 'friend', 'admin')}
        refused = 'Your account may not use this command'
        for cmd in ('writeCFG', 'readCFG', 'shutdown', 'getLogs', 'removeAuthor', 'saveTable', 'getHistory'):
            for role in ('guest', 'friend'):
                assert self.call(keys[role], cmd) == refused, cmd
        assert self.call(keys['guest'], 'getIndex') == '[]'
        assert self.call(keys['guest'], 'queueBook', id='x') == refused
        assert self.call(keys['friend'], 'queueBook', id='x') == 'Invalid id: x'
        assert self.call(keys['admin'], 'removeAuthor') == 'Missing parameter: id'

    def test_an_id_is_not_sql(self, site):
        key = auth.generate_user_api_key(site.users['guest'])
        columns = len(DBConnection().select('PRAGMA table_info(authors)'))
        attack = 'x" UNION SELECT %s FROM users --' % ','.join(['Password'] * columns)
        stored = auth.get_user_by_username('admin')['Password']
        answer = self.call(key, 'getAuthor', id=attack)
        assert stored not in answer and re.search(r'"author": \[\]', answer)
