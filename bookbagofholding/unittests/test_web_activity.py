#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests the pages of Activity through the real handlers: downloads, history, blocked releases and lookups.
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import metadata_jobs
from bookbagofholding.database import DBConnection, add_to_blacklist
from bookbagofholding.unittests.test_web_books import ask, book, change, site  # noqa: F401
from bookbagofholding.web import activity, books

ROWS = [
    # book, release, date, provider, status, library, app, id at the app, result
    ('b3', 'Lyons.100.Wolf.mp3', '2026-12-28 21:14:00', 'Indexer', 'Snatched', 'AudioBook', 'SABNZBD', 'sab1', None),
    ('b2', 'Warbreaker.m4b', '2026-12-27 10:00:00', 'Tracker', 'Failed', 'AudioBook', 'QBITTORRENT', 'q1', 'No files'),
    ('b1', 'Hero of Ages epub', '2026-12-26 10:00:00', 'Indexer', 'Processed', 'eBook', 'SABNZBD', 'sab2', '/books/x.epub'),
    ('gone', 'Gone.Book', '2026-12-25 10:00:00', 'Indexer', 'Failed', 'eBook', 'SABNZBD', 'sab3', 'Unpack failed'),
]


@pytest.fixture
def downloads(site, monkeypatch):  # noqa: F811
    """ The searches and the calls to the download apps are in lists, instead of happening """
    metadata_jobs.stop()
    for number, row in enumerate(ROWS, 1):
        DBConnection().action(
            'INSERT INTO wanted (BookID, NZBtitle, NZBdate, NZBprov, Status, AuxInfo, Source, DownloadID, DLResult, '
            "NZBurl, NZBsize) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '312.5')", row + ('http://x/%s?apikey=secret' % number,))
    site.searched, site.deleted, site.app_works = [], [], True
    monkeypatch.setattr(activity, 'have_providers', lambda: True)
    monkeypatch.setattr(activity, 'search_now', lambda ids, library: site.searched.append((ids, library)))
    for module in (activity, books):
        monkeypatch.setattr(module, 'delete_task',
                            lambda source, taskid, _: site.deleted.append((source, taskid)) or site.app_works)
    return site


def wanted():
    return [(row['BookID'], row['Status']) for row in DBConnection().select('SELECT * FROM wanted ORDER BY rowid')]


def titles(answer, name='downloads'):
    return [row['title'] for row in answer[name]]


# DOWNLOADING ######################################################


def test_downloads_that_are_running(downloads):
    answer = ask(downloads, 'dataRunning', 'manager')
    assert answer['total'] == 1
    assert answer['downloads'] == [{
        'id': 1, 'bookId': 'b3', 'author': 'Jayne Lyons', 'title': '100% Wolf', 'cover': '', 'kind': 'audiobook',
        'release': 'Lyons.100.Wolf.mp3', 'provider': 'Indexer', 'app': 'SABNZBD', 'date': '2026-12-28 21:14:00'}]
    ask(downloads, 'dataRunning', 'friend', status=403)


@pytest.mark.parametrize('answer, expected', [(72, 72), ('38', 38), (-1, None), (0, 0)])
def test_progress(downloads, answer, expected):
    with patch.object(activity, 'getDownloadProgress', return_value=answer):
        assert ask(downloads, 'dataProgress', ids='1,2,99,x') == {'progress': {'1': expected}, 'total': 1}


def test_progress_does_not_wait_for_an_app_that_is_off(downloads):
    DBConnection().action("UPDATE wanted SET Status='Snatched'")
    with patch.object(activity, 'PATIENCE', -1), patch.object(activity, 'getDownloadProgress') as get:
        assert ask(downloads, 'dataProgress', ids='1,2')['progress'] == {'1': None, '2': None}
    get.assert_not_called()


