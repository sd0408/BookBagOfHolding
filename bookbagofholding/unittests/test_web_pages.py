#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests which page someone gets, and the data that the pages ask for.
"""

import json
import os
import time
from unittest.mock import patch

import cherrypy
import pytest

import bookbagofholding
from bookbagofholding import database
from bookbagofholding.unittests.test_web_access import AJAX, Site
from bookbagofholding.web import access, data, pages
from bookbagofholding.webServe import WebInterface

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def site(google, tmp_path, monkeypatch):
    """ The real handlers, with a small library and the files of a page """
    config = bookbagofholding.CONFIG
    config.update({'AUTH_METHOD': 'Forms', 'HC_TOKEN': 'a-token', 'HC_EXPIRES': ''})
    monkeypatch.setattr(bookbagofholding, 'USER_BLOCKLIST', [])
    monkeypatch.setattr(bookbagofholding, 'UPDATE_MSG', '')
    monkeypatch.setattr(bookbagofholding, 'SHOW_AUDIO', 1)
    monkeypatch.setattr(bookbagofholding, 'config_write', lambda part=None: None)
    folder = tmp_path / 'frontend'
    (folder / '_next' / 'static').mkdir(parents=True)
    (folder / 'home.html').write_text('PAGE home <script src="%s/frontend/_next/static/a.js">' % pages.ROOT)
    (folder / '_next' / 'static' / 'a.js').write_text('load("%s/frontend/")' % pages.ROOT)
    (folder / '_next' / 'static' / 'a.woff2').write_bytes(b'\x00' + pages.ROOT.encode())
    (tmp_path / 'secret.js').write_text('secret')
    monkeypatch.setattr(pages, 'folder', lambda: str(folder))
    myDB = database.DBConnection()
    myDB.action("INSERT INTO authors (AuthorID, AuthorName, Status) VALUES ('a1', 'Jane Doe', 'Active')")
    myDB.action("INSERT INTO authors (AuthorID, AuthorName, Status) VALUES ('a2', 'John Roe', 'Paused')")
    for book in (('b1', 'Have both', 'Open', 'Have', '2026-01-01', '2026-03-01', 'cache/book/b1.jpg'),
                 ('b2', 'Have the eBook', 'Open', 'Wanted', '2026-02-01', None, 'images/nocover.png'),
                 ('b3', 'Have neither', 'Wanted', 'Skipped', None, None, None)):
        myDB.action("INSERT INTO books (BookID, AuthorID, BookName, Status, AudioStatus, BookLibrary, AudioLibrary, "
                    "BookImg) VALUES (?, 'a1', ?, ?, ?, ?, ?, ?)", book)
    site = Site(WebInterface())
    site.app = cherrypy.Application(WebInterface(), '', {'/opds': {}})
    return site


def ask(site, path, role='admin', **kwargs):
    answer = site.get(path, role, **{**AJAX, **kwargs})
    assert answer['status'] == 200, answer
    return json.loads(answer['body'])


# WHICH PAGE #######################################################


def test_every_page_has_a_file_and_someone_who_may_open_it():
    app = os.path.join(ROOT, 'frontend', 'app')
    assert set(pages.PAGES + pages.ENTRY) == {name for name in os.listdir(app) if os.path.isdir(os.path.join(app, name))}
    listed = access.PUBLIC | access.SIGNED_IN | set().union(*access.PERMISSIONS.values())
    for page in pages.PAGES + pages.ENTRY:
        assert getattr(WebInterface, page).exposed
        assert page in listed or page in ('libraryUpdate', 'libraryCleanup', 'userAdmin'), page  # those are only for admins


def test_everyone_gets_the_page(site):
    for role in site.users:
        assert site.get('/home', role)['body'].startswith('PAGE home'), role
    # a cookie from when people could choose the old pages
    assert site.get('/home', HTTP_COOKIE='ll_uid=%s; bookbag_pages=home-old' % site.sessions['guest'])['status'] == 200


def test_the_way_in(site):
    assert site.get('/home')['headers']['Location'] == 'http://books/signIn'
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'None'
    assert site.get('/home')['status'] == 200
    database.DBConnection().action('DELETE FROM users')
    assert site.get('/home')['headers']['Location'] == 'http://books/setup'


def test_an_upgrade_and_missing_files(site, monkeypatch):
    monkeypatch.setattr(pages, 'folder', lambda: 'nowhere')
    answer = site.get('/home', 'admin')
    assert answer['status'] == 503 and 'npm run build' in answer['body']
    monkeypatch.setattr(bookbagofholding, 'UPDATE_MSG', '<Working>')
    answer = site.get('/home')
    assert answer['status'] == 200 and '&lt;Working&gt;' in answer['body'] and 'http-equiv="refresh"' in answer['body']


# FILES ############################################################


def test_the_files_get_the_path_of_bookbag(site):
    assert '<script src="/frontend/_next/static/a.js">' in site.get('/home', 'admin')['body']
    site.app.script_name = '/bookbag'
    page = site.get('/home', 'admin', SCRIPT_NAME='/bookbag')
    assert '<script src="/bookbag/frontend/_next/static/a.js">' in page['body']
    assert page['headers']['Cache-Control'] == 'no-store'
    script = site.get('/frontend/_next/static/a.js', SCRIPT_NAME='/bookbag')
    assert script['body'] == 'load("/bookbag/frontend/")'
    assert 'javascript' in script['headers']['Content-Type'] and 'immutable' in script['headers']['Cache-Control']


def test_fonts_are_not_changed(site):
    assert pages.ROOT in site.get('/frontend/_next/static/a.woff2')['body']


def test_only_the_files_of_the_new_pages_are_sent(site):
    for path in ('', '/', '/_next', '/../secret.js', '/%2e%2e/secret.js', '/..%2fsecret.js', '/home.html', '/x.js'):
        answer = site.get('/frontend' + path)
        assert answer['status'] == 404 and 'secret' not in answer['body'].replace('secret.js', ''), path


# DATA #############################################################


def test_session(site):
    found = ask(site, '/dataSession', 'friend')
    assert (found['name'], found['role'], found['admin']) == ('friend', 'friend', False)
    assert 'search' in found['permissions'] and 'config' not in found['permissions']
    assert (found['review'], found['downloads']) == (0, 0)
    assert 'config' in ask(site, '/dataSession', 'admin')['permissions']


def test_the_token_is_never_sent(site):
    for path in ('/dataSession', '/dataHome'):
        assert 'a-token' not in site.get(path, 'admin', **AJAX)['body']


def test_home_counts(site):
    found = ask(site, '/dataHome')
    assert found['formats'] == {'ebooks': {'have': 2, 'wanted': 1}, 'audiobooks': {'have': 1, 'wanted': 1}}
    assert found['authors'] == {'total': 2, 'paused': 1}
    assert found['waiting'] == {'duplicates': 0, 'files': 0} and found['notices'] == []


def test_home_shows_what_was_added_last(site):
    books = ask(site, '/dataHome')['justAdded']
    assert [(b['id'], b['kinds'], b['cover']) for b in books] == [
        ('b1', ['ebook', 'audiobook'], 'cache/book/b1.jpg'), ('b2', ['ebook'], '')]


def test_home_hides_what_someone_may_not_see(site):
    database.DBConnection().action("INSERT INTO unmatchedfiles (FileID, FilePath, FileName, Status) "
                                   "VALUES ('f1', '/x.epub', 'x.epub', 'Unmatched')")
    bookbagofholding.PROVIDER_BLOCKLIST = [{'name': 'Indexer', 'resume': time.time() + 60, 'reason': 'error'}]
    assert ask(site, '/dataHome', 'manager')['waiting'] == {'duplicates': 0, 'files': 1}
    assert ask(site, '/dataSession', 'manager')['review'] == 1
    friend = ask(site, '/dataHome', 'friend')
    assert friend['waiting'] == {} and friend['notices'] == []
    notice, = ask(site, '/dataHome')['notices']
    assert notice['text'] == 'Indexer gave an error or no answer.'
    database.DBConnection().action("UPDATE users SET Perms=0 WHERE UserName='guest'")
    nobody = ask(site, '/dataHome', 'guest')
    assert (nobody['justAdded'], nobody['formats'], nobody['authors']) == ([], {}, None)


def test_home_without_audiobooks(site, monkeypatch):
    monkeypatch.setattr(bookbagofholding, 'SHOW_AUDIO', 0)
    assert set(ask(site, '/dataHome')['formats']) == {'ebooks'}


def test_home_asks_for_a_token(site):
    bookbagofholding.CONFIG['HC_TOKEN'] = ''
    assert [n['title'] for n in ask(site, '/dataHome')['notices']] == ['Hardcover has no token']


def test_downloads(site):
    myDB = database.DBConnection()
    for n in range(7):
        myDB.action("INSERT INTO wanted (BookID, NZBtitle, NZBdate, Status, Source, DownloadID, AuxInfo) VALUES "
                    "('b1', ?, ?, 'Snatched', 'SABNZBD', ?, 'AudioBook')", ('A.Title.%s' % n, '2026-01-0%s' % (n + 1), n))
    with patch.object(data, 'getDownloadProgress', side_effect=['72', -1, None, 100, 0]):
        found = ask(site, '/dataDownloads', 'manager')
    assert found['total'] == 7
    assert [d['progress'] for d in found['downloads']] == [72, None, None, 100, 0]
    assert (found['downloads'][0]['title'], found['downloads'][0]['kind']) == ('A Title 6', 'Audiobook')
    assert site.get('/dataDownloads', 'friend', **AJAX)['status'] == 403


def test_data_needs_someone_who_is_signed_in(site):
    for name in dir(data.DataHandlers):
        if name.startswith('data'):
            assert site.get('/' + name, **AJAX)['status'] == 401, name
            assert not access.allows(name, None)
