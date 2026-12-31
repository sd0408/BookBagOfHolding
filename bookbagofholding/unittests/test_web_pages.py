#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests the switch between the old and the new version of a page, and the data that the new pages ask for.
"""

import json
import time
from unittest.mock import patch

import cherrypy
import pytest

import bookbagofholding
from bookbagofholding import database
from bookbagofholding.unittests.test_web_access import AJAX, Site
from bookbagofholding.web import access, data, pages
from bookbagofholding.webServe import WebInterface

POST = dict(AJAX, method='POST')


@pytest.fixture
def site(google, tmp_path, monkeypatch):
    """ The real handlers, with a small library and the files of a new page """
    config = bookbagofholding.CONFIG
    config.update({'AUTH_METHOD': 'Forms', 'OLD_PAGES': '', 'HC_TOKEN': 'a-token', 'HC_EXPIRES': ''})
    monkeypatch.setattr(bookbagofholding, 'USER_BLOCKLIST', [])
    monkeypatch.setattr(bookbagofholding, 'UPDATE_MSG', '')
    monkeypatch.setattr(bookbagofholding, 'SHOW_AUDIO', 1)
    monkeypatch.setattr(bookbagofholding, 'config_write', lambda part=None: None)
    folder = tmp_path / 'frontend'
    (folder / '_next' / 'static').mkdir(parents=True)
    for page in ('home', 'pageVersions'):
        (folder / (page + '.html')).write_text('NEW %s <script src="%s/frontend/_next/static/a.js">' % (page, pages.ROOT))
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


def cookie(site, role, choice):
    return {'HTTP_COOKIE': 'll_uid=%s; %s=%s' % (site.sessions[role], pages.COOKIE, choice)}


def is_new(answer):
    return answer['body'].startswith('NEW home')


# SWITCH ###########################################################


def test_every_page_starts_with_the_new_version(site):
    assert bookbagofholding.CONFIG_DEFINITIONS['OLD_PAGES'][2] == ''
    for role in site.users:
        assert is_new(site.get('/home', role)), role


def test_the_admin_sets_a_page_back_for_everyone(site):
    answer = ask(site, '/dataSetPage?name=home&version=old', **POST)
    assert answer['pages'][0] == {'name': 'home', 'title': 'Home', 'new': False, 'ready': True}
    assert all(page['new'] for page in answer['pages'][1:])
    assert bookbagofholding.CONFIG['OLD_PAGES'] == 'home'
    for role in site.users:
        assert not is_new(site.get('/home', role)), role
    assert ask(site, '/dataSetPage?name=home&version=new', **POST)['pages'][0]['new'] is True
    assert bookbagofholding.CONFIG['OLD_PAGES'] == ''
    assert is_new(site.get('/home', 'guest'))


def test_setting_one_page_back_leaves_the_others(site, monkeypatch):
    monkeypatch.setattr(pages, 'PAGES', {'home': 'Home', 'books': 'Books'})
    pages.set_default('books', pages.OLD)
    assert pages.switched_on() == ['home']
    pages.set_default('home', pages.OLD)
    pages.set_default('books', pages.NEW)
    assert pages.switched_on() == ['books']


def test_only_admins_can_switch_a_page_for_everyone(site):
    for role in ('manager', 'friend', 'guest', 'readonly'):
        assert site.get('/dataSetPage?name=home&version=old', role, **POST)['status'] == 403
        assert site.get('/dataPages', role, **AJAX)['status'] == 403
        assert site.get('/pageVersions', role)['status'] == 303
    assert bookbagofholding.CONFIG['OLD_PAGES'] == ''
    assert site.get('/pageVersions', 'admin')['body'].startswith('NEW pageVersions')


def test_another_website_cannot_switch_a_page(site):
    for request in ({'method': 'POST'}, dict(AJAX, method='GET')):
        assert site.get('/dataSetPage?name=home&version=old', 'admin', **request)['status'] == 405
    assert bookbagofholding.CONFIG['OLD_PAGES'] == ''


def test_wrong_names_are_refused(site):
    for query in ('name=profile&version=new', 'name=home&version=newer', ''):
        assert site.get('/dataSetPage?' + query, 'admin', **POST)['status'] == 400
    assert site.get('/switchPage?page=//evil.example&version=new', 'admin')['status'] == 404


def test_everyone_can_go_back_to_the_old_version(site):
    answer = site.get('/switchPage?page=home&version=old&x=1%202', 'guest')
    assert (answer['status'], answer['headers']['Location']) == (303, 'http://books/home?x=1+2')
    assert 'bookbag_pages=home-old' in answer['headers']['Set-Cookie']
    assert not is_new(site.get('/home', **cookie(site, 'guest', 'home-old')))
    assert is_new(site.get('/home', 'manager'))


def test_only_admins_can_open_a_new_page_that_is_set_back(site):
    bookbagofholding.CONFIG['OLD_PAGES'] = 'home'
    assert is_new(site.get('/home', **cookie(site, 'admin', 'home-new')))
    assert not is_new(site.get('/home', **cookie(site, 'manager', 'home-new')))


def test_a_choice_like_the_default_is_forgotten(site):
    answer = site.get('/switchPage?page=home&version=new', **cookie(site, 'guest', 'home-old'))
    assert 'Max-Age=0' in answer['headers']['Set-Cookie']


def test_strange_cookies_do_no_harm(site):
    for value in ('x', 'home', 'home-', 'other-new', '-.-', 'home-newer.home'):
        assert is_new(site.get('/home', **cookie(site, 'admin', value)))


def test_the_old_page_links_to_the_new_one(site):
    link = 'switchPage?page=home&amp;version=new'
    assert link in site.get('/home', **cookie(site, 'manager', 'home-old'))['body']
    assert 'switchPage' not in site.get('/authors', 'admin')['body']  # has no new version
    bookbagofholding.CONFIG['OLD_PAGES'] = 'home'
    assert link in site.get('/home', 'admin')['body']
    assert 'switchPage' not in site.get('/home', 'manager')['body']


def test_without_the_files_the_old_page_is_shown(site, tmp_path, monkeypatch):
    monkeypatch.setattr(pages, 'folder', lambda: str(tmp_path / 'nothing'))
    body = site.get('/home', 'admin')['body']
    assert 'll-sidebar' in body and 'switchPage' not in body
    assert site.get('/dataSetPage?name=home&version=new', 'admin', **POST)['status'] == 409
    assert site.get('/pageVersions', 'admin')['headers']['Location'].endswith('/config')


def test_someone_who_is_not_signed_in_gets_the_sign_in_page(site):
    assert 'name="password"' in site.get('/home')['body']


def test_the_setup_comes_first(site):
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'None'
    assert is_new(site.get('/home'))
    database.DBConnection().action('DELETE FROM users')
    assert 'Initial Setup' in site.get('/home')['body']


def test_every_page_with_a_switch_has_a_handler():
    for page in pages.PAGES:
        handler = getattr(WebInterface, page)
        assert handler.exposed and handler.__wrapped__, page  # from @switchable
        listed = access.PUBLIC | access.SIGNED_IN | set().union(*access.PERMISSIONS.values())
        assert page in listed or page in ('libraryUpdate', 'libraryCleanup', 'userAdmin'), page  # those are only for admins


def test_the_switch_is_saved(tmp_path, monkeypatch):
    """ Settings that are not on the settings page are normally not written """
    import configparser
    parser = configparser.RawConfigParser()
    for key, (_, section, default) in bookbagofholding.CONFIG_DEFINITIONS.items():
        if not parser.has_section(section):
            parser.add_section(section)
        parser.set(section, key.lower(), default)
    monkeypatch.setattr(bookbagofholding, 'CFG', parser, raising=False)
    monkeypatch.setattr(bookbagofholding, 'CONFIGFILE', str(tmp_path / 'config.ini'))
    monkeypatch.setattr(bookbagofholding, 'CONFIG', {
        key: default for key, (_, _, default) in bookbagofholding.CONFIG_DEFINITIONS.items()})
    for name in ('NEWZNAB_PROV', 'TORZNAB_PROV', 'RSS_PROV'):
        monkeypatch.setattr(bookbagofholding, name, [])
    with patch('bookbagofholding.database.DBConnection'):
        pages.set_default('home', pages.OLD)
    assert bookbagofholding.CONFIG['OLD_PAGES'] == 'home'
    assert 'old_pages = home' in (tmp_path / 'config.ini').read_text()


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
    for path in ('/dataSession', '/dataHome', '/dataPages'):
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