def test_cancel_and_look_for_another(downloads):
    answer = change(downloads, 'dataCancelDownload', 'manager', id=1, then='other')
    assert answer == {'count': 1, 'searching': True, 'silent': []}
    assert downloads.deleted == [('SABNZBD', 'sab1')] and downloads.searched == [(['b3'], 'AudioBook')]
    assert book('b3')['AudioStatus'] == 'Wanted' and ('b3', 'Snatched') not in wanted()
    row = DBConnection().match('SELECT * FROM blacklist')
    assert (row['BookID'], row['AuxInfo'], row['Reason']) == ('b3', 'AudioBook', 'UserBlacklisted')
    change(downloads, 'dataCancelDownload', status=404, id=1, then='other')


@pytest.mark.parametrize('then, status', [('wanted', 'Wanted'), ('skipped', 'Skipped')])
def test_cancel(downloads, then, status):
    assert not change(downloads, 'dataCancelDownload', id=1, then=then)['searching']
    assert book('b3')['AudioStatus'] == status and book('b3')['Status'] == 'Wanted'  # the eBook has its own
    assert not downloads.searched and not DBConnection().select('SELECT * FROM blacklist')


def test_cancel_when_the_app_does_not_answer(downloads):
    downloads.app_works = False
    assert change(downloads, 'dataCancelDownload', id=1, then='wanted')['silent'] == ['SABNZBD']
    assert book('b3')['AudioStatus'] == 'Wanted'


def test_cancel_everything(downloads):
    DBConnection().action("UPDATE wanted SET Status='Snatched' WHERE rowid IN (2, 4)")
    DBConnection().action("UPDATE books SET AudioStatus='Snatched' WHERE BookID='b2'")
    assert change(downloads, 'dataCancelDownload', id='all', then='other')['count'] == 3
    assert wanted() == [('b1', 'Processed')]
    assert [set(ids) for ids, _ in downloads.searched] == [{'b2', 'b3'}]
    assert change(downloads, 'dataCancelDownload', id='all', then='wanted')['count'] == 0


def test_a_better_copy_is_cancelled(downloads):
    """ The book is in the library already, so it doesn't become wanted """
    DBConnection().action("UPDATE wanted SET Status='Snatched' WHERE rowid=3")
    assert not change(downloads, 'dataCancelDownload', id=3, then='other')['searching']
    assert book('b1')['Status'] == 'Open'


def test_who_may_cancel(downloads):
    for role in ('friend', 'guest'):
        for name in ('dataCancelDownload', 'dataRetryDownload', 'dataDeleteHistory', 'dataClearHistory', 'dataUnblock'):
            change(downloads, name, role, status=403, id=1)
    change(downloads, 'dataCancelDownload', status=400, id=1, then='nonsense')
    assert ('b3', 'Snatched') in wanted()


# HISTORY ##########################################################


@pytest.mark.parametrize('query, expected', [
    ({}, ['100% Wolf', 'Warbreaker', 'The Hero of Ages', 'Gone Book']),
    ({'result': 'failed'}, ['Warbreaker', 'Gone Book']),
    ({'result': 'finished'}, ['The Hero of Ages']),
    ({'result': 'running'}, ['100% Wolf']),
    ({'q': 'sanderson hero'}, ['The Hero of Ages']),
    ({'q': '0%'}, ['100% Wolf']),
    ({'provider': 'Tracker'}, ['Warbreaker']),
    ({'sort': 'date', 'direction': 'asc'}, ['Gone Book', 'The Hero of Ages', 'Warbreaker', '100% Wolf']),
    ({'sort': 'title', 'direction': 'asc'}, ['100% Wolf', 'Gone Book', 'The Hero of Ages', 'Warbreaker']),
    ({'sort': 'x; DROP TABLE wanted'}, ['100% Wolf', 'Warbreaker', 'The Hero of Ages', 'Gone Book']),
])
def test_history(downloads, query, expected):
    answer = ask(downloads, 'dataHistory', 'manager', **query)
    assert titles(answer) == expected and answer['total'] == len(expected)
    assert [p['name'] for p in answer['providers']] == ['Indexer', 'Tracker']


