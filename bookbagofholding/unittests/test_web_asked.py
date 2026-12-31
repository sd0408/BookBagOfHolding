#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests the search box, and the requests of friends, through the real handlers.
"""

from unittest.mock import patch

import pytest

from bookbagofholding import bookrequests, bulkadd, csvfile, importer, metadata_jobs, searchbook
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata.record import Result
from bookbagofholding.unittests.test_web_books import ask, book, change, site  # noqa: F401
from bookbagofholding.web import adding, asked, auth, books


@pytest.fixture
def library(site):  # noqa: F811
    metadata_jobs.stop()
    return site


def requests(library, role='friend', **query):
    return [(r['title'], r['kind'], r['state']) for r in ask(library, 'dataRequests', role, **query)['requests']]


def first(library, role='friend'):
    return ask(library, 'dataRequests', role)['requests'][0]['id']


def get(library, bookid, kinds='ebook', role='friend'):
    return change(library, 'dataGetBooks', role, BookIDs=bookid, kinds=kinds)


# SEARCH ###########################################################


def test_search_in_the_library(library):
    found = ask(library, 'dataSearch', 'guest', q='sanderson')
    assert [b['id'] for b in found['books']] == ['b1', 'b2'] and found['total'] == 2  # the one that is there first
    assert found['authors'] == [{'id': 'a1', 'name': 'Brandon Sanderson', 'image': '', 'books': 0}]
    assert [b['id'] for b in ask(library, 'dataSearch', q='war')['books']] == ['b2']
    assert ask(library, 'dataSearch', q='%') ['authors'] == []
    assert ask(library, 'dataSearch', q=' ') == {'books': [], 'total': 0, 'authors': []}


def test_the_new_pages(library):
    for name in ('search', 'searchForAuthor', 'bookRequests', 'readingList'):
        (library.tmp / 'frontend' / (name + '.html')).write_text('new ' + name)
    for name in ('bookRequests', 'readingList'):
        assert library.get('/' + name, 'guest')['body'] == 'new ' + name
    assert library.get('/search?name=x', 'friend')['body'] == 'new search'
    assert library.get('/searchForAuthor', 'friend')['body'] == 'new searchForAuthor'


# REQUESTS #########################################################


def test_a_friend_follows_a_request(library):
    get(library, 'b2')
    get(library, 'b1', 'ebook,audiobook')  # the eBook is there already
    assert requests(library) == [('The Hero of Ages', 'audiobook', 'wanted'), ('Warbreaker', 'ebook', 'wanted')]
    assert ask(library, 'dataSession', 'friend')['requests'] == 2
    row = ask(library, 'dataRequests', 'manager')['requests'][0]
    assert (row['by'], row['author'], row['bookId'], row['lastSearch']) == ('friend', 'Brandon Sanderson', 'b1', None)
    assert requests(library, 'guest') == []
    with patch.object(asked, 'SEARCHING', {('b2', 'eBook')}):
        assert requests(library)[1][2] == 'searching'
    myDB = DBConnection()
    myDB.action("UPDATE books SET Status='Snatched' WHERE BookID='b2'")
    myDB.action("UPDATE books SET AudioStatus='Open' WHERE BookID='b1'")
    assert [r[2] for r in requests(library)] == ['ready', 'downloading']
    assert requests(library, view='open') == [('Warbreaker', 'ebook', 'downloading')]
    assert requests(library, view='ready') == [('The Hero of Ages', 'audiobook', 'ready')]
    assert ask(library, 'dataSession', 'friend')['requests'] == 1


def test_only_friends_make_requests(library):
    for role in ('admin', 'manager'):
        get(library, 'b2', role=role)
    assert requests(library, 'admin') == []


def test_take_a_request_back(library):
    get(library, 'b2')
    change(library, 'dataStopRequest', 'friend', RequestID=first(library))
    assert requests(library) == [] and book('b2')['Status'] == 'Skipped'
    change(library, 'dataStopRequest', 'friend', RequestID='99', status=404)
    get(library, 'b2', 'audiobook')  # an admin wanted this one before
    change(library, 'dataStopRequest', 'friend', RequestID=first(library))
    assert book('b2')['AudioStatus'] == 'Wanted'


def test_two_friends_ask_for_the_same_book(library):
    get(library, 'b2')
    myDB = DBConnection()
    myDB.action("INSERT INTO users (UserID, UserName, Password, Perms, Role) VALUES ('u9', 'other', 'x', ?, 'friend')",
                (auth.PERM_FRIEND,))
    bookrequests.remember('u9', ['b2'], 'eBook')
    assert len(requests(library, 'admin')) == 2 and len(requests(library)) == 1
    theirs = [r['id'] for r in ask(library, 'dataRequests', 'admin')['requests'] if r['by'] == 'other'][0]
    change(library, 'dataStopRequest', 'friend', RequestID=theirs, status=404)
    change(library, 'dataStopRequest', 'friend', RequestID=first(library))
    assert book('b2')['Status'] == 'Wanted'  # the other one still waits
    row = asked.find({'UserID': 'u9', 'Role': 'friend', 'Perms': auth.PERM_FRIEND}, theirs)
    asked.take_back({'UserID': 'u9', 'UserName': 'other'}, row)
    assert book('b2')['Status'] == 'Skipped'
    bookrequests.remember('u9', ['b2'], 'eBook')
    myDB.action("DELETE FROM users WHERE UserID='u9'")
    assert requests(library, 'admin') == []


def test_a_manager_stops_a_request(library):
    get(library, 'b2')
    change(library, 'dataStopRequest', 'manager', RequestID=first(library))
    assert requests(library) == [('Warbreaker', 'ebook', 'stopped')] and book('b2')['Status'] == 'Skipped'
    get(library, 'b2')  # asked again
    assert requests(library) == [('Warbreaker', 'ebook', 'wanted')]
    myDB = DBConnection()
    myDB.action("UPDATE books SET Status='Snatched' WHERE BookID='b2'")
    myDB.action("INSERT INTO wanted (BookID, NZBtitle, Status, AuxInfo, Source, DownloadID) "
                "VALUES ('b2', 'Warbreaker', 'Snatched', 'eBook', 'SABNZBD', '7')")
    change(library, 'dataStopRequest', 'friend', RequestID=first(library), status=409)
    with patch.object(books, 'delete_task') as delete:
        change(library, 'dataStopRequest', 'manager', RequestID=first(library))
    delete.assert_called_once_with('SABNZBD', '7', True)
    assert book('b2')['Status'] == 'Skipped' and not myDB.select('SELECT * FROM wanted')
    change(library, 'dataStopRequest', 'guest', RequestID='1', status=403)


def new_book(bookid, *args):
    """ Like library.add_book in metadata/, for a book that the source knows """
    DBConnection().action("INSERT INTO books (BookID, AuthorID, BookName, Status, AudioStatus) "
                          "VALUES ('x1', 'a1', 'Elantris', ?, ?)", args)
    return Result(saved_as='x1')


def add(library, **values):
    with patch.object(adding.metadata_jobs, 'wait', lambda jobid, seconds=None: metadata_jobs.get_job(jobid)):
        return change(library, 'dataAddBook', 'friend', **{'BookID': 'hc:5', 'title': 'Elantris', 'kinds': 'ebook', **values})


def run(kind='book', key='hc:5'):
    import json
    job = metadata_jobs.find_job(kind, key)
    handler = importer.book_job if kind == 'book' else csvfile.csv_job
    handler(json.loads(job['Params']))


def test_request_a_book_that_is_not_in_the_library(library):
    add(library)
    add(library, kinds='audiobook')
    assert requests(library) == [('Elantris', 'audiobook', 'lookup'), ('Elantris', 'ebook', 'lookup')]
    assert ask(library, 'dataSession', 'friend')['requests'] == 2
    change(library, 'dataStopRequest', 'friend', RequestID=first(library))
    with patch.object(importer.library, 'add_book', side_effect=new_book):
        run()
    assert (book('x1')['Status'], book('x1')['AudioStatus']) == ('Wanted', 'Skipped')
    assert requests(library) == [('Elantris', 'ebook', 'wanted')]


def test_a_request_can_be_taken_back_during_the_lookup(library):
    add(library)
    change(library, 'dataStopRequest', 'friend', RequestID=first(library))
    with patch.object(importer.library, 'add_book') as found:
        run()
    assert not found.called
    add(library)
    DBConnection().action('UPDATE metadata_jobs SET Status=?', (metadata_jobs.NOT_FOUND,))
    assert requests(library) == [('Elantris', 'ebook', 'unknown')]
    assert ask(library, 'dataSession', 'friend')['requests'] == 0


def test_lists_are_requests_too(library):
    friend = DBConnection().match("SELECT UserID FROM users WHERE UserName='friend'")['UserID']
    bulkadd.author_loaded('a1', ('eBook',), friend)
    assert requests(library) == [('Warbreaker', 'ebook', 'wanted')]
    csvfile.queue_csv_item('The Hero of Ages', 'Brandon Sanderson', 'AudioBook', friend)
    run('csv', 'AudioBook:Brandon Sanderson:The Hero of Ages')
    assert requests(library)[0] == ('The Hero of Ages', 'audiobook', 'wanted')


def test_follow_the_author_of_a_new_book(library):
    with patch.object(adding, 'add_author') as follow:
        add(library, follow='Robin Hobb')
        assert follow.call_args[0][1:] == ('Robin Hobb', 'new', [books.EBOOK])
        add(library)
        assert follow.call_count == 1


def test_search_now_for_a_request(library):
    with patch.object(searchbook, 'have_providers', lambda: 1), patch.object(searchbook, 'search_now') as search, \
            patch.object(importer.library, 'add_book', side_effect=new_book):
        add(library, search='1')
        run()
    search.assert_called_once_with(['x1'], 'eBook')
