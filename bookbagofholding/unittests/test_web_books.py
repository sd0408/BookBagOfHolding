#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests what the new pages about books ask for, through the real handlers.
"""

import io
import json
import time
from unittest.mock import patch
from urllib.parse import quote, urlencode

import cherrypy
import pytest

import bookbagofholding
from bookbagofholding import resultlist, searchbook
from bookbagofholding.database import DBConnection
from bookbagofholding.unittests.test_web_access import AJAX, Site
from bookbagofholding.web import books, pages
from bookbagofholding.webServe import WebInterface

BOOKS = [
    # id, author, title, eBook, audiobook, language, genre, date, rating, added to eBooks, series
    ('b1', 'a1', 'The Hero of Ages', 'Open', 'Skipped', 'eng', 'Fantasy', '2008-10-14', 4, '2026-03-01', 'Mistborn #3'),
    ('b2', 'a1', 'Warbreaker', 'Skipped', 'Wanted', 'en-US', 'Fantasy', '2009', 5, None, None),
    ('b3', 'a2', '100% Wolf', 'Wanted', 'Snatched', 'fre', 'Fiction', '0000', 0, None, None),
    ('b4', 'a2', 'Ignored', 'Ignored', 'Ignored', 'en', 'Fiction', '2001', 0, None, None),
]


@pytest.fixture
def site(google, tmp_path, monkeypatch):
    bookbagofholding.CONFIG.update({
        'AUTH_METHOD': 'Forms', 'OLD_PAGES': '', 'SORT_SURNAME': 0, 'SORT_DEFINITE': 1, 'MATCH_RATIO': 80,
        'EBOOK_TYPE': 'epub, mobi, pdf', 'AUDIOBOOK_TYPE': 'mp3', 'REJECT_WORDS': 'sample', 'REJECT_AUDIO': '',
        'REJECT_MAXSIZE': 100, 'REJECT_MINSIZE': 0, 'REJECT_MAXAUDIO': 0, 'REJECT_MINAUDIO': 0,
        'BLACKLIST_FAILED': 1, 'BLACKLIST_PROCESSED': 0, 'IMP_CALIBREDB': '', 'USER_ACCOUNTS': 1})
    monkeypatch.setattr(bookbagofholding, 'USER_BLOCKLIST', [])
    monkeypatch.setattr(bookbagofholding, 'UPDATE_MSG', '')
    monkeypatch.setattr(bookbagofholding, 'SHOW_AUDIO', 1)
    monkeypatch.setattr(bookbagofholding, 'CACHEDIR', str(tmp_path / 'cache'))
    monkeypatch.setattr(bookbagofholding, 'DIRECTORY', lambda name: str(tmp_path / name))
    monkeypatch.setattr(pages, 'folder', lambda: str(tmp_path / 'frontend'))
    for folder in ('cache/book', 'eBook', 'Audio', 'frontend'):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
    myDB = DBConnection()
    for author in (('a1', 'Brandon Sanderson'), ('a2', 'Jayne Lyons')):
        myDB.action("INSERT INTO authors (AuthorID, AuthorName, Status) VALUES (?, ?, 'Active')", author)
    for book in BOOKS:
        myDB.action('INSERT INTO books (BookID, AuthorID, BookName, Status, AudioStatus, BookLang, BookGenre, BookDate, '
                    'BookRate, BookLibrary, SeriesDisplay, BookAdded) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '
                    "'2026-01-01')", book)
    site = Site(WebInterface())
    site.app = cherrypy.Application(WebInterface(), '', {'/opds': {}})
    site.tmp = tmp_path
    return site


def ask(site, name, /, role='admin', status=200, **query):
    answer = site.get('/%s?%s' % (name, urlencode(query)), role, **AJAX)
    assert answer['status'] == status, answer
    return json.loads(answer['body'])


def change(site, name, /, role='admin', status=200, **values):
    body = urlencode(values).encode()
    answer = site.get('/' + name, role, method='POST', **{**AJAX, 'wsgi.input': io.BytesIO(body),
                      'CONTENT_LENGTH': str(len(body)), 'CONTENT_TYPE': 'application/x-www-form-urlencoded'})
    assert answer['status'] == status, answer
    return json.loads(answer['body']) if answer['body'].startswith('{') else answer['body']


def book(bookid):
    return DBConnection().match('SELECT * FROM books WHERE BookID=?', (bookid,))


def ids(answer):
    return [b['id'] for b in answer['books']]


# LISTS ############################################################


@pytest.mark.parametrize('filters, expected', [
    ({}, 'b1 b2 b3'),
    ({'view': 'library'}, 'b1'),
    ({'view': 'wanted'}, 'b2 b3'),
    ({'ebook': 'ignored'}, 'b4'),
    ({'ebook': 'skipped'}, 'b2'),
    ({'audiobook': 'downloading'}, 'b3'),
    ({'q': 'sanderson hero'}, 'b1'),
    ({'q': 'mistborn'}, 'b1'),
    ({'q': '0%'}, 'b3'),  # a percent sign is an ordinary letter
    ({'lang': 'en'}, 'b1 b2'),
    ({'lang': 'fr'}, 'b3'),
    ({'genre': 'Fantasy', 'rating': '5'}, 'b2'),
    ({'since': '2009'}, 'b2'),
    ({'until': '2008'}, 'b1'),
    ({'series': '1'}, 'b1'),
    ({'author': 'a2'}, 'b3'),
    ({'view': "x' OR 1=1", 'sort': 'BookID; DROP TABLE books'}, 'b1 b2 b3'),
    ({'nonsense': '1'}, 'b1 b2 b3'),
])
def test_filters(site, filters, expected):
    answer = ask(site, 'dataBooks', **filters)
    assert sorted(ids(answer)) == expected.split() and answer['total'] == len(expected.split())


def test_order_and_pages(site, monkeypatch):
    assert ids(ask(site, 'dataBooks', sort='title', direction='asc')) == ['b3', 'b1', 'b2']  # The Hero is under H
    assert ids(ask(site, 'dataBooks')) == ['b1', 'b2', 'b3']  # the file of b1 is the newest
    assert ids(ask(site, 'dataBooks', sort='rating')) == ['b2', 'b1', 'b3']
    monkeypatch.setattr(books, 'PAGE', 2)
    answer = ask(site, 'dataBooks', offset=2)
    assert ids(answer) == ['b3'] and answer['total'] == 3


def test_books_without_a_title_come_last(site):
    myDB = DBConnection()
    myDB.action("UPDATE books SET BookName='', BookSub='Ten stories' WHERE BookID='b3'")
    for direction, expected in (('asc', ['b1', 'b2', 'b3']), ('desc', ['b2', 'b1', 'b3'])):
        found = ask(site, 'dataBooks', sort='title', direction=direction)
        assert ids(found) == expected
        assert found['books'][-1]['title'] == 'Ten stories' and not found['books'][-1]['subtitle']
        found = ask(site, 'dataWanted', sort='title', direction=direction)['books']
        assert found[-1]['title'] == 'Ten stories'
    myDB.action("UPDATE books SET BookSub=NULL WHERE BookID='b3'")
    assert ask(site, 'dataBook', BookID='b3')['title'] == 'No title'


def test_a_row(site):
    row = ask(site, 'dataBooks', view='library')['books'][0]
    assert row['states'] == {'ebook': 'have', 'audiobook': 'skipped'}
    assert (row['released'], row['added'], row['cover']) == ('2008', '2026-03-01', '')


def test_only_the_kinds_that_someone_may_see(site):
    DBConnection().action('UPDATE users SET Perms=64 WHERE UserID=?', (site.users['guest'],))
    assert ask(site, 'dataBooks', 'guest', view='wanted')['total'] == 1
    assert [f['kind'] for f in ask(site, 'dataBook', 'guest', BookID='b2')['formats']] == ['ebook']


def test_choices(site):
    answer = ask(site, 'dataBookChoices')
    assert answer['counts'] == {'library': 1, 'wanted': 2, 'all': 3}
    assert answer['languages'] == ['en', 'fr'] and answer['genres'] == ['Fantasy', 'Fiction']


def test_saved_views_belong_to_one_person(site):
    change(site, 'dataSaveView', name='Fantasy', query='genre=Fantasy')
    assert ask(site, 'dataBookChoices')['views'] == [{'name': 'Fantasy', 'query': 'genre=Fantasy'}]
    assert ask(site, 'dataBookChoices', 'guest')['views'] == []
    change(site, 'dataSaveView', name='Fantasy')
    assert ask(site, 'dataBookChoices')['views'] == []
    change(site, 'dataSaveView', status=400, name=' ', query='x')


def test_reading_list(site):
    change(site, 'dataSetReading', 'guest', BookIDs='b1', state='read')
    change(site, 'dataSetReading', 'guest', BookIDs='b2', state='toread')
    assert ids(ask(site, 'dataBooks', 'guest', reading='read')) == ['b1']
    assert ids(ask(site, 'dataBooks', 'guest', reading='toread')) == ['b2']
    assert sorted(ids(ask(site, 'dataBooks', 'guest', reading='unread'))) == ['b2', 'b3']
    assert ask(site, 'dataBooks', reading='read')['total'] == 0
    assert ask(site, 'dataBook', 'guest', BookID='b1')['reading'] == 'read'
    change(site, 'dataSetReading', 'guest', BookIDs='b1', state='')
    assert ask(site, 'dataBook', 'guest', BookID='b1')['reading'] == ''
    assert change(site, 'dataSetReading', 'guest', BookIDs='b1,b2,nope', state='read')['count'] == 2
    assert sorted(ids(ask(site, 'dataBooks', 'guest', reading='read'))) == ['b1', 'b2']
    assert ask(site, 'dataBooks', 'guest', reading='toread')['total'] == 0
    change(site, 'dataSetReading', 'guest', BookIDs='nope', state='read', status=404)


# ONE BOOK #########################################################


def test_details(site):
    DBConnection().action("UPDATE books SET BookDesc='<p>One &amp; two</p><p>Three<br/>four<script>x</script></p>' "
                          "WHERE BookID='b1'")
    answer = ask(site, 'dataBook', BookID='b1')
    assert answer['description'] == 'One & two\nThree\nfourx'
    ask(site, 'dataBook', status=404, BookID='nope')


def add_files(site):
    ebook = site.tmp / 'eBook' / 'Sanderson' / 'Hero (12)'
    audio = site.tmp / 'Audio' / 'Sanderson' / 'Hero'
    for folder in (ebook, audio):
        folder.mkdir(parents=True)
    (ebook / 'hero.epub').write_text('EPUB')
    (ebook / 'hero.pdf').write_text('PDF')
    for part in ('1.mp3', '2.mp3'):
        (audio / part).write_text('PART ' + part)
    (audio / 'playlist.ll').write_text('1.mp3\n2.mp3\n../../secret\n')
    DBConnection().action("UPDATE books SET BookFile=?, AudioFile=?, AudioStatus='Open' WHERE BookID='b1'",
                          (str(ebook / 'hero.epub'), str(audio / '1.mp3')))
    return ebook, audio


def test_downloads(site):
    add_files(site)
    formats = ask(site, 'dataBook', 'guest', BookID='b1')['formats']
    assert [f['files'] for f in formats] == [['epub', 'pdf'], ['1.mp3', '2.mp3']]
    assert [f['path'] for f in formats] == ['', '']  # only for people who look after the library
    for query, body in (('kind=ebook', 'EPUB'), ('kind=ebook&file=pdf', 'PDF'), ('kind=audiobook&file=2', 'PART 2.mp3')):
        answer = site.get('/downloadBook?BookID=b1&' + query, 'guest')
        assert (answer['status'], answer['body']) == (200, body)
        assert answer['headers']['Content-Disposition'].startswith('attachment')
    for query in ('kind=ebook&file=mobi', 'kind=audiobook&file=9', 'kind=x', 'kind=ebook&file=../x'):
        assert site.get('/downloadBook?BookID=b1&' + query, 'guest')['status'] == 404
    assert site.get('/downloadBook?BookID=b1&kind=ebook', 'readonly')['status'] == 303
    # the old links work for friends too, and lead to the new page when there is something to choose
    assert site.get('/openBook?bookid=b1&library=eBook&booktype=pdf', 'guest')['body'] == 'PDF'
    assert site.get('/openBook?bookid=b1&library=eBook', 'guest')['headers']['Location'].endswith('/book?BookID=b1')


def test_the_page_of_a_book(site):
    assert site.get('/book?BookID=b1', 'guest')['headers']['Location'].endswith('/authorPage?AuthorID=a1')
    (site.tmp / 'frontend' / 'book.html').write_text('NEW')
    assert site.get('/book?BookID=b1', 'guest')['body'] == 'NEW'


# GET, SKIP AND REMOVE #############################################


@pytest.fixture
def searches(monkeypatch):
    """ The searches that would start """
    found = []
    monkeypatch.setattr(books, 'have_providers', lambda: True)
    monkeypatch.setattr(books, 'search_now', lambda ids, library: found.append((ids, library)))
    return found


def test_get_a_skipped_book_in_one_step(site, searches):
    answer = change(site, 'dataGetBooks', 'friend', BookIDs='b2', kinds='ebook', search='1')
    assert answer['count'] == 1 and answer['searching'] and searches == [(['b2'], 'eBook')]
    assert (book('b2')['Status'], book('b2')['Requester']) == ('Wanted', 'friend ')


def test_get_leaves_what_we_have(site, searches):
    DBConnection().action("INSERT INTO wanted (BookID, NZBurl, AuxInfo, Status) VALUES ('b3', 'u', 'AudioBook', 'Snatched')")
    answer = change(site, 'dataGetBooks', BookIDs='b1,b3', kinds='ebook,audiobook', search='1')
    assert searches == [(['b3'], 'eBook'), (['b1'], 'AudioBook')] and answer['count'] == 2
    assert (book('b1')['Status'], book('b3')['AudioStatus']) == ('Open', 'Snatched')


def test_add_to_wanted_does_not_search(site, searches):
    assert not change(site, 'dataGetBooks', BookIDs='b2', kinds='ebook')['searching']
    assert searches == [] and book('b2')['Status'] == 'Wanted'


def test_get_without_providers(site, monkeypatch):
    monkeypatch.setattr(books, 'have_providers', lambda: False)
    assert change(site, 'dataGetBooks', BookIDs='b2', kinds='ebook', search='1')['searching'] is False


def test_who_may_change_books(site):
    change(site, 'dataGetBooks', 'guest', status=403, BookIDs='b2', kinds='ebook')
    change(site, 'dataRemoveBooks', 'friend', status=403, BookIDs='b2', kinds='ebook')
    ask(site, 'dataGetBooks', status=405, BookIDs='b2', kinds='ebook')
    change(site, 'dataGetBooks', status=400, BookIDs='b2')
    assert book('b2')['Status'] == 'Skipped'


def test_stop_looking(site):
    assert change(site, 'dataSetBooks', BookIDs='b1,b2,b3', kinds='audiobook', state='skipped')['count'] == 2
    # nothing is downloading b3 any more, so it isn't stuck
    assert [book(b)['AudioStatus'] for b in ('b2', 'b3')] == ['Skipped', 'Skipped']
    assert change(site, 'dataSetBooks', BookIDs='b1', kinds='ebook', state='skipped')['count'] == 0


def test_remove_and_keep_the_files(site):
    ebook, _ = add_files(site)
    change(site, 'dataRemoveBooks', BookIDs='b1', kinds='ebook')
    assert book('b1')['Status'] == 'Ignored' and book('b1')['BookFile'] and (ebook / 'hero.epub').exists()


def test_remove_with_the_files(site):
    ebook, audio = add_files(site)
    change(site, 'dataRemoveBooks', BookIDs='b1', kinds='ebook,audiobook', files='1')
    assert not ebook.exists() and not audio.exists() and ebook.parent.exists()
    assert (book('b1')['Status'], book('b1')['BookFile']) == ('Ignored', None)


def test_only_the_files_of_this_book_are_deleted(site):
    """ Someone can have every book in one folder, or in the main folder """
    ebook, _ = add_files(site)
    (ebook / 'other.epub').write_text('OTHER')
    DBConnection().action("UPDATE books SET BookFile=? WHERE BookID='b2'", (str(ebook / 'other.epub'),))
    change(site, 'dataRemoveBooks', BookIDs='b1', kinds='ebook', files='1')
    assert [f.name for f in ebook.iterdir()] == ['other.epub']

    (site.tmp / 'eBook' / 'loose.epub').write_text('x')
    DBConnection().action("UPDATE books SET BookFile=? WHERE BookID='b2'", (str(site.tmp / 'eBook' / 'loose.epub'),))
    change(site, 'dataRemoveBooks', BookIDs='b2', kinds='ebook', files='1')
    assert ebook.exists() and not (site.tmp / 'eBook' / 'loose.epub').exists()


def test_a_book_stays_when_its_files_do(site):
    add_files(site)
    with patch.object(books, 'rmtree', side_effect=OSError('busy')):
        assert 'The Hero of Ages' in change(site, 'dataRemoveBooks', status=500, BookIDs='b1', kinds='ebook',
                                            files='1')['message']
    assert book('b1')['Status'] == 'Open'


# SEARCHES #########################################################


def test_wanted(site):
    searchbook.remember({'bookid': 'b2', 'library': 'AudioBook'}, searchbook.REJECTED, 3)
    answer = ask(site, 'dataWanted', sort='title', direction='asc')
    assert [(b['id'], b['kind'], b['state']) for b in answer['books']] == [
        ('b3', 'audiobook', 'downloading'), ('b3', 'ebook', 'wanted'), ('b2', 'audiobook', 'wanted')]
    assert answer['counts'] == {'ebook': 1, 'audiobook': 2} and answer['total'] == 3
    assert (answer['books'][2]['lastSearch']['result'], answer['books'][2]['lastSearch']['found']) == ('rejected', 3)
    assert answer['books'][1]['lastSearch'] is None
    assert ask(site, 'dataWanted', kind='ebook')['total'] == 1
    assert ask(site, 'dataWanted', q='warbreaker')['total'] == 1
    assert ask(site, 'dataWanted', author='a2')['total'] == 2
    ask(site, 'dataWanted', status=400, kind='x')
    ask(site, 'dataWanted', 'friend', status=403)


def test_search_for_everything(site, monkeypatch):
    change(site, 'dataSearchWanted', status=409)
    monkeypatch.setattr('bookbagofholding.web.book_data.have_providers', lambda: True)
    # the audiobook of b2 and the eBook of b3
    assert change(site, 'dataSearchWanted') == {'started': 2, 'waiting': 0}


@pytest.fixture
def provider(monkeypatch):
    """ A provider with the releases in the list that this returns """
    results = []
    monkeypatch.setattr(bookbagofholding, 'USE_NZB', lambda: 1)
    for kind in ('TOR', 'RSS', 'DIRECT'):
        monkeypatch.setattr(bookbagofholding, 'USE_' + kind, lambda: 0)
    monkeypatch.setattr(searchbook, 'IterateOverNewzNabSites', lambda book, kind: (results, 1))
    return results


def nzb(title):
    return {'nzbtitle': title, 'nzburl': 'http://nzb/' + quote(title), 'nzbprov': 'Indexer', 'nzbsize': '5000000',
            'nzbdate': '', 'nzbmode': 'nzb', 'priority': 0}


def last_search(library='eBook'):
    row = DBConnection().match("SELECT Result, Found FROM book_searches WHERE BookID='b3' AND Library=?", (library,))
    return tuple(row) if row else None


def test_the_last_search_is_remembered(site, provider):
    searchbook.search_book([{'bookid': 'b3'}], 'eBook')
    assert last_search() == ('nothing', 0)
    provider.append(nzb('Something else entirely'))
    searchbook.search_book([{'bookid': 'b3'}], 'eBook')
    assert last_search() == ('rejected', 1)
    provider.append(nzb('Jayne Lyons - 100% Wolf epub'))
    for answer, result in ((2, 'downloaded'), (0, 'failed'), (None, 'failed')):
        with patch.object(searchbook, 'downloadResult', return_value=answer):
            searchbook.search_book([{'bookid': 'b3'}], 'eBook')
        assert last_search() == (result, 2)
    assert last_search('AudioBook') is None


def test_someone_who_asks_does_not_wait_for_the_delay(site, provider):
    bookbagofholding.CONFIG['DELAYSEARCH'] = 1
    DBConnection().action("INSERT INTO failedsearch (BookID, Library, Interval, Count) VALUES ('b3', 'eBook', 9, 0)")
    searchbook.search_book([{'bookid': 'b3'}], 'eBook')
    assert last_search() is None
    searchbook._search_asked(['b3'], 'eBook')
    assert last_search() == ('nothing', 0)
    bookbagofholding.CONFIG['DELAYSEARCH'] = 0


def test_a_book_is_searched_once_at_a_time(monkeypatch):
    monkeypatch.setattr(searchbook, '_recent', [])
    with patch.object(searchbook.threading, 'Thread') as thread:
        try:
            assert searchbook.search_now(['x', 'y'], 'eBook') == 2
            assert searchbook.search_now(['x', 'z'], 'eBook') == 1
            assert searchbook.search_now(['x'], 'eBook') == 0
            assert thread.call_count == 2
        finally:
            searchbook.SEARCHING.clear()
    searchbook.SEARCHING.add(('x', 'eBook'))
    with patch.object(searchbook, 'search_books', side_effect=ValueError):
        with pytest.raises(ValueError):
            searchbook._search_asked(['x'], 'eBook')
    assert not searchbook.SEARCHING


# RELEASES #########################################################


def result(title, size='5000000', url='http://nzb/1?a=b%20c'):
    return {'title': title, 'provider': 'Indexer', 'size': size, 'date': 'Fri, 01 Jan 1970 00:00:00 +0100',
            'url': quote(url, safe=''), 'mode': 'nzb', 'score': 1}


def test_releases(site, monkeypatch):
    monkeypatch.setattr('bookbagofholding.web.book_data.have_providers', lambda: True)
    found = [result('Something else', url='http://nzb/2'), result('Brandon Sanderson - Warbreaker sample epub'),
             result('Brandon Sanderson - Warbreaker epub'),
             result('Brandon.Sanderson.Warbreaker', size='500000000', url='http://nzb/3')]
    with patch.object(books, 'searchItem', return_value=found):
        answer = ask(site, 'dataReleases', 'friend', BookID='b2', kind='ebook')['releases']
        assert (answer[0]['title'], answer[0]['problem']) == ('Brandon Sanderson - Warbreaker epub', '')
        assert answer[0]['url'] == 'http://nzb/1?a=b%20c' and answer[0]['date'] == '' and answer[0]['score'] == 100
        problems = {r['title']: r['problem'] for r in answer[1:]}
        assert problems['Brandon Sanderson - Warbreaker sample epub'] == 'Contains sample'
        assert problems['Brandon.Sanderson.Warbreaker'].startswith('Too large')
        assert problems['Something else'] == 'Below your match score of 80'

        change(site, 'dataBlockRelease', 'friend', BookID='b2', kind='ebook', url='http://nzb/9', provider='Indexer',
               title='Brandon Sanderson - Warbreaker epub')
        blocked = [r for r in ask(site, 'dataReleases', BookID='b2', kind='ebook')['releases'] if r['blocked']]
        assert [r['problem'] for r in blocked] == ['You blocked it']
        assert not any(r['blocked'] for r in ask(site, 'dataReleases', BookID='b2', kind='audiobook')['releases'])
    ask(site, 'dataReleases', 'guest', status=403, BookID='b2', kind='ebook')


def test_releases_look_in_every_category_when_there_are_none(site, monkeypatch):
    monkeypatch.setattr('bookbagofholding.web.book_data.have_providers', lambda: True)
    with patch.object(books, 'searchItem', side_effect=[[], [result('x')]]) as search:
        assert len(ask(site, 'dataReleases', BookID='b2', kind='audiobook')['releases']) == 1
        assert [call.args[2] for call in search.call_args_list] == ['audio', 'general']
    with patch.object(books, 'searchItem', side_effect=ValueError('broken')):
        ask(site, 'dataReleases', status=500, BookID='b2', kind='ebook')


def test_download_a_release(site):
    values = {'BookID': 'b2', 'kind': 'ebook', 'url': 'http://nzb/1', 'provider': 'Indexer', 'mode': 'nzb', 'size': '5'}
    with patch('bookbagofholding.webServe.NZBDownloadMethod', return_value=(True, '')) as method, \
            patch('bookbagofholding.webServe.scheduleJob'):
        change(site, 'dataDownloadRelease', 'friend', **values)
        method.assert_called_once_with('b2', 'Warbreaker', 'http://nzb/1', 'eBook')
    with patch('bookbagofholding.webServe.NZBDownloadMethod', return_value=(False, 'SABnzbd is away.')):
        assert 'SABnzbd is away.' in change(site, 'dataDownloadRelease', status=502, **values)['message']
    assert DBConnection().match("SELECT Status FROM wanted WHERE BookID='b2'")['Status'] == 'Failed'
    change(site, 'dataDownloadRelease', status=400, **{**values, 'url': 'file:///etc/passwd'})


def test_score():
    bookbagofholding.CONFIG.update({'EBOOK_TYPE': 'epub, mobi, pdf'})
    score = lambda title: resultlist.release_score('Jane Doe', 'My Story', title, 'eBook')
    assert score('Jane Doe My Story') == 100
    assert score('Jane Doe My Story epub') == 103 and score('Jane Doe My Story pdf') == 101
    assert score('Jane Doe My Story more words') == 98


# EDIT #############################################################


def values(**changed):
    return {'BookID': 'b2', 'title': 'Warbreaker', 'subtitle': '', 'author': 'Brandon Sanderson', 'released': '2009',
            'series': '', 'number': '', 'genre': 'Fantasy', 'language': 'en', 'description': 'New', 'keep': '1', **changed}


def test_edit(site):
    change(site, 'dataSaveBook', **values(title='War & Breaker', author='jayne lyons', series='Wolves', number='2'))
    row = book('b2')
    assert (row['BookName'], row['AuthorID'], row['SeriesDisplay'], row['Manual']) == ('War & Breaker', 'a2', 'Wolves #2', '1')
    answer = ask(site, 'dataEditBook', BookID='b2')
    assert (answer['series'], answer['number'], answer['keep'], answer['author']) == ('Wolves', '2', True, 'Jayne Lyons')
    change(site, 'dataSaveBook', **values(series='', number=''))
    assert book('b2')['SeriesDisplay'] == '' and not DBConnection().match("SELECT * FROM member WHERE BookID='b2'")


@pytest.mark.parametrize('wrong', [{'title': ' '}, {'released': '2009-13'}, {'released': 'soon'}, {'author': 'Nobody'}])
def test_wrong_values_are_not_saved(site, wrong):
    change(site, 'dataSaveBook', status=400, **values(**{'description': 'Changed', **wrong}))
    assert book('b2')['BookDesc'] != 'Changed'


def test_a_description_keeps_its_markup(site):
    DBConnection().action("UPDATE books SET BookDesc='<p>Old</p>' WHERE BookID='b2'")
    change(site, 'dataSaveBook', **values(description='Old'))
    assert book('b2')['BookDesc'] == '<p>Old</p>'


def test_covers(site):
    folder = site.tmp / 'cache' / 'book'
    (folder / 'b2_ol.jpg').write_bytes(b'\xff\xd8\xff picture')
    with patch('bookbagofholding.web.book_data.getBookCover',
               lambda bookid, source: ('cache/book/b2_ol.jpg' if source == 'openlibrary' else None, source)):
        covers = ask(site, 'dataCovers', BookID='b2')['covers']
    assert [c['label'] for c in covers] == ['Open Library'] and covers[0]['link'].startswith('cache/book/b2_ol.jpg?v=')
    change(site, 'dataSetCover', BookID='b2', source='openlibrary')
    assert (folder / 'b2.jpg').read_bytes() == b'\xff\xd8\xff picture' and book('b2')['BookImg'] == 'cache/book/b2.jpg'
    with patch.object(books, 'fetchURL', return_value=(b'<html>', True)):
        assert 'not a picture' in change(site, 'dataSetCover', status=400, BookID='b2', address='https://x/y')['message']
    change(site, 'dataSetCover', status=400, BookID='b2', address='file:///etc/passwd')
    change(site, 'dataSetCover', status=400, BookID='b2', source='../../x')
    assert (folder / 'b2.jpg').read_bytes() == b'\xff\xd8\xff picture'


def test_upload_a_cover(site):
    body = (b'--x\r\nContent-Disposition: form-data; name="BookID"\r\n\r\nb2\r\n--x\r\nContent-Disposition: form-data; '
            b'name="picture"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n\x89PNG\r\n\x1a\nrest\r\n--x--\r\n')
    answer = site.get('/dataSetCover', 'admin', method='POST', **{
        **AJAX, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
        'CONTENT_TYPE': 'multipart/form-data; boundary=x'})
    assert answer['status'] == 200, answer
    assert (site.tmp / 'cache' / 'book' / 'b2.jpg').read_bytes() == b'\x89PNG\r\n\x1a\nrest'