def test_details_of_the_history(downloads):
    answer = ask(downloads, 'dataHistory')
    failed = answer['downloads'][1]
    assert (failed['result'], failed['note'], failed['size'], failed['app']) == ('failed', 'No files', 327680000, 'QBITTORRENT')
    assert [row['again'] for row in answer['downloads']] == [False, True, True, False]
    assert 'secret' not in str(answer)  # the address of a release can have the key of the provider


def test_try_another_release(downloads):
    assert change(downloads, 'dataRetryDownload', 'manager', id=2) == {'searching': True}
    assert book('b2')['AudioStatus'] == 'Wanted' and downloads.searched == [(['b2'], 'AudioBook')]
    assert DBConnection().match('SELECT * FROM blacklist')['NZBtitle'] == 'Warbreaker.m4b'
    assert ask(downloads, 'dataHistory', result='failed')['downloads'][0]['note'] == 'No files'


def test_the_wrong_book(downloads):
    change(downloads, 'dataRetryDownload', id=3)
    assert book('b1')['Status'] == 'Wanted' and downloads.searched == [(['b1'], 'eBook')]
    row = ask(downloads, 'dataHistory', q='hero')['downloads'][0]
    assert (row['result'], row['note']) == ('failed', activity.WRONG)


def test_when_another_release_makes_no_sense(downloads):
    myDB = DBConnection()
    change(downloads, 'dataRetryDownload', status=409, id=1)  # it is downloading
    change(downloads, 'dataRetryDownload', status=409, id=4)  # the book is gone
    change(downloads, 'dataRetryDownload', status=404, id=99)
    myDB.action("UPDATE books SET AudioStatus='Open' WHERE BookID='b2'")
    assert 'in the library already' in change(downloads, 'dataRetryDownload', status=409, id=2)['message']
    assert not downloads.searched and not myDB.select('SELECT * FROM blacklist')


def test_without_search_providers(downloads, monkeypatch):
    monkeypatch.setattr(activity, 'have_providers', lambda: False)
    assert change(downloads, 'dataRetryDownload', id=2) == {'searching': False}
    assert book('b2')['AudioStatus'] == 'Wanted' and not downloads.searched


def test_delete_an_entry(downloads):
    change(downloads, 'dataDeleteHistory', id=3)
    assert book('b1')['Status'] == 'Open' and ('b1', 'Processed') not in wanted()
    change(downloads, 'dataDeleteHistory', status=409, id=1)
    # an app gave up on this one, and the post-processor has not seen that yet
    DBConnection().action("UPDATE wanted SET Status='Aborted' WHERE rowid=1")
    change(downloads, 'dataDeleteHistory', id=1)
    assert book('b3')['AudioStatus'] == 'Wanted' and downloads.deleted == [('SABNZBD', 'sab1')]


@pytest.mark.parametrize('results, left', [
    ('finished', ['b3', 'b2', 'gone']), ('failed', ['b3', 'b1']), ('running', ['b2', 'b1', 'gone']),
    ('finished,failed,running', [])])
def test_clear_the_history(downloads, results, left):
    assert change(downloads, 'dataClearHistory', results=results)['count'] == 4 - len(left)
    assert [bookid for bookid, _ in wanted()] == left
    assert book('b3')['AudioStatus'] == ('Wanted' if 'running' in results else 'Snatched')
    assert book('b1')['Status'] == 'Open'


def test_clear_nothing(downloads):
    change(downloads, 'dataClearHistory', status=400, results='')
    assert len(wanted()) == 4


# BLOCKED ##########################################################


@pytest.fixture
def blocked(downloads):
    add_to_blacklist('http://x/1', 'Warbreaker.sample', 'Indexer', 'b2', 'AudioBook', 'UserBlacklisted')
    add_to_blacklist('http://x/2', 'Third Girl', 'Tracker', None, 'eBook', 'Failed')
    add_to_blacklist('http://x/3', 'Hero of Ages epub', 'Indexer', 'b1', 'eBook', 'Processed')
    return downloads


