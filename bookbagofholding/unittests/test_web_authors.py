#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests what the new pages about authors and series ask for, through the real handlers.
"""

import io
import json
import os
import time
import uuid
from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import bulkadd, importer, metadata_jobs, webServe
from bookbagofholding.database import DBConnection
from bookbagofholding.unittests.test_web_access import AJAX
from bookbagofholding.unittests.test_web_books import ask, book, change, site  # noqa: F401
from bookbagofholding.web import adding, authors, books

PNG = b'\x89PNG\r\n\x1a\n picture'


@pytest.fixture
def library(site):  # noqa: F811
    myDB = DBConnection()
    myDB.action("INSERT INTO authors (AuthorID, AuthorName, Status) VALUES ('a3', 'Émile Zola', 'Paused')")
    myDB.action("INSERT INTO authors (AuthorID, AuthorName, Status) VALUES ('a4', '50 Cent', 'Ignored')")
    myDB.action("INSERT INTO series (SeriesID, SeriesName, Status) VALUES (7, 'Mistborn', 'Active')")
    for bookid, number in (('b1', '10'), ('b2', '2'), ('b3', ''), ('b4', '1')):
        myDB.action("INSERT INTO member (SeriesID, BookID, WorkID, SeriesNum) VALUES (7, ?, '', ?)", (bookid, number))
    os.makedirs(os.path.join(bookbagofholding.CACHEDIR, 'author'), exist_ok=True)
    return site


def upload(site, name, field, content, role='admin', **values):  # noqa: F811
    line = uuid.uuid4().hex
    parts = ['--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (line, n, v) for n, v in values.items()]
    body = ''.join(parts).encode() + (
        '--%s\r\nContent-Disposition: form-data; name="%s"; filename="x"\r\nContent-Type: application/octet-stream\r\n\r\n'
        % (line, field)).encode() + content + ('\r\n--%s--\r\n' % line).encode()
    answer = site.get('/' + name, role, method='POST', **{
        **AJAX, 'wsgi.input': io.BytesIO(body), 'CONTENT_LENGTH': str(len(body)),
        'CONTENT_TYPE': 'multipart/form-data; boundary=' + line})
    return answer['status'], json.loads(answer['body'])


def author(authorid):
    return authors.find(authorid)


def names(answer):
    return [row['name'] for row in answer['authors']]


# THE LIST #########################################################


def test_list_has_everyone_we_follow_with_their_numbers(library):
    found = ask(library, 'dataAuthors')
    assert names(found) == ['Brandon Sanderson', 'Jayne Lyons'] and found['total'] == 2
    assert found['counts'] == {'following': 2, 'paused': 1, 'ignored': 1, 'nothing': 2, 'all': 3}
    first, second = found['authors']
    assert first['kinds'] == {'ebook': {'have': 1, 'wanted': 0, 'missing': 1},
                              'audiobook': {'have': 0, 'wanted': 1, 'missing': 2}}
    assert second['books'] == 1  # the other one is ignored
    assert first['state'] == 'following' and not first['loading'] and first['image'] == ''


def test_list_can_be_searched_and_sorted(library):
    assert names(ask(library, 'dataAuthors', view='all', letter='j')) == ['Jayne Lyons']
    assert names(ask(library, 'dataAuthors', view='all', letter='#')) == ['Émile Zola']
    assert names(ask(library, 'dataAuthors', q='sand bran')) == ['Brandon Sanderson']
    assert names(ask(library, 'dataAuthors', q='%')) == []
    assert names(ask(library, 'dataAuthors', sort='ebook', direction='asc')) == ['Jayne Lyons', 'Brandon Sanderson']
    assert names(ask(library, 'dataAuthors', sort='wanted', direction='desc')) == ['Jayne Lyons', 'Brandon Sanderson']
    assert names(ask(library, 'dataAuthors', view='ignored')) == ['50 Cent']
    assert names(ask(library, 'dataAuthors', view='nothing', sort='nonsense')) == ['Jayne Lyons', 'Émile Zola']
    assert names(ask(library, 'dataAuthors', view='all', offset='2')) == ['Émile Zola']


def test_list_shows_who_is_loading(library):
    metadata_jobs.stop()
    change(library, 'dataRefreshAuthors', AuthorIDs='a3')
    row = ask(library, 'dataAuthors', view='paused')['authors'][0]
    assert row['loading'] and row['state'] == 'paused'  # it stays paused when it is done


# ONE AUTHOR #######################################################


def test_author_has_counts_for_the_tabs_and_what_is_missing(library):
    found = ask(library, 'dataAuthor', AuthorID='a1')
    assert found['counts'] == {'all': 2, 'library': 1, 'wanted': 1, 'skipped': 2, 'ignored': 0}
    assert found['kinds']['ebook'] == {'have': 1, 'wanted': 0, 'missing': 1, 'new': {'wanted': False, 'own': False}}
    assert found['kinds']['audiobook']['wanted'] == 1
    assert found['series'] == 1 and found['loading'] is None and found['state'] == 'following'
    ask(library, 'dataAuthor', AuthorID='nobody', status=404)


def test_author_who_waits_for_the_source(library):
    metadata_jobs.stop()
    change(library, 'dataRefreshAuthors', AuthorIDs='a1,a2')
    assert ask(library, 'dataAuthor', AuthorID='a1')['loading'] == {'running': False, 'ahead': 0, 'reason': ''}
    assert ask(library, 'dataAuthor', AuthorID='a2')['loading']['ahead'] == 1


def test_get_every_missing_book(library):
    found = change(library, 'dataGetAuthors', 'friend', AuthorIDs='a1', kinds='ebook,audiobook')
    assert found == {'count': 3, 'searching': False, 'providers': 0}
    assert book('b1')['Status'] == 'Open' and book('b1')['AudioStatus'] == 'Wanted'
    assert book('b2')['Status'] == 'Wanted' and 'friend' in book('b2')['Requester']
    change(library, 'dataGetAuthors', AuthorIDs='a2', kinds='ebook')
    assert book('b4')['Status'] == 'Ignored'  # someone doesn't want this one
    change(library, 'dataGetAuthors', AuthorIDs='a1', status=400)
    change(library, 'dataGetAuthors', AuthorIDs='zz', kinds='ebook', status=404)
    change(library, 'dataGetAuthors', 'guest', AuthorIDs='a1', kinds='ebook', status=403)


def test_get_only_what_comes_later(library):
    change(library, 'dataGetAuthors', AuthorIDs='a1', kinds='audiobook', what='new')
    assert (author('a1')['NewBooks'], author('a1')['NewAudio']) == (None, 'Wanted')
    assert book('b1')['AudioStatus'] == 'Skipped'
    assert ask(library, 'dataAuthor', AuthorID='a1')['kinds']['audiobook']['new'] == {'wanted': True, 'own': True}


def test_states(library):
    assert change(library, 'dataSetAuthors', AuthorIDs='a1,a2,zz', state='paused') == {'count': 2}
    assert author('a2')['Status'] == 'Paused'
    change(library, 'dataSetAuthors', AuthorIDs='a1', state='following')
    assert author('a1')['Status'] == 'Active'
    change(library, 'dataSetAuthors', AuthorIDs='a1', state='Loading', status=400)
    change(library, 'dataSetAuthors', 'friend', AuthorIDs='a1', state='ignored', status=403)


def test_refresh_everyone(library):
    done = []
    with patch('bookbagofholding.web.author_data.aaUpdate', side_effect=lambda *args: done.append(args)):
        change(library, 'dataRefreshAuthors')
        time.sleep(0.1)
    assert done == [(False, False, library.users['admin'])]
    change(library, 'dataRefreshAuthors', AuthorIDs='zz', status=404)


def test_remove_keeps_the_files_unless_someone_says_so(library):
    folder = library.tmp / 'eBook' / 'Brandon Sanderson' / 'Warbreaker'
    folder.mkdir(parents=True)
    file = folder / 'Warbreaker.epub'
    file.write_text('x')
    DBConnection().action('UPDATE books SET Status="Open", BookFile=? WHERE BookID="b2"', (str(file),))
    with patch.object(books, 'delete_files', return_value=False):
        answer = change(library, 'dataRemoveAuthors', AuthorIDs='a1', files='1', status=500)
    assert 'Brandon Sanderson' in answer['message'] and author('a1')
    change(library, 'dataRemoveAuthors', AuthorIDs='a2')
    assert not author('a2') and not book('b3')
    change(library, 'dataRemoveAuthors', AuthorIDs='a1', files='1')
    assert not author('a1') and not book('b2') and not folder.exists()


def test_scan_needs_a_folder(library):
    change(library, 'dataScanAuthor', AuthorID='a1', kind='ebook', status=409)
    (library.tmp / 'eBook' / 'Brandon Sanderson').mkdir()
    with patch.object(webServe, 'LibraryScan') as scan:
        change(library, 'dataScanAuthor', AuthorID='a1', kind='ebook')
        time.sleep(0.1)
    assert scan.call_args[0][1:3] == ('eBook', 'a1')
    change(library, 'dataScanAuthor', AuthorID='a1', kind='ebook,audiobook', status=404)


def test_edit(library):
    assert ask(library, 'dataEditAuthor', AuthorID='a1') == {
        'name': 'Brandon Sanderson', 'born': '', 'died': '', 'image': '', 'keep': False,
        'new': {'ebook': '', 'audiobook': ''}}
    values = {'AuthorID': 'a1', 'name': ' B.  Sanderson ', 'born': '1975-12-19', 'keep': '1', 'ebook': 'wanted',
              'audiobook': 'skipped'}
    change(library, 'dataSaveAuthor', **values)
    row = author('a1')
    assert (row['AuthorName'], row['AuthorBorn'], row['AuthorDeath'], str(row['Manual'])) == \
        ('B. Sanderson', '1975-12-19', None, '1')
    assert (row['NewBooks'], row['NewAudio']) == ('Wanted', 'Skipped')
    change(library, 'dataSaveAuthor', AuthorID='a1', name='B. Sanderson', ebook='')
    assert (author('a1')['NewBooks'], author('a1')['NewAudio']) == (None, 'Skipped')
    for wrong in ({'name': ''}, {'name': 'jayne lyons'}, {'name': 'x', 'born': '1975'}, {'name': 'x', 'died': '2001-02-30'}):
        change(library, 'dataSaveAuthor', AuthorID='a1', status=400, **wrong)


def test_portrait(library):
    status, answer = upload(library, 'dataSetPortrait', 'picture', PNG, AuthorID='a1')
    assert status == 200 and answer['image'].startswith('cache/author/a1.jpg?v=')
    assert ask(library, 'dataAuthor', AuthorID='a1')['image'] == answer['image']
    assert upload(library, 'dataSetPortrait', 'picture', b'<html>', AuthorID='a1')[0] == 400
    change(library, 'dataSetPortrait', AuthorID='a1', status=400)


# SERIES ###########################################################


def test_series_are_in_order(library):
    found = ask(library, 'dataSeries', SeriesID='7')
    assert found['name'] == 'Mistborn'
    assert [(b['id'], b['number']) for b in found['books']] == [('b2', '2'), ('b1', '10'), ('b3', '')]
    assert [s['name'] for s in ask(library, 'dataAuthorSeries', AuthorID='a1')['series']] == ['Mistborn']
    ask(library, 'dataSeries', SeriesID='8', status=404)
    ask(library, 'dataAuthorSeries', AuthorID='zz', status=404)


def test_get_the_rest_of_a_series(library):
    found = change(library, 'dataGetSeries', SeriesID='7', kinds='ebook')
    assert found['count'] == 2  # one is there, and one is ignored
    assert book('b2')['Status'] == 'Wanted' and book('b4')['Status'] == 'Ignored'
    change(library, 'dataGetSeries', SeriesID='8', kinds='ebook', status=404)


def test_series_page_only_has_a_new_version(library):
    assert library.get('/seriesMembers?seriesid=7', 'friend')['headers']['Location'].endswith('/books')


# ADD ##############################################################


def result(title, author_name, bookid='g1', close=100):
    return {'bookid': bookid, 'bookname': title, 'authorname': author_name, 'author_fuzz': close, 'booksub': '',
            'bookdate': '2001-01-01', 'bookimg': 'https://x/y.jpg'}


def test_find_authors(library):
    found = [result('Elantris', 'Brandon Sanderson'), result('Steelheart', 'Brandon Sanderson'),
             result('About Brandon', 'Someone Else', close=20), result('Other', 'Brandon Sand', close=90)]
    with patch.object(adding, 'search_with_error', return_value=(found, '')):
        answer = ask(library, 'dataFindAuthors', 'friend', q='brandon sand')
    assert answer['authors'] == [
        {'name': 'Brandon Sanderson', 'knownFor': ['Elantris', 'Steelheart'], 'id': 'a1'},
        {'name': 'Brandon Sand', 'knownFor': ['Other'], 'id': ''}]
    with patch.object(adding, 'search_with_error', return_value=([], 'Hardcover is down')):
        assert ask(library, 'dataFindAuthors', q='xx', status=502)['message'] == 'Hardcover is down'
    ask(library, 'dataFindAuthors', q='x', status=400)
    assert ask(library, 'dataSources')['first'] == 'google'


def loaded(authorid):
    metadata_jobs.wait(metadata_jobs.find_job('author', authorid)['JobID'], 20)
    return author(authorid)


@pytest.mark.parametrize('what, kinds, ebooks, new', [
    ('all', 'ebook', 'Wanted', ('Wanted', 'Skipped')),
    ('new', 'ebook,audiobook', 'Skipped', ('Wanted', 'Wanted')),
    ('none', '', 'Skipped', ('Skipped', 'Skipped')),
])
def test_add_author(library, google, what, kinds, ebooks, new):
    bookbagofholding.CONFIG['NEWAUTHOR_AUDIO'] = 'Wanted'  # a choice goes before the settings
    google.library = {'Alma Rivers': ['Ink', 'Rose']}
    authorid = change(library, 'dataAddAuthor', 'friend', name='Alma Rivers', what=what, kinds=kinds)['id']
    row = loaded(authorid)
    assert (row['NewBooks'], row['NewAudio']) == new
    found = DBConnection().select('SELECT Status, AudioStatus FROM books WHERE AuthorID=?', (authorid,))
    assert found and {(b['Status'], b['AudioStatus']) for b in found} == {(ebooks, 'Skipped')}


def test_add_an_author_that_we_have(library):
    DBConnection().action("UPDATE authors SET NewBooks='Wanted', Status='Paused' WHERE AuthorID='a1'")
    assert change(library, 'dataAddAuthor', name='Brandon Sanderson', what='none') == {'id': 'a1'}
    assert (author('a1')['NewBooks'], author('a1')['Status']) == ('Wanted', 'Paused')
    change(library, 'dataAddAuthor', name='Brandon Sanderson', what='all', kinds='audiobook')
    assert book('b1')['AudioStatus'] == 'Wanted' and author('a1')['NewAudio'] == 'Wanted'
    assert author('a1')['Status'] == 'Active'
    change(library, 'dataAddAuthor', name='x', status=400)
    change(library, 'dataAddAuthor', name='Someone', what='all', status=400)


def test_new_books_follow_the_choice_for_the_author(library, google):
    google.library = {'Alma Rivers': ['Ink', 'Rose']}
    authorid = change(library, 'dataAddAuthor', name='Alma Rivers', what='new', kinds='audiobook')['id']
    loaded(authorid)
    first = DBConnection().match('SELECT BookID FROM books WHERE AuthorID=?', (authorid,))['BookID']
    DBConnection().action('DELETE FROM books WHERE BookID=?', (first,))
    change(library, 'dataRefreshAuthors', AuthorIDs=authorid)
    loaded(authorid)
    assert (book(first)['Status'], book(first)['AudioStatus']) == ('Skipped', 'Wanted')


def test_add_a_list(library):
    with patch.object(bulkadd, 'start_bulk_add', return_value=(True, '')) as start:
        change(library, 'dataAddAuthors', 'friend', names='A\nB', kinds='ebook')
    assert start.call_args[0] == ('A\nB', library.users['friend'], ['eBook'])
    with patch.object(bulkadd, 'start_bulk_add', return_value=(False, 'Busy')):
        assert change(library, 'dataAddAuthors', names='A', status=409)['message'] == 'Busy'
    assert change(library, 'dataStopAuthors') == {'stopped': False}


def test_find_and_add_a_book(library, google):
    with patch.object(adding, 'search_with_error', return_value=([result('Elantris', 'B. S.'), result('W', 'B', 'b2')], '')):
        found = ask(library, 'dataFindBooks', q='elantris')['books']
    assert [(b['id'], b['known'], b['released']) for b in found] == [('g1', False, '2001'), ('b2', True, '2001')]
    with patch.object(importer, 'import_book') as job, patch.object(adding, 'import_book', job):
        job.return_value = {'Status': metadata_jobs.PENDING, 'Reason': ''}
        answer = change(library, 'dataAddBook', BookID='g1', title='Elantris', kinds='audiobook', search='1')
    assert answer['id'] == '' and 'queue' in answer['message']
    assert (job.call_args[1]['ebook'], job.call_args[1]['audio'], job.call_args[1]['search_now']) == \
        ('Skipped', 'Wanted', True)
    change(library, 'dataAddBook', BookID='g1', status=400)


CSV = '\ufeffBook Id,Title,Author,ISBN,ISBN13\n' \
      '99,Warbreaker,"Sanderson, Brandon","=""0123""",""\n' \
      '98,Unknown Book,Jane Doe,"=""""","=""9780306406157"""\n' \
      ',No author,,,\n,,,,\n'


