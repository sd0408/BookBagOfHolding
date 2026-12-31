#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests the Settings pages through the real handlers, with a real config.ini.
"""

import configparser
import io
import json
import time
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import pytest

import bookbagofholding
from bookbagofholding import logger, providers
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import google as google_books, hardcover
from bookbagofholding.unittests.test_web_access import AJAX
from bookbagofholding.unittests.test_web_books import ask, change, site  # noqa: F401
from bookbagofholding.web import care, settings, system

INDEXER = {'type': 'newznab', 'name': 'One', 'host': 'http://one', 'key': 'secret-key', 'enabled': True,
           'kinds': ['ebook', 'audiobook'], 'order': '1', 'limit': '500'}


@pytest.fixture
def pages(site, monkeypatch):  # noqa: F811
    config = configparser.RawConfigParser()
    for key, (_, section, default) in bookbagofholding.CONFIG_DEFINITIONS.items():
        if not config.has_section(section):
            config.add_section(section)
        config.set(section, key.lower(), str(default))
    monkeypatch.setattr(bookbagofholding, 'CFG', config)
    monkeypatch.setattr(bookbagofholding, 'CONFIGFILE', str(site.tmp / 'config.ini'))
    monkeypatch.setattr(bookbagofholding, 'SCHED', Mock(get_job=Mock(return_value=None)))
    monkeypatch.setattr(bookbagofholding, 'JOB_TIMES', {})
    monkeypatch.setattr(bookbagofholding, 'LOGLIST', [])
    monkeypatch.setattr(bookbagofholding, 'LOGLEVEL', 1)
    monkeypatch.setattr(bookbagofholding, 'DATADIR', str(site.tmp))
    monkeypatch.setattr(settings, '_restart', set())
    for name in ('NEWZNAB_PROV', 'TORZNAB_PROV', 'RSS_PROV', 'PROVIDER_BLOCKLIST'):
        monkeypatch.setattr(bookbagofholding, name, [])
    bookbagofholding.add_newz_slot()
    bookbagofholding.add_torz_slot()
    bookbagofholding.add_rss_slot()
    bookbagofholding.CONFIG['NZBGET_PORT'] = 0
    return site


def saved(section, key):
    """ What config.ini says, as it is after a restart """
    config = configparser.RawConfigParser()
    config.read(bookbagofholding.CONFIGFILE)
    return config.get(section, key)


def save(site, section, status=200, /, role='admin', **values):  # noqa: F811
    return change(site, 'dataSaveSettings', role, status, section=section, values=json.dumps(values))


def field(answer, key):
    return next(f for s in answer['sections'] for g in s['groups'] for f in g['fields'] if f['key'] == key)


# SETTINGS #########################################################


def test_every_setting_exists():
    assert set(settings.FIELDS) | settings.SWITCHES <= set(bookbagofholding.CONFIG_DEFINITIONS)
    # config_write puts the old value back for these
    assert not (set(settings.FIELDS) | settings.SWITCHES) & set(bookbagofholding.CONFIG_NONWEB)


def test_settings_never_show_secrets(pages):
    secrets = [key for key, (_, f) in settings.FIELDS.items() if f['kind'] in ('secret', 'key')]
    assert {'HC_TOKEN', 'GB_API', 'SAB_API', 'SAB_PASS', 'HTTP_PASS', 'OPDS_PASSWORD', 'API_KEY', 'CALIBRE_PASS',
            'LT_DEVKEY'} <= set(secrets)
    assert {key for key in settings.FIELDS if key.endswith(('_PASS', '_PASSWORD', '_KEY', '_TOKEN'))} - {'HTTPS_KEY'} <= set(secrets)
    for key in secrets:
        bookbagofholding.CONFIG[key] = 'do-not-show-' + key
    text = json.dumps(ask(pages, 'dataSettings'))
    assert 'do-not-show' not in text and '"saved": true' in text


def test_save_changes_only_one_section(pages):
    bookbagofholding.CONFIG.update({'SAB_API': 'a key', 'HTTP_USER': 'kept', 'SSL_VERIFY': 1})
    answer = save(pages, 'filters', DLOAD_RATIO='85', EBOOK_TYPE='.EPUB,  mobi,', BLACKLIST_FAILED='')
    assert field(answer, 'EBOOK_TYPE')['value'] == 'epub, mobi' and field(answer, 'BLACKLIST_FAILED')['value'] == ''
    assert saved('General', 'dload_ratio') == '85' and saved('General', 'ebook_type') == 'epub, mobi'
    assert saved('SABnzbd', 'sab_api') == 'a key' and saved('General', 'http_user') == 'kept'
    assert bookbagofholding.CONFIG['SSL_VERIFY'] == 1
    assert 'no such setting' in save(pages, 'filters', 400, SAB_API='x')['message']
    assert 'no such section' in save(pages, 'nothing', 400, SAB_API='x')['message']


@pytest.mark.parametrize('section, values, message', [
    ('filters', {'DLOAD_RATIO': '101'}, 'Lowest score to download: Enter a number from 0 to 100.'),
    ('filters', {'DLOAD_RATIO': 'many'}, 'whole number'),
    ('filters', {'EBOOK_TYPE': ' , '}, 'at least one type'),
    ('filters', {'REJECT_MINSIZE': '9', 'REJECT_MAXSIZE': '5'}, 'smallest eBook'),
    ('general', {'HTTP_PORT': '5'}, 'Port'),
    ('general', {'HTTP_ROOT': '/<x>'}, 'letters'),
    ('general', {'HTTPS_ENABLED': '1', 'HTTPS_CERT': '/nothing'}, 'certificate'),
    ('general', {'HTTP_HOST': 'a\n[General]'}, 'one line'),
    ('names', {'AUDIOBOOK_DEST_FILE': '$Title'}, 'the part'),
    ('names', {'EBOOK_DEST_FILE': '$Author'}, 'the title'),
    ('new', {'NEWBOOK_STATUS': 'Later'}, 'no such choice'),
    ('sources', {'SOURCE_ORDER': 'nothing'}, 'at least one book source'),
    ('sources', {'HC_TOKEN': 'two words'}, 'not a Hardcover token'),
    ('sources', {'GB_COUNTRY': 'USA'}, 'two letters'),
    ('access', {'API_KEY': 'mine'}, 'new API key'),
    ('access', {'OPDS_AUTHENTICATION': '1'}, 'for the catalog'),
])
def test_wrong_settings_change_nothing(pages, section, values, message):
    before = dict(bookbagofholding.CONFIG)
    assert message in save(pages, section, 400, **values)['message']
    assert bookbagofholding.CONFIG == before


def test_secrets_stay_until_someone_removes_them(pages):
    bookbagofholding.CONFIG['HC_TOKEN'] = 'old'
    save(pages, 'sources', HC_TOKEN='', GB_LIMIT='500')
    assert bookbagofholding.CONFIG['HC_TOKEN'] == 'old'
    save(pages, 'sources', HC_TOKEN='Bearer new-token')
    assert bookbagofholding.CONFIG['HC_TOKEN'] == 'new-token' and bookbagofholding.CONFIG['HC_EXPIRES']
    save(pages, 'sources', HC_TOKEN=None)
    assert bookbagofholding.CONFIG['HC_TOKEN'] == '' == bookbagofholding.CONFIG['HC_EXPIRES']
    assert 'new-token' not in str(bookbagofholding.LOGLIST)


def test_restart_is_only_asked_for_when_needed(pages):
    assert save(pages, 'general', LOGLIMIT='600')['restart'] == []
    assert save(pages, 'general', HTTP_PORT='5300', HTTP_ROOT='bookbag/')['restart'] == ['Path', 'Port']
    assert bookbagofholding.CONFIG['HTTP_ROOT'] == '/bookbag'
    assert save(pages, 'general', LOGSIZE='300') and bookbagofholding.CONFIG['LOGSIZE'] == 300 * 1024


def test_schedules_only_restart_after_a_change(pages):
    with patch('bookbagofholding.scheduleJob') as schedule:
        save(pages, 'filters', DLOAD_RATIO='81')
        schedule.assert_not_called()
        save(pages, 'schedules', SCAN_INTERVAL='30')
        schedule.assert_called_once_with('Restart', 'PostProcessor')


def test_who_may_change_settings(pages):
    for name in ('dataSettings', 'dataProviders', 'dataSchedules', 'dataStatus', 'dataUsers', 'dataLogs'):
        for role in ('manager', 'friend'):
            ask(pages, name, role, status=403)
    for name in ('dataSaveSettings', 'dataSaveUser', 'dataPasswordLink', 'dataApiKey', 'dataSaveProvider', 'dataClearLogs'):
        change(pages, name, 'manager', status=403)
        assert pages.get('/' + name, 'admin', **AJAX)['status'] == 405  # not with a link
    # someone who may only change settings can't make themselves an admin with them
    DBConnection().action("UPDATE users SET Perms=Perms|1 WHERE Role='friend'")
    assert 'access' not in [s['name'] for s in ask(pages, 'dataSettings', 'friend')['sections']]
    save(pages, 'access', 400, role='friend', AUTH_METHOD='None')
    change(pages, 'dataApiKey', 'friend', status=403, action='show')


# SIGNING IN #######################################################


def test_nobody_gets_locked_out(pages):
    assert 'browser prompt first' in save(pages, 'access', 400, AUTH_METHOD='Basic')['message']
    assert 'did not send' in save(pages, 'access', 400, AUTH_METHOD='External')['message']
    DBConnection().action("UPDATE users SET Role='friend', Perms=5856")
    bookbagofholding.CONFIG['AUTH_METHOD'] = 'None'
    assert 'Add a user who is an admin' in save(pages, 'access', 400, AUTH_METHOD='Forms')['message']
    assert bookbagofholding.CONFIG['AUTH_METHOD'] == 'None'


def test_the_browser_prompt_works_at_once(pages):
    """ CherryPy only asks for the password if it was there at the start, and everyone was an admin until then """
    save(pages, 'access', AUTH_METHOD='Basic', HTTP_USER='someone', HTTP_PASS='a password')
    for name in ('/dataSettings', '/home', '/opds'):
        assert pages.get(name, **AJAX)['status'] == 401, name
    from base64 import b64encode
    right = {'HTTP_AUTHORIZATION': 'Basic ' + b64encode(b'someone:a password').decode()}
    wrong = {'HTTP_AUTHORIZATION': 'Basic ' + b64encode(b'someone:else').decode()}
    assert pages.get('/dataSettings', **AJAX, **right)['status'] == 200
    assert pages.get('/dataSettings', **AJAX, **wrong)['status'] == 401


def test_api_key(pages):
    key = change(pages, 'dataApiKey', action='new')['key']
    assert len(key) == 32 and saved('General', 'api_key') == key
    assert change(pages, 'dataApiKey', action='show')['key'] == key
    change(pages, 'dataApiKey', status=400)


# TESTS OF WHAT ISN'T SAVED ########################################


def test_download_app(pages):
    seen = []

    def check(message):
        def answer():
            seen.append((bookbagofholding.CONFIG['SAB_HOST'], bookbagofholding.CONFIG['SAB_API']))
            return message
        return answer
    bookbagofholding.CONFIG['SAB_API'] = 'saved'
    values = json.dumps({'SAB_HOST': 'new', 'SAB_API': ''})
    with patch.dict(settings.APPS, sabnzbd=check('SABnzbd connection successful')):
        assert change(pages, 'dataTestApp', app='sabnzbd', values=values) == {'works': True, 'message': 'SABnzbd connection successful'}
    with patch.dict(settings.APPS, sabnzbd=check('Connection FAILED\nCheck debug log')):
        assert not change(pages, 'dataTestApp', app='sabnzbd', values=values)['works']
    assert seen == [('new', 'saved')] * 2 and bookbagofholding.CONFIG['SAB_HOST'] == ''
    change(pages, 'dataTestApp', status=400, app='nothing')


def test_watched_folder(pages):
    answer = change(pages, 'dataTestApp', app='nzbfolder', values=json.dumps({'NZB_BLACKHOLEDIR': str(pages.tmp)}))
    assert answer['works']
    answer = change(pages, 'dataTestApp', app='nzbfolder', values=json.dumps({'NZB_BLACKHOLEDIR': '/nothing'}))
    assert answer == {'works': False, 'message': 'Bookbag can not find this folder.'}


def test_sources(pages):
    with patch.object(hardcover, 'test_token', return_value=(True, 'Hardcover accepted the token.')) as test:
        assert change(pages, 'dataTestSource', source='hardcover', values='{"HC_TOKEN": "abc"}')['works']
        test.assert_called_once_with('abc')
    assert bookbagofholding.CONFIG['HC_TOKEN'] == ''
    states = {source['name']: source['state'] for source in ask(pages, 'dataSettings')['sources']}
    assert states == {'hardcover': 'unset', 'openlibrary': 'ready', 'google': 'ready'}
    change(pages, 'dataTestSource', status=400, source='x')


def test_folders_and_names(pages):
    answer = change(pages, 'dataCheckFolders', values=json.dumps({'paths': [str(pages.tmp), '/nothing']}))
    assert answer['problems'] == {str(pages.tmp): '', '/nothing': 'Bookbag can not find this folder.'}
    names = change(pages, 'dataNames', values=json.dumps({'EBOOK_DEST_FILE': '$Title'}))
    assert names == {'EBOOK_DEST_FOLDER': 'J.R.R. Tolkien/The Fellowship of the Ring', 'EBOOK_DEST_FILE': 'The Fellowship of the Ring.epub',
                     'AUDIOBOOK_DEST_FILE': 'J.R.R. Tolkien - The Fellowship of the Ring Part 01 of 12.mp3'}
    change(pages, 'dataNames', status=400, values='[')


# SEARCH PROVIDERS #################################################


def provider(site, status=200, id='', was='', **values):  # noqa: F811
    return change(site, 'dataSaveProvider', status=status, id=id, was=was, values=json.dumps({**INDEXER, **values}))


def test_add_and_change_providers(pages):
    found = provider(pages)['providers'][0]
    assert (found['id'], found['saved'], found['limit'], found['kinds']) == ('Newznab0', True, 500, ['audiobook', 'ebook'])
    assert 'secret-key' not in json.dumps(ask(pages, 'dataProviders'))
    assert saved('Newznab0', 'api') == 'secret-key'
    assert 'already' in provider(pages, 400, host='http://ONE/')['message']
    provider(pages, host='http://two', name='Two', key='')

    provider(pages, id='Newznab0', was='http://one', key='', kinds=['ebook'], enabled=False)
    first = bookbagofholding.NEWZNAB_PROV[0]
    assert (first['API'], first['DLTYPES'], first['ENABLED']) == ('secret-key', 'E', False)
    provider(pages, id='Newznab0', was='http://one', key=None)
    assert saved('Newznab0', 'api') == ''
    for wrong in ({'host': ''}, {'kinds': []}, {'limit': '-1'}, {'type': 'other'}):
        provider(pages, 400, **{'host': 'http://three', **wrong})

    left = change(pages, 'dataRemoveProvider', id='Newznab0', was='http://one')['providers']
    assert [(p['id'], p['name']) for p in left] == [('Newznab0', 'Two')]
    # the names moved up, so this would change the wrong one
    assert 'Load the page again' in provider(pages, 400, id='Newznab0', was='http://one')['message']


def test_a_switched_off_provider_stays_off(pages):
    """ Saving one provider read the others from the file, where a switch is the text "False" """
    provider(pages, enabled=False)
    provider(pages, host='http://two')
    bookbagofholding.CFG.set('Newznab0', 'ENABLED', 'False')
    bookbagofholding.config_write('Newznab1')
    assert [bool(p['ENABLED']) for p in bookbagofholding.NEWZNAB_PROV] == [False, True, False]


def test_sites_and_feeds(pages):
    sites = ask(pages, 'dataProviders')['sites']
    assert len(sites) == 8
    answer = provider(pages, id='GEN', host='libgen.example', kinds=['ebook'], path='search.php')
    assert [p['id'] for p in answer['providers']] == ['GEN'] and saved('GEN', 'gen_host') == 'libgen.example'
    assert bookbagofholding.CONFIG['GEN_DLTYPES'] == 'E,M'  # the page does not show magazines
    assert change(pages, 'dataRemoveProvider', id='GEN')['providers'] == []
    assert provider(pages, type='rss', host='http://feed')['providers'][0]['type'] == 'rss'
    assert saved('RSS_0', 'host') == 'http://feed'


def test_test_a_provider_that_is_not_saved(pages):
    with patch.object(providers, 'NewzNabPlus', return_value=(True, '')) as search, \
            patch.object(providers, 'fetchURL', return_value=('no', False)):
        answer = change(pages, 'dataTestProvider', values=json.dumps(INDEXER))
    assert answer['works'] and search.call_args[0][1]['HOST'] == 'http://one'
    with patch.object(providers, 'RSS', return_value=False):
        assert not change(pages, 'dataTestProvider', values=json.dumps({**INDEXER, 'type': 'rss'}))['works']
    with patch.object(providers, 'TPB', side_effect=lambda *a, **k: bookbagofholding.CONFIG['TPB_HOST'] == 'http://one'):
        assert change(pages, 'dataTestProvider', id='TPB', values=json.dumps(INDEXER))['works']
    assert ask(pages, 'dataProviders')['providers'] == [] and bookbagofholding.CONFIG['TPB_HOST'] != 'http://one'


def test_paused_provider(pages):
    provider(pages)
    providers.BlockProvider('http://one', 'no answer')
    pause = ask(pages, 'dataProviders')['providers'][0]['pause']
    assert pause['reason'] == 'no answer' and pause['until'] > time.time()
    assert change(pages, 'dataUnpauseProviders', id='Newznab0')['providers'][0]['pause'] is None


# USERS ############################################################


def save_user(site, status=200, **values):  # noqa: F811
    """ change() uses the name role for who asks """
    body = urlencode(values).encode()
    answer = site.get('/dataSaveUser', 'admin', method='POST', **{**AJAX, 'wsgi.input': io.BytesIO(body),
                      'CONTENT_LENGTH': str(len(body)), 'CONTENT_TYPE': 'application/x-www-form-urlencoded'})
    assert answer['status'] == status, answer
    return json.loads(answer['body'])


def person(site, name):  # noqa: F811
    return next(u for u in ask(site, 'dataUsers')['users'] if u['username'] == name)


def test_users(pages):
    added = save_user(pages, username='new', role='friend', email='new@example.com')
    assert added['link'].startswith('resetPassword?token=')
    token = added['link'].partition('=')[2]
    assert DBConnection().match('SELECT UserID FROM users WHERE PasswordResetToken=?', (token,))['UserID'] == added['id']
    assert token not in str(bookbagofholding.LOGLIST)
    new = person(pages, 'new')
    assert (new['role'], new['name'], new['custom'], new['you']) == ('friend', 'new', False, False)
    for wrong in ({'username': 'NEW'}, {'username': ''}, {'email': 'x'}, {'role': 'king'}):
        save_user(pages, status=400, **{'username': 'other', 'role': 'guest', **wrong})

    save_user(pages, id=new['id'], username='new', role='manager')
    row = DBConnection().match('SELECT * FROM users WHERE UserID=?', (new['id'],))
    assert (row['Role'], row['Perms']) == ('manager', 65532)
    DBConnection().action('UPDATE users SET Perms=100 WHERE UserID=?', (new['id'],))
    assert person(pages, 'new')['custom']
    save_user(pages, id=new['id'], username='newer', role='manager')  # keeps their own permissions
    assert DBConnection().match('SELECT Perms FROM users WHERE UserID=?', (new['id'],))['Perms'] == 100
    change(pages, 'dataDeleteUser', id=new['id'])
    change(pages, 'dataDeleteUser', id=new['id'], status=400)


def test_there_is_always_an_admin(pages):
    me = next(u for u in ask(pages, 'dataUsers')['users'] if u['you'])
    assert 'only admin' in save_user(pages, status=400, id=me['id'], username=me['username'], role='guest')['message']
    assert person(pages, me['username'])['role'] == 'admin'
    assert 'own account' in change(pages, 'dataDeleteUser', status=400, id=me['id'])['message']


# SCHEDULES, LOGS AND STATUS #######################################


def test_schedules(pages):
    bookbagofholding.CONFIG['WISHLIST_INTERVAL'] = 0
    found = {task['id']: task for task in ask(pages, 'dataSchedules')['tasks']}
    assert found['search_wishlist']['idle'] == 'Switched off' and 'wanted book' in found['search_book']['idle']
    with patch.object(system, '_start', return_value=True):
        change(pages, 'dataRunTask', task='search_wishlist')
    assert {t['id']: t for t in ask(pages, 'dataSchedules')['tasks']}['search_wishlist']['last'] > 0
    with patch.object(system, '_start', return_value=False):
        change(pages, 'dataRunTask', task='search_wishlist', status=409)
    change(pages, 'dataRunTask', task='x', status=400)
    with patch.object(system.common, 'restartJobs') as jobs:
        change(pages, 'dataPauseTasks', pause='1')
        jobs.assert_called_once_with(start='Stop')


def test_logs(pages):
    logger.info('Found a thing')
    logger.error('Something broke')
    found = ask(pages, 'dataLogs')
    assert [m['message'] for m in found['messages'][:2]] == ['Something broke', 'Found a thing']
    assert found['messages'][0]['place'] == 'Other' and len({m['id'] for m in found['messages']}) == found['total']
    assert [m['message'] for m in ask(pages, 'dataLogs', level='ERROR')['messages']] == ['Something broke']
    assert ask(pages, 'dataLogs', q='thing FOUND')['total'] == 1
    assert ask(pages, 'dataLogs', place='Scan')['total'] == 0
    change(pages, 'dataLogLevel', details='1')
    assert bookbagofholding.LOGLEVEL == 2 and saved('General', 'loglevel') == '2'
    change(pages, 'dataLogLevel')
    assert ask(pages, 'dataLogs')['details'] is False


def test_download_the_log(pages):
    path = pages.tmp / 'debug.zip'
    path.write_bytes(b'PK')
    with patch.object(system.common, 'saveLog', return_value='Saved'):
        answer = pages.get('/downloadLog', 'admin')
    assert answer['status'] == 200 and 'bookbag-log' in str(answer)


def test_status(pages):
    db = DBConnection()
    db.action("INSERT INTO downloads (Provider, Count) VALUES ('http://one', 4)")
    db.action("INSERT INTO wanted (BookID, NZBprov, Status) VALUES ('b1', 'http://one/', 'Failed')")
    provider(pages)
    found = ask(pages, 'dataStatus')
    assert found['providers'] == [{'id': 'http://one', 'name': 'One', 'books': 4, 'failed': 1}]
    assert found['database']['version'] == 61 and found['disks'] and found['started'] == care.STARTED
    assert change(pages, 'dataResetCounters')['providers'][0]['books'] == 0


def test_find_pictures(pages):
    with patch.object(care.images, 'getBookCovers', return_value='x') as covers, \
            patch.object(care.images, 'getAuthorImages', return_value='y') as portraits:
        change(pages, 'dataFindPictures', 'manager')
        for thread in care.threading.enumerate():
            if thread.name == 'FINDPICTURES':
                thread.join(10)
    covers.assert_called_once()
    portraits.assert_called_once()


def test_api_hides_the_token(google):
    from bookbagofholding.api import Api
    hardcover.set_token('abcdefghij.secret-secret_secret.wxyz')
    api = Api()
    api._readCFG(name='hc_token', group='API')
    assert 'secret' not in api.data


def test_google_key(google):
    google.library = {'Alma Quill': ['Ink']}
    assert google_books.test('new-key')[0] is True
    assert google_books.test(' ')[0] is False
    google.limit = 0
    assert 'daily limit' in google_books.test('new-key')[1]
    assert bookbagofholding.CONFIG['GB_API'] == 'test-key'