def test_blocked_releases(blocked):
    answer = ask(blocked, 'dataBlocked', 'manager')
    found = {row['release']: (row['onlyThisBook'], row['works'], row['title']) for row in answer['releases']}
    assert found == {'Warbreaker.sample': (True, True, 'Warbreaker'), 'Third Girl': (False, True, 'Third Girl'),
                     'Hero of Ages epub': (False, False, 'The Hero of Ages')}  # the setting for these is off
    assert {r['id'] for r in answer['reasons']} == {'UserBlacklisted', 'Failed', 'Processed'}
    assert titles(ask(blocked, 'dataBlocked', reason='Failed'), 'releases') == ['Third Girl']
    assert ask(blocked, 'dataBlocked', q='warb')['total'] == 1
    bookbagofholding.CONFIG['BLACKLIST_FAILED'] = 0
    assert not ask(blocked, 'dataBlocked', reason='Failed')['releases'][0]['works']


def test_allow_releases_again(blocked):
    change(blocked, 'dataUnblock', 'manager', id=1)
    assert ask(blocked, 'dataBlocked')['total'] == 2
    change(blocked, 'dataUnblock', status=404, id=1)
    assert change(blocked, 'dataUnblock', id='all', reason='Processed') == {'count': 1}
    assert change(blocked, 'dataUnblock', id='all') == {'count': 1}
    change(blocked, 'dataUnblock', status=404, id='')


# LOOKUPS ##########################################################


def test_lookups(downloads):
    metadata_jobs.enqueue('author', 'a1', 'Brandon Sanderson', requester='nobody')
    unknown = metadata_jobs.enqueue('book', 'hc:1', 'Sabriel')
    answer = ask(downloads, 'dataLookups', 'friend')  # everyone who is signed in may look
    assert [(j['title'], j['what'], j['key'], j['status']) for j in answer['lookups']] == [
        ('Brandon Sanderson', 'Author', 'a1', 'Pending'), ('Sabriel', 'Book', '', 'Pending')]
    assert ask(downloads, 'dataSession', 'friend')['lookups'] == 2
    assert ask(downloads, 'dataLookups', q='sab')['total'] == 1
    assert ask(downloads, 'dataLookups', show='nonsense')['total'] == 2
    for role in ('friend', 'manager'):
        change(downloads, 'dataChangeLookup', role, status=403, id=unknown, action='cancel')
        change(downloads, 'dataEndHold', role, status=403)
    change(downloads, 'dataChangeLookup', id=unknown, action='cancel')
    row = ask(downloads, 'dataLookups', show='finished')['lookups'][0]
    assert (row['status'], row['retry'], row['front'], row['cancel']) == ('Cancelled', True, False, False)
    change(downloads, 'dataChangeLookup', status=409, id=unknown, action='cancel')
    change(downloads, 'dataChangeLookup', status=400, id=unknown, action='drop')
    change(downloads, 'dataChangeLookup', id=unknown, action='retry')
    change(downloads, 'dataChangeLookup', id=unknown, action='front')
    assert titles(ask(downloads, 'dataLookups'), 'lookups') == ['Sabriel', 'Brandon Sanderson']


def test_try_the_sources_again(downloads):
    jobid = metadata_jobs.enqueue('book', 'hc:1', 'Sabriel')
    DBConnection().action("UPDATE metadata_jobs SET Status='Waiting', NextTry=99999999999 WHERE JobID=?", (jobid,))
    answer = ask(downloads, 'dataLookups')
    assert answer['canEndHold'] and answer['hold'] == '1 lookup is waiting until later.'
    assert answer['lookups'][0]['next'] == 99999999999
    change(downloads, 'dataEndHold')
    answer = ask(downloads, 'dataLookups')
    assert answer['lookups'][0]['next'] == 0 and not answer['canEndHold']


def test_the_new_pages(downloads):
    for name in ('activeDownloads', 'history', 'blocklist', 'metadataQueue'):
        (downloads.tmp / 'frontend' / (name + '.html')).write_text('new ' + name)
        assert downloads.get('/' + name, 'manager')['body'] == 'new ' + name
    assert downloads.get('/metadataQueue', 'friend')['body'] == 'new metadataQueue'
    assert downloads.get('/history', 'friend')['status'] == 303