def test_csv(library):
    status, answer = upload(library, 'dataReadCsv', 'file', CSV.encode(), 'friend')
    assert status == 200
    first, second, third = answer['rows']
    assert first['match'] == {'id': 'b2', 'title': 'Warbreaker', 'author': 'Brandon Sanderson',
                              'states': {'ebook': 'skipped', 'audiobook': 'wanted'}}
    assert second['isbn'] == '9780306406157' and second['match'] is None and third['author'] == ''
    metadata_jobs.stop()
    rows = json.dumps([{**first, 'id': 'b2'}, second, third, 5])
    assert change(library, 'dataImportCsv', 'friend', rows=rows, kinds='ebook,audiobook') == {'wanted': 1, 'waiting': 1}
    assert book('b2')['Status'] == 'Wanted'
    assert DBConnection().match("SELECT count(*) AS n FROM metadata_jobs WHERE JobType='csv'")['n'] == 2
    change(library, 'dataImportCsv', rows='x', kinds='ebook', status=400)
    change(library, 'dataImportCsv', rows='[]', status=400)


@pytest.mark.parametrize('content, problem', [
    (b'name,writer\na,b\n', 'must have a column'),
    (b'Title,Author\n', 'no books'),
    (b'Title,Author\n' + b'a,b\n' * 2001, 'has 2,001 books'),
    (b'x' * (adding.MAX_CSV + 1), 'too large'),
])
def test_wrong_csv(library, content, problem):
    status, answer = upload(library, 'dataReadCsv', 'file', content)
    assert status == 400 and problem in answer['message']


def test_csv_from_a_spreadsheet(library):
    rows, problem = adding.read_csv('Title;Author\nCafé;José\n'.encode('cp1252'))
    assert not problem and rows[0]['title'] == 'Café' and rows[0]['author'] == 'José'
