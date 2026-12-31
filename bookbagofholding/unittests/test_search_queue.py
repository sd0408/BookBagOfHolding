#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests the pace of the searches for wanted books: the limits of the indexers, the next date of each book, and the page
that shows them. The indexers answer underneath fetchURL.
"""

import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import dbupgrade, indexers, metadata_jobs, providers, search_queue, searchbook
from bookbagofholding.database import DBConnection
from bookbagofholding.unittests.test_web_books import ask, change, site  # noqa: F401
from bookbagofholding.web import searches

DAY = 24 * 3600
EMPTY = '<rss xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/"><channel>%s</channel></rss>'


def provider(number, **values):
    return {'NAME': 'Newznab%s' % number, 'DISPNAME': 'Indexer %s' % number, 'ENABLED': 1, 'HOST': 'http://nzb%s.example/' % number,
            'API': 'key', 'GENERALSEARCH': 'search', 'BOOKSEARCH': '', 'AUDIOSEARCH': '', 'BOOKCAT': '7020', 'AUDIOCAT': '3030',
            'EXTENDED': '1', 'UPDATED': '2099-01-01', 'MANUAL': 1, 'APILIMIT': 100, 'DLLIMIT': 0, 'APICOUNT': 0,
            'DLPRIORITY': 0, 'DLTYPES': 'A,E', **values}


class Net:
    """ The requests that the indexers got, and what they answer """
    def __init__(self):
        self.urls, self.answer = [], (EMPTY % '', True)

    def fetch(self, url, **_):
        self.urls.append(url)
        answer, works = self.answer
        return (answer.encode() if works else answer), works


@pytest.fixture
def net(site, monkeypatch):  # noqa: F811
    metadata_jobs.stop()
    net = Net()
    net.site = site
    monkeypatch.setattr(providers, 'fetchURL', net.fetch)
    monkeypatch.setattr(bookbagofholding, 'NEWZNAB_PROV', [provider(0)])
    monkeypatch.setattr(bookbagofholding, 'SHOW_AUDIO', 1)
    monkeypatch.setattr(searchbook, '_recent', [])
    monkeypatch.setattr(searchbook, 'threading', SimpleNamespace(Thread=_Now, current_thread=threading.current_thread))
    monkeypatch.setattr(bookbagofholding, 'config_write', lambda part=None: None)
    myDB = DBConnection()
    myDB.action("UPDATE books SET Status='Skipped', AudioStatus='Skipped'")
    myDB.action('DELETE FROM book_searches')
    yield net
    searchbook.SEARCHING.clear()


class _Now:
    """ A thread that does its work at once """
    def __init__(self, target, args=(), **_):
        self.start = lambda: target(*args)


HOST = 'http://nzb0.example/'


def want(*bookids, status='AudioStatus'):
    for bookid in bookids:
        DBConnection().action("UPDATE books SET %s='Wanted' WHERE BookID=?" % status, (bookid,))


def many(count):
    myDB = DBConnection()
    for n in range(count):
        myDB.action("INSERT INTO books (BookID, AuthorID, BookName, Status, AudioStatus) VALUES (?, 'a1', ?, 'Skipped', 'Wanted')",
                    ('m%s' % n, 'Tale %s' % n))


def row(bookid='b3', library='AudioBook'):
    found = DBConnection().match('SELECT * FROM search_queue WHERE BookID=? AND Library=?', (bookid, library))
    return dict(found) if found else None


def due_now():
    DBConnection().action('UPDATE search_queue SET Due=0')


def use(count, what='searches', hours=0, host=HOST):
    DBConnection().action('INSERT OR REPLACE INTO indexer_use (Indexer, Hour, What, Count) VALUES (?, ?, ?, ?)',
                          (indexers.name_of(host), indexers._hour() - hours, what, count))


# LIMITS ###########################################################


def test_the_background_stops_at_its_share(net):
    assert indexers.room(HOST) == 80
    many(60)
    search_queue.sync()
    due_now()
    while search_queue.run_next():
        pass
    assert 76 <= len(net.urls) <= 80
    assert search_queue.hold('AudioBook') > time.time() + 23 * 3600
    # someone who wants one book can use the rest
    want('b3', status='Status')
    searchbook.search_now(['b3'], 'eBook')
    assert len(net.urls) > 80 - 4 + 1
    assert row('b3', 'eBook')['Failures'] == 1


def test_nobody_goes_over_the_limit(net):
    use(100)
    want('b3')
    searchbook.search_now(['b3'], 'AudioBook')
    assert net.urls == []
    assert row()['Failures'] == 0  # nobody looked


def test_the_last_24_hours_count(net):
    use(80, hours=5)
    assert indexers.room(HOST) == 0
    assert 18 * 3600 < indexers.back_at(HOST) - time.time() < 21 * 3600
    use(0, hours=5)
    use(80, hours=26)
    assert indexers.room(HOST) == 80 and indexers.back_at(HOST) == 0


def test_an_indexer_says_what_its_limit_is(net):
    """ It counts what other apps do with the same key """
    use(10)
    net.answer = EMPTY % '<newznab:apilimits apicurrent="51" apimax="60" grabcurrent="3" grabmax="10"/>', True
    want('b3')
    searchbook.search_now(['b3'], 'AudioBook')
    assert indexers._known_limit(HOST) == 60 and indexers.used(HOST) >= 51
    assert indexers.room(HOST) == 0 and indexers.used(HOST, 'downloads') == 3
    # after a day we don't know any more what the others did
    DBConnection().action('UPDATE indexer_limits SET Told=Told-90000')
    assert indexers.used(HOST) == 12


def test_downloads_have_their_own_limit(net):
    bookbagofholding.NEWZNAB_PROV[0]['DLLIMIT'] = 10
    for _ in range(8):
        assert indexers.room(HOST)
        indexers.record_download('http://nzb0.example')
    assert indexers.room(HOST) == 0 and indexers.used(HOST) == 8
    assert indexers.back_at(HOST) > time.time()
    indexers.record_download('http://not-an-indexer')
    assert DBConnection().match("SELECT count(*) AS n FROM indexer_use WHERE Indexer='not-an-indexer'")['n'] == 0


def test_an_unknown_limit_is_low(net):
    bookbagofholding.NEWZNAB_PROV[0]['APILIMIT'] = 0
    assert indexers.room(HOST) == 80
    use(500)
    with indexers.Search(False):
        assert indexers.may_ask(HOST)  # we only guess, so people can go on
    with indexers.Search(True):
        assert not indexers.may_ask(HOST)


@pytest.mark.parametrize('message, limit', [
    ('Request limit reached (250/200)', 200), ('Request limit reached', 30), ('API hits limit exceeded', 30)])
def test_a_limit_that_an_error_tells(net, message, limit):
    bookbagofholding.NEWZNAB_PROV[0]['APILIMIT'] = 0
    use(29)
    net.answer = '<error code="500" description="%s"/>' % message, True
    want('b3')
    search_queue.sync()
    assert search_queue.run_next()
    assert indexers._known_limit(HOST) == limit and indexers.room(HOST) == 0
    assert row()['Failures'] == 0 and row()['Due'] > time.time()
    assert not indexers.refused(HOST, 'Response status 502: bad_gateway')


# THE DATE OF EACH BOOK ############################################


def test_every_book_waits_a_random_time(net):
    many(3)
    search_queue.sync()
    while search_queue.run_next():
        pass
    waits = [(row('m%s' % n)['Due'] - time.time()) / DAY for n in range(3)]
    assert all(6.9 < wait < 30.1 for wait in waits) and len(set(waits)) == 3
    asked = len(net.urls)
    assert search_queue.search_all() == {'started': 0, 'waiting': 3}  # not even when someone searches for all
    assert not search_queue.run_next() and len(net.urls) == asked


def test_a_long_list_spreads_out(net):
    many(search_queue.FEW + 10)
    search_queue.sync()
    dues = [r['Due'] - time.time() for r in DBConnection().select('SELECT Due FROM search_queue')]
    assert max(dues) > 10 * DAY and max(dues) <= 30 * DAY
    assert search_queue.search_all()['started'] == len(dues)  # they were never searched
    assert search_queue.progress() == {'started': pytest.approx(time.time(), abs=5), 'total': len(dues), 'done': 0}
    search_queue.run_next()
    assert search_queue.progress()['done'] == 1


def test_a_search_from_before_the_upgrade_counts(net):
    want('b3')
    DBConnection().action("INSERT INTO book_searches (BookID, Library, Time, Result) VALUES ('b3', 'AudioBook', ?, 'nothing')",
                          (int(time.time()),))
    search_queue.sync()
    assert row()['Due'] > time.time() + 6 * DAY


def test_many_books_wait_and_a_few_do_not(net):
    want('b1', 'b2', 'b3')
    with patch.object(searchbook, 'AT_ONCE', 2):
        assert searchbook.search_now(['b1', 'b2'], 'AudioBook') == 2
        asked = len(net.urls)
        assert asked >= 2
        assert searchbook.search_now(['b3'], 'AudioBook') == 1  # one after the other is many too
        searchbook.search_book([{'bookid': 'b1'}, {'bookid': 'b2'}, {'bookid': 'b3'}])
    assert len(net.urls) == asked
    assert [row(b)['Urgent'] for b in ('b1', 'b2', 'b3')] == [search_queue.CHOSEN] * 3
    bookbagofholding.CONFIG['SEARCH_BOOKINTERVAL'] = 0  # that only stops what Bookbag does by itself
    assert search_queue.run_next()


def test_the_schedule_can_be_off_or_paused(net):
    want('b3')
    search_queue.sync()
    bookbagofholding.CONFIG['SEARCH_BOOKINTERVAL'] = 0
    assert not search_queue.run_next() and searches.status()['why'] == 'off'
    bookbagofholding.CONFIG.update({'SEARCH_BOOKINTERVAL': 360, 'SEARCH_PAUSED': 1})
    assert not search_queue.run_next()
    bookbagofholding.CONFIG['SEARCH_PAUSED'] = 0
    assert search_queue.run_next() and not search_queue.NOW and not searchbook.SEARCHING


def test_a_book_that_is_on_its_way_does_not_block_the_queue(net):
    want('b3')
    DBConnection().action("INSERT INTO wanted (BookID, NZBurl, AuxInfo, Status) VALUES ('b3', 'x', 'AudioBook', 'Snatched')")
    search_queue.sync()
    assert search_queue.run_next()
    assert row()['Due'] > time.time() and net.urls == []


# STOPPING #########################################################


def search_twice(net):
    want('b3')
    for _ in range(2):
        search_queue.sync()
        due_now()
        assert search_queue.run_next()


def test_a_book_that_nobody_has_is_stopped_for_good(net):
    search_twice(net)
    assert row()['Stopped'] and row()['Failures'] == 2
    asked = len(net.urls)
    due_now()
    assert search_queue.search_all()['started'] == 0 and not search_queue.run_next()
    # not even when it was skipped in the meantime, or when more searches are allowed now
    DBConnection().action("UPDATE books SET AudioStatus='Skipped' WHERE BookID='b3'")
    search_queue.sync()
    want('b3')
    bookbagofholding.CONFIG['SEARCH_TRIES'] = 5
    search_queue.sync()
    assert row()['Stopped'] and not search_queue.run_next() and len(net.urls) == asked
    assert DBConnection().match("SELECT AudioStatus FROM books WHERE BookID='b3'")[0] == 'Wanted'


def test_people_can_always_search_for_a_stopped_book(net):
    search_twice(net)
    asked = len(net.urls)
    assert searchbook.search_now(['b3'], 'AudioBook') == 1 and len(net.urls) > asked
    asked = len(net.urls)
    with patch.object(searchbook, 'AT_ONCE', 0):
        searchbook.search_now(['b3'], 'AudioBook')
    assert search_queue.run_next() and len(net.urls) > asked
    due_now()
    assert row()['Stopped'] and not search_queue.run_next()


@pytest.mark.parametrize('answer', [('Response status 503: service_unavailable', False), ('not xml', True)])
def test_an_outage_is_not_a_failed_search(net, answer):
    indexers.answered(HOST)
    net.answer = answer
    want('b3')
    search_queue.sync()
    search_queue.run_next()
    assert row()['Failures'] == 0 and row()['Due'] > time.time()
    assert DBConnection().match('SELECT count(*) AS n FROM book_searches')['n'] == 0


def test_an_indexer_that_is_gone_does_not_keep_books_in_line(net):
    bookbagofholding.NEWZNAB_PROV.append(provider(1))
    bookbagofholding.PROVIDER_BLOCKLIST.append({'name': 'http://nzb1.example/', 'resume': time.time() + 999, 'reason': 'x'})
    want('b3')
    search_queue.sync()
    search_queue.run_next()
    assert row()['Failures'] == 1  # it never answered
    indexers.answered('http://nzb1.example/')
    due_now()
    search_queue.run_next()
    assert row()['Failures'] == 1  # it answered not long ago, so it may have the book


@pytest.mark.parametrize('result, failures', [('rejected', 1), ('failed', 0)])
def test_what_counts_as_failed(net, result, failures):
    want('b3')
    search_queue.finished('b3', 'AudioBook', result, True, 0)
    assert row()['Failures'] == failures and row()['Due'] > time.time()
    search_queue.finished('b3', 'AudioBook', 'downloaded', True, 0)
    assert row() is None


def test_an_indexer_for_other_books_is_not_asked(net):
    bookbagofholding.NEWZNAB_PROV.append(provider(1, DLTYPES='E'))
    want('b3')
    search_queue.sync()
    search_queue.run_next()
    assert net.urls and not any('nzb1' in url for url in net.urls)


# BOOKS THAT WERE SEARCHED FOR ALREADY #############################


def upgrade(tmp_path, *results, failed=()):
    """ The searches of an older version, and then the new tables """
    myDB = DBConnection()
    for table in ('search_queue', 'book_searches'):
        myDB.action('DROP TABLE ' + table)
    dbupgrade.create_new_pages(myDB)
    for bookid, result in results:
        myDB.action('INSERT INTO book_searches VALUES (?, ?, ?, ?, 0)', (bookid, 'AudioBook', int(time.time()) - 40 * DAY, result))
    for bookid in failed:
        myDB.action("INSERT INTO failedsearch (BookID, Library, Time, Interval, Count) VALUES (?, 'AudioBook', 1, 3, 0)", (bookid,))
    with open(str(tmp_path / 'log.txt'), 'w') as log:
        dbupgrade.db_v60(myDB, log)
    bookbagofholding.UPDATE_MSG = ''


def test_an_upgrade_waits_with_books_that_were_searched_for(net, tmp_path):
    want('b1', 'b2', 'b3')
    want('b1', status='Status')
    upgrade(tmp_path, ('b1', 'nothing'), ('b2', 'failed'), failed=['b3'])
    search_queue.sync()
    assert [bool(row(b)['Held']) for b in ('b1', 'b2', 'b3')] == [True, False, True] and not row('b1', 'eBook')['Held']
    search_queue.search_all()
    while search_queue.run_next():
        pass
    assert row('b1')['Due'] <= time.time() and row('b3')['Due'] <= time.time()  # nobody searched for them
    assert row('b2')['Due'] > time.time() and row('b1', 'eBook')['Due'] > time.time()
    status = ask(net.site, 'dataSearchStatus')
    assert status['held'] == 2 and status['counts']['next'] == 0 and status['run'] is None
    assert [s['held'] for s in ask(net.site, 'dataSearches', show='later')['searches']] == [True, True, False, False]
    # someone who wants one still gets a search
    asked = len(net.urls)
    searchbook.search_now(['b3'], 'AudioBook')
    assert len(net.urls) > asked and row()['Held'] and not row()['Stopped']


def test_stopping_the_books_that_were_searched_for(net, tmp_path):
    want('b1', 'b2', 'b3')
    want('b3', status='Status')
    upgrade(tmp_path, ('b1', 'nothing'), ('b2', 'rejected'))
    found = ask(net.site, 'dataSearchedBooks')
    assert found == {'audiobook': {'count': 2, 'rejected': 1, 'old': 2, 'others': 1},
                     'ebook': {'count': 0, 'rejected': 0, 'old': 0, 'others': 1}}
    assert change(net.site, 'dataStopSearched', kinds='ebook') == {'stopped': 0}
    assert change(net.site, 'dataStopSearched', kinds='ebook,audiobook') == {'stopped': 2}
    assert row('b1')['Stopped'] and row('b2')['Stopped'] and not row('b3')['Stopped']
    assert ask(net.site, 'dataSearchStatus')['held'] == 0
    due_now()
    search_queue.search_all()
    while search_queue.run_next():
        pass
    assert row('b1')['Due'] == row('b2')['Due'] == 0
    assert DBConnection().match("SELECT AudioStatus FROM books WHERE BookID='b1'")[0] == 'Wanted'


def test_only_a_complete_search_without_a_result_counts(net):
    many(5)
    for bookid, result, complete in (('m0', 'nothing', True), ('m1', 'nothing', False), ('m2', 'failed', True),
                                     ('m3', 'rejected', True)):
        searchbook.remember({'bookid': bookid, 'library': 'AudioBook'}, result, 0, complete)
    assert search_queue.searched('AudioBook') == {'count': 2, 'rejected': 1, 'old': 0, 'others': 3}
    assert search_queue.stop_searched('AudioBook') == 2 and search_queue.stop_searched('AudioBook') == 0
    assert [bool(row('m%s' % n)['Stopped']) for n in range(5)] == [True, False, False, True, False]


def test_a_search_with_an_indexer_that_did_not_answer_is_not_complete(net):
    bookbagofholding.NEWZNAB_PROV.append(provider(1))
    indexers.answered('http://nzb1.example/')
    bookbagofholding.PROVIDER_BLOCKLIST.append({'name': 'http://nzb1.example/', 'resume': time.time() + 999, 'reason': 'x'})
    want('b3')
    searchbook.search_now(['b3'], 'AudioBook')
    assert search_queue.searched('AudioBook')['count'] == 0
    bookbagofholding.PROVIDER_BLOCKLIST.clear()
    searchbook.search_now(['b3'], 'AudioBook')
    assert search_queue.searched('AudioBook')['count'] == 1


def test_searching_again_for_what_an_older_version_did_not_find(net, tmp_path):
    want('b1')
    upgrade(tmp_path, ('b1', 'nothing'))
    assert change(net.site, 'dataSearchHeld') == {'started': 1}
    assert not row('b1')['Held'] and search_queue.run_next()
    assert row('b1')['Due'] > time.time() and row('b1')['Failures'] == 1


@pytest.mark.parametrize('handler', ['dataStopSearched', 'dataSearchHeld'])
def test_only_admins_decide_about_searched_books(net, handler):
    change(net.site, handler, 'manager', status=403, kinds='ebook')
    ask(net.site, 'dataSearchedBooks', 'manager', status=403)
    change(net.site, 'dataStopSearched', status=400, kinds='magazine')


# THE PAGE #########################################################


def test_the_page(net):
    want('b1', 'b2', 'b3')
    search_queue.sync()
    search_queue.run_next()
    status = ask(net.site, 'dataSearchStatus', 'manager')
    assert status['counts'] == {'next': 2, 'later': 1, 'stopped': 0, 'done': 1}
    assert (status['why'], status['now'], status['run'], status['today']) == ('', [], None, 1)
    assert status['indexers'][0]['limit'] == 100 and status['indexers'][0]['may'] == 80 and status['aDay'] == 40
    use(80)
    status = ask(net.site, 'dataSearchStatus', 'manager')
    assert status['why'] == 'limits' and status['until'] > time.time()
    listed = ask(net.site, 'dataSearches', 'manager', show='later')
    assert listed['total'] == 1 and listed['searches'][0]['lastSearch']['result'] == 'nothing'
    assert ask(net.site, 'dataSearches', show='done')['total'] == 1
    assert ask(net.site, 'dataSearches', q='no such book')['total'] == 0
    ask(net.site, 'dataSearchStatus', 'friend', status=403)
    ask(net.site, 'dataSearches', 'friend', status=403)


def test_a_stopped_book_on_the_pages(net):
    search_twice(net)
    assert ask(net.site, 'dataSearches', show='stopped')['searches'][0]['bookId'] == 'b3'
    assert [b['stopped'] for b in ask(net.site, 'dataWanted')['books']] == [True]
    assert [f['stopped'] for f in ask(net.site, 'dataBook', BookID='b3')['formats'] if f['kind'] == 'audiobook'] == [True]


def test_changing_the_pace(net):
    values = {'share': 50, 'assumed': 200, 'min': 3, 'max': 5, 'tries': 1, 'limit_Newznab0': 1000, 'downloads_Newznab0': ''}
    change(net.site, 'dataSearchPace', 'manager', status=403, **values)
    for wrong in ({'min': 9}, {'share': 0}, {'share': 101}, {'limit_Newznab0': -1}, {'tries': 'x'}):
        change(net.site, 'dataSearchPace', status=400, **{**values, **wrong})
    assert bookbagofholding.NEWZNAB_PROV[0]['APILIMIT'] == 100
    change(net.site, 'dataSearchPace', **values)
    assert indexers.room(HOST) == 500 and 3 * DAY <= search_queue.wait_after() <= 5 * DAY
    change(net.site, 'dataPauseSearches', on=1)
    assert ask(net.site, 'dataSearchStatus')['why'] == 'paused'
    change(net.site, 'dataPauseSearches', on='')
    assert not search_queue.paused()

