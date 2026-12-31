#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests how people get in, and their profile, through the real handlers.
"""

import json
import time
from datetime import datetime
from unittest.mock import patch
from urllib.parse import urlencode

import pytest

import bookbagofholding
from bookbagofholding.database import DBConnection
from bookbagofholding.unittests.test_web_access import AJAX, PASSWORD
from bookbagofholding.unittests.test_web_books import ask, change, site  # noqa: F401
from bookbagofholding.unittests.test_web_settings import save_user
from bookbagofholding.web import auth, entry, pages

NEW = 'another-password'


@pytest.fixture
def door(site, monkeypatch):  # noqa: F811
    """ With the files of the new pages, and people who have an email """
    monkeypatch.setattr(entry, '_asked', [])
    monkeypatch.setattr(bookbagofholding, 'config_write', lambda part=None: None)
    bookbagofholding.CONFIG.update({'ASK_ACCOUNT': 1, 'ADMIN_EMAIL': '', 'API_ENABLED': 1, 'OPDS_ENABLED': 1,
                                    'OPDS_AUTHENTICATION': 0})
    for page in ('home', 'books', 'signIn', 'setup', 'forgotPassword', 'resetPassword', 'askAccess', 'profile'):
        (site.tmp / 'frontend' / (page + '.html')).write_text('NEW ' + page)
    DBConnection().action("UPDATE users SET Email=UserName || '@example.com'")
    return site


def user(name):
    return DBConnection().match('SELECT * FROM users WHERE UserName=?', (name,))


def no_users():
    DBConnection().action('DELETE FROM users')


def place(answer):
    assert answer['status'] == 303, answer
    return answer['headers']['Location'].replace('http://books/', '')


def post(site, name, /, **values):  # noqa: F811
    """ Without signing in. Returns the status, the answer and the session in the cookie """
    answer = site.get('/%s?%s' % (name, urlencode(values)), method='POST', **AJAX)
    cookie = answer['headers'].get('Set-Cookie', '')
    return answer['status'], json.loads(answer['body']), cookie


def sign_in(site, name='friend', password=PASSWORD, **more):  # noqa: F811
    return post(site, 'dataSignIn', username=name, password=password, **more)


# WHICH PAGE #######################################################


def test_home_leads_to_the_way_in(door):
    assert place(door.get('/home')) == 'signIn'
    assert place(door.get('/books?view=wanted&q=a b')) == 'home?to=books%3Fview%3Dwanted%26q%3Da+b'
    assert place(door.get('/home?to=books%3Fview%3Dwanted')) == 'signIn?to=books%3Fview%3Dwanted'
    assert door.get('/signIn')['body'] == 'NEW signIn'
    assert place(door.get('/signIn', 'guest')) == 'home'
    for page in ('forgotPassword', 'resetPassword', 'askAccess'):
        assert door.get('/' + page)['body'] == 'NEW ' + page
    no_users()
    assert place(door.get('/home')) == 'setup' == place(door.get('/signIn'))
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'None'
    assert place(door.get('/books')) == 'setup'
    assert door.get('/setup')['body'] == 'NEW setup'


def test_the_old_pages_for_getting_in(door):
    bookbagofholding.CONFIG['OLD_PAGES'] = 'signIn, setup, forgotPassword, resetPassword'
    assert 'action="user_login"' in door.get('/home')['body']
    assert 'action="user_login"' in door.get('/signIn')['body']
    assert 'Ask an admin' in door.get('/forgotPassword')['body']
    assert 'wrong or has expired' in door.get('/resetPassword?token=x')['body']
    no_users()
    assert 'action="setupComplete"' in door.get('/home')['body']


def test_someone_can_choose_the_old_page_before_signing_in(door):
    answer = door.get('/switchPage?page=signIn&version=old')
    assert place(answer) == 'signIn'
    old = door.get('/signIn', HTTP_COOKIE='%s=signIn-old' % pages.COOKIE)['body']
    assert 'action="user_login"' in old and 'switchPage?page=signIn&amp;version=new' in old


def test_pages_wait_for_an_upgrade(door, monkeypatch):
    monkeypatch.setattr(bookbagofholding, 'UPDATE_MSG', 'Working')
    for page in ('home', 'signIn', 'setup'):
        body = door.get('/' + page)['body']
        assert 'upgrade in progress' in body and 'Working' in body


# SIGN IN ##########################################################


@pytest.mark.parametrize('stay, hours', [('', 24), ('1', 720)])
def test_sign_in(door, stay, hours):
    status, answer, cookie = sign_in(door, stay=stay, to='books?view=wanted')
    assert status == 200 and answer == {'to': 'books?view=wanted'}
    # without a time, the browser forgets it when it closes
    assert ('Max-Age' in cookie) == bool(stay) and 'HttpOnly' in cookie and 'SameSite=Lax' in cookie
    session = cookie.split('ll_uid=')[1].split(';')[0]
    assert door.get('/home', HTTP_COOKIE='ll_uid=' + session)['body'] == 'NEW home'
    until = DBConnection().match("SELECT (julianday(ExpiresAt) - julianday('now')) * 24 AS hours FROM sessions "
                                 "WHERE SessionID=?", (session,))['hours']
    assert abs(until - hours) < 0.1
    assert user('friend')['LastLogin']


@pytest.mark.parametrize('address, safe', [
    ('books', 'books'), ('authorPage?AuthorID=hc:1&x=/y', 'authorPage?AuthorID=hc:1&x=/y'), ('', ''), (None, ''),
    ('//evil.example', ''), ('https://evil.example', ''), ('javascript:alert(1)', ''), ('/books', ''), ('books\\..', ''),
    ('books?a\n', ''), ('a.b', '')])
def test_only_pages_of_bookbag_come_after_signing_in(address, safe):
    assert entry.safe_address(address) == safe


def test_wrong_passwords(door):
    problems = {sign_in(door, name, 'wrong-password')[1]['message'] for name in ('friend', 'nobody')}
    assert problems == {'The user name or password is not right.'}
    assert sign_in(door, 'friend', '')[0] == 400
    for _ in range(3):
        assert sign_in(door, 'friend', 'wrong-password')[0] == 400
    status, answer, cookie = sign_in(door)
    assert status == 400 and 'an hour' in answer['message'] and not cookie
    # the old page counts the same tries
    assert 'blocked' in door.get('/user_login?username=friend&password=' + PASSWORD, method='POST')['body']


def test_sign_in_needs_accounts(door):
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'External'
    assert sign_in(door)[0] == 400


def test_an_old_password_gets_a_strong_hash(door):
    DBConnection().action("UPDATE users SET Password=?, PasswordAlgorithm='md5' WHERE UserName='friend'",
                          ('1c1d227ff040a011a273cb1ae0dc4ad9',))  # what an old version saved for PASSWORD
    assert sign_in(door)[0] == 200
    assert user('friend')['PasswordAlgorithm'] == 'bcrypt' and sign_in(door)[0] == 200


def test_signing_out_ends_the_session(door):
    assert place(door.get('/logout', 'friend')) == 'home'
    assert not auth.get_user_by_session(door.sessions['friend'])
    assert auth.get_user_by_session(door.sessions['guest'])


def test_changes_need_the_header(door):
    for name in ('dataSignIn', 'dataAskLink', 'dataAskAccount', 'dataNewPassword', 'dataMakeAdmin', 'dataPasswordFor'):
        assert door.get('/' + name, method='POST')['status'] == 405
        assert door.get('/' + name, **AJAX)['status'] == 405


def test_what_everyone_may_know(door):
    assert set(json.loads(door.get('/dataEntry')['body'])) == {'method', 'ask', 'contact', 'users', 'admin'}
    assert ask(door, 'dataEntry', role=None)['admin'] is False and ask(door, 'dataEntry')['admin'] is True


# PASSWORD LINKS ###################################################


def test_password_link(door):
    token = change(door, 'dataPasswordLink', id=door.users['friend'])['link'].split('=')[1]
    with patch('bookbagofholding.web.entry.logger') as logger:
        assert post(door, 'dataPasswordFor', token=token)[1] == {'username': 'friend'}
        assert 'at least 8' in post(door, 'dataNewPassword', token=token, password='short')[1]['message']
        status, _, cookie = post(door, 'dataNewPassword', token=token, password=NEW)
        assert token not in str(logger.mock_calls) and NEW not in str(logger.mock_calls)
    assert status == 200 and 'll_uid=' in cookie
    assert not auth.get_user_by_session(door.sessions['friend'])  # every other browser
    assert sign_in(door, password=NEW)[0] == 200
    # it works once
    assert post(door, 'dataPasswordFor', token=token)[1] == {'username': ''}
    assert 'too old' in post(door, 'dataNewPassword', token=token, password=NEW)[1]['message']


@pytest.mark.parametrize('expiry', ['2020-01-01 00:00:00', '', None])
def test_old_link(door, expiry):
    token = change(door, 'dataPasswordLink', id=door.users['friend'])['link'].split('=')[1]
    DBConnection().action('UPDATE users SET PasswordResetExpiry=?', (expiry,))
    for one in (token, '', 'x'):
        assert post(door, 'dataPasswordFor', token=one)[1] == {'username': ''}
        assert post(door, 'dataNewPassword', token=one, password=NEW)[0] == 400
    assert sign_in(door)[0] == 200


# QUESTIONS ########################################################


def questions(door):
    return ask(door, 'dataUsers')['questions']


def test_asking_for_a_link(door):
    same = [post(door, 'dataAskLink', username=name, email=email)[:2] for name, email in (
        ('Friend', 'FRIEND@example.com'), ('friend', 'other@example.com'), ('nobody', 'nobody@example.com'))]
    assert same == [(200, {'saved': True})] * 3
    found, = questions(door)
    assert (found['kind'], found['username'], found['userId']) == ('password', 'friend', door.users['friend'])
    assert ask(door, 'dataHome')['notices'][0]['link'] == 'userAdmin'
    assert not ask(door, 'dataHome', role='manager')['notices']
    change(door, 'dataPasswordLink', id=door.users['friend'])  # which answers it
    assert not questions(door)


def test_an_account_without_an_email(door):
    DBConnection().action("UPDATE users SET Email=NULL WHERE UserName='friend'")
    post(door, 'dataAskLink', username='friend', email='x@example.com')
    assert 'has no email' in questions(door)[0]['message']


def test_asking_for_an_account(door):
    values = {'username': 'jo', 'name': 'Jo  Doe', 'email': 'jo@example.com', 'message': 'Hello'}
    assert post(door, 'dataAskAccount', **values)[0] == 200
    assert post(door, 'dataAskAccount', **dict(values, message='Hello again'))[0] == 200
    found, = questions(door)
    assert (found['kind'], found['name'], found['message']) == ('account', 'Jo Doe', 'Hello again')
    change(door, 'dataForgetQuestion', id=found['id'])
    assert not questions(door)


def test_a_new_account_answers_its_question(door):
    post(door, 'dataAskAccount', username='jo', name='Jo', email='jo@example.com')
    question = str(questions(door)[0]['id'])
    save_user(door, status=400, username='friend', role='friend', question=question)
    assert questions(door)
    save_user(door, username='jo', role='friend', question=question)
    assert not questions(door)


@pytest.mark.parametrize('wrong', [{'username': ''}, {'name': ''}, {'email': 'jo'}])
def test_an_incomplete_question(door, wrong):
    values = {'username': 'jo', 'name': 'Jo', 'email': 'jo@example.com', **wrong}
    assert post(door, 'dataAskAccount', **values)[0] == 400 and not questions(door)


def test_admins_can_switch_off_questions(door):
    bookbagofholding.CONFIG['ASK_ACCOUNT'] = 0
    assert post(door, 'dataAskAccount', username='jo', name='Jo', email='jo@example.com')[0] == 400
    assert place(door.get('/askAccess')) == 'home' and ask(door, 'dataEntry', role=None)['ask'] is False


def test_nobody_can_fill_the_disk(door, monkeypatch):
    def send(n):
        return post(door, 'dataAskAccount', username='jo%s' % n, name='J' * 5000, email='jo@example.com',
                    message='x' * 3000)[0]
    assert [send(n) for n in range(4)] == [200, 200, 200, 400]
    assert len(questions(door)[0]['message']) == 1000 and len(questions(door)[0]['name']) == 100
    monkeypatch.setattr(entry, 'QUESTIONS_KEPT', 4)
    monkeypatch.setattr(entry, 'QUESTIONS_EACH', 99)
    assert [send(n) for n in range(4, 7)] == [200] * 3 and len(questions(door)) == 4


def test_only_admins_see_questions(door):
    for role in ('manager', 'friend', None):
        for name in ('dataUsers', 'dataForgetQuestion'):
            assert door.get('/' + name, role, method='POST', **AJAX)['status'] in (401, 403)


# SETUP ############################################################


def test_first_account(door):
    no_users()
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'None'
    assert ask(door, 'dataEntry', role=None) == {'method': 'None', 'ask': True, 'contact': '', 'users': False, 'admin': False}
    for values in ({'username': 'ab', 'password': NEW}, {'username': 'owner', 'password': 'with space'}):
        assert post(door, 'dataMakeAdmin', **values)[0] == 400
    status, _, cookie = post(door, 'dataMakeAdmin', username=' owner ', password=NEW)
    assert status == 200 and bookbagofholding.CONFIG['AUTH_METHOD'] == 'Forms'
    assert user('owner')['Role'] == 'admin' and user('owner')['Perms'] == auth.PERM_ADMIN
    door.sessions['owner'] = cookie.split('ll_uid=')[1].split(';')[0]
    assert ask(door, 'dataEntry', role='owner')['admin'] is True
    assert door.get('/setup', 'owner')['body'] == 'NEW setup'
    # only once
    assert 'already' in post(door, 'dataMakeAdmin', username='other', password=NEW)[1]['message']
    assert not user('other')


def test_what_is_in_a_folder(door):
    folder = door.tmp / 'found'
    for name in ('a/1.mp3', 'a/2.mp3', 'b/1.MP3', 'c/x.epub', 'c/x.jpg'):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text('x')
    for kind, found in (('ebook', 1), ('audiobook', 2), ('downloads', 0)):
        assert change(door, 'dataLookIn', kind=kind, path=str(folder)) == {'problem': '', 'found': found, 'more': False}
    both = '%s, %s' % (folder / 'a', folder / 'b')
    assert not change(door, 'dataLookIn', kind='downloads', path=both)['problem']
    assert 'can not find' in change(door, 'dataLookIn', kind='downloads', path=both + 'x')['problem']
    assert 'can not find' in change(door, 'dataLookIn', kind='ebook', path=str(folder / 'no'))['problem']
    assert change(door, 'dataLookIn', status=400, kind='ebook', path='  ')
    change(door, 'dataLookIn', role='manager', status=403, path='/')


def test_a_slow_disk_does_not_hold_up_the_setup(door, monkeypatch):
    monkeypatch.setattr(entry, 'LOOK_FOR', -1)
    assert change(door, 'dataLookIn', kind='ebook', path=str(door.tmp))['more'] is True


# PROFILE ##########################################################


def test_profile(door):
    auth.create_session(door.users['friend'], '10.0.0.9', 'Firefox')
    found = ask(door, 'dataProfile', role='friend')
    assert found['account'] == {'id': door.users['friend'], 'username': 'friend', 'name': 'friend',
                                'email': 'friend@example.com', 'bookType': ''}
    assert found['bookTypes'] == ['epub', 'mobi', 'pdf'] and found['catalog'] == 'own' and found['key'] is False
    assert sorted((one['here'], one['browser']) for one in found['sessions']) == [(False, 'Firefox'), (True, '')]
    assert all(abs(one['started'] - time.time()) < 60 for one in found['sessions'])
    text = json.dumps(found)
    assert door.sessions['friend'] not in text and user('friend')['Password'] not in text


def test_change_details(door):
    answer = change(door, 'dataSaveProfile', role='friend', username='pal', name='A  Pal', email='pal@example.com',
                    bookType='mobi')
    assert answer['account'] == {'id': door.users['friend'], 'username': 'pal', 'name': 'A Pal',
                                 'email': 'pal@example.com', 'bookType': 'mobi'}
    assert user('pal')['Role'] == 'friend'
    for wrong in ({'username': ''}, {'username': 'ADMIN'}, {'email': 'x'}, {'bookType': 'exe'}):
        change(door, 'dataSaveProfile', role='friend', status=400, **{'username': 'pal', **wrong})
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'External'
    bookbagofholding.CONFIG['AUTH_HEADER'] = 'X-User'
    answer = door.get('/dataSaveProfile?username=other', method='POST', **AJAX, HTTP_X_USER='pal')
    assert answer['status'] == 400 and user('pal')


def test_change_password(door):
    other = auth.create_session(door.users['friend'])
    assert 'current' in change(door, 'dataChangePassword', role='friend', status=400, current='x', password=NEW)['message']
    change(door, 'dataChangePassword', role='friend', status=400, current=PASSWORD, password='short')
    answer = change(door, 'dataChangePassword', role='friend', current=PASSWORD, password=NEW)
    assert [one['here'] for one in answer['sessions']] == [True] and not auth.get_user_by_session(other)
    assert sign_in(door, password=NEW)[0] == 200
    for _ in range(5):
        change(door, 'dataChangePassword', role='friend', status=400, current='x', password=NEW)
    assert 'hour' in change(door, 'dataChangePassword', role='friend', status=400, current=NEW, password=NEW)['message']


def test_own_key(door):
    key = change(door, 'dataOwnKey', role='friend', action='new')['key']
    assert auth.get_user_by_api_key(key)['UserName'] == 'friend'
    found = ask(door, 'dataProfile', role='friend')
    assert found['key'] is True and key not in json.dumps(found)
    change(door, 'dataOwnKey', role='friend', action='remove')
    assert not auth.get_user_by_api_key(key)
    change(door, 'dataOwnKey', role='friend', status=400, action='x')


def test_sign_out_elsewhere(door):
    others = [auth.create_session(door.users['friend']) for _ in range(3)]
    found = ask(door, 'dataProfile', role='friend')['sessions']
    here = next(one['id'] for one in found if one['here'])
    change(door, 'dataSignOut', role='friend', status=400, session=here)
    change(door, 'dataSignOut', role='guest', status=400, session=next(one['id'] for one in found if not one['here']))
    away = next(one['id'] for one in found if not one['here'])
    assert len(change(door, 'dataSignOut', role='friend', session=away)['sessions']) == 3
    assert len(change(door, 'dataSignOut', role='friend', session='others')['sessions']) == 1
    assert not any(auth.get_user_by_session(one) for one in others) and auth.get_user_by_session(door.sessions['guest'])


def test_nobody_has_an_account(door):
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'None'
    assert ask(door, 'dataProfile', role=None) == {'account': None}
    assert change(door, 'dataSaveProfile', role=None, status=400, username='x')


def test_sessions_end_on_time(door):
    session = auth.create_session(door.users['friend'], hours=1)
    assert auth.get_user_by_session(session)
    DBConnection().action("UPDATE sessions SET ExpiresAt=datetime('now', '-1 minute') WHERE SessionID=?", (session,))
    assert not auth.get_user_by_session(session)
    auth.extend_session(session)
    assert auth.get_user_by_session(session)
    assert datetime.fromisoformat(DBConnection().match('SELECT CreatedAt FROM sessions')['CreatedAt'])
