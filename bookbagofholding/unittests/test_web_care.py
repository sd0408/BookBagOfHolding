#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests the pages of Review and Maintenance through the real handlers.
"""

import csv
import io
import os
import threading
import time
from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import importer, librarysync, metadata_jobs
from bookbagofholding.database import DBConnection, add_unmatched_file
from bookbagofholding.metadata import identity, migrate
from bookbagofholding.metadata.record import Book
from bookbagofholding.unittests.test_web_access import AJAX
from bookbagofholding.unittests.test_web_books import ask, book, change, site  # noqa: F401
from bookbagofholding.web import adding, books, care, review


def join(name):
    for thread in threading.enumerate():
        if thread.name == name:
            thread.join(30)


# THE SAME BOOK ####################################################


@pytest.fixture
def questions(site):  # noqa: F811
    metadata_jobs.stop()
    db = DBConnection()
    for sourceid, title, ours in (('hc:1', 'The Hero of Ages. A Novel', 'b1'), ('hc:2', 'Warbreakers', 'b2')):
        found = Book(id=sourceid, source='hardcover', title=title, author='Brandon Sanderson', date='2012',
                     link='https://example.com/' + sourceid)
        identity.ask(db, found, 'a1', ours, 'The titles are very similar.')
    yield site
    metadata_jobs.stop()


def test_questions(questions):
    found = ask(questions, 'dataQuestions', 'manager')
    assert found['total'] == 2
    first = found['questions'][0]  # the one that we have
    assert first['ours'] == {
        'id': 'b1', 'title': 'The Hero of Ages', 'subtitle': '', 'released': '2008', 'isbn': '', 'cover': '', 'link': '',
        'states': {'ebook': 'have', 'audiobook': 'skipped'}}
    assert (first['theirs']['title'], first['theirs']['released'], first['source']) == (
        'The Hero of Ages. A Novel', '2012', 'Hardcover')
    assert ask(questions, 'dataQuestions', q='warb')['total'] == 1
    assert ask(questions, 'dataSession', 'manager')['review'] == 2
    ask(questions, 'dataQuestions', 'friend', status=403)
    change(questions, 'dataAnswer', 'friend', status=403, id=first['id'], answer='same')


def test_the_same_book_and_undo(questions):
    first = ask(questions, 'dataQuestions')['questions'][0]['id']
    change(questions, 'dataAnswer', id=first, answer='same')
    change(questions, 'dataAnswer', id=first, answer='same', status=409)
    assert identity.known(DBConnection(), 'hc:1') == ['b1']
    change(questions, 'dataAnswer', id=first, answer='undo')
    change(questions, 'dataAnswer', id=first, answer='undo', status=409)
    assert identity.known(DBConnection(), 'hc:1') == [] and ask(questions, 'dataQuestions')['total'] == 2
    change(questions, 'dataAnswer', id=first, answer='maybe', status=400)

    change(questions, 'dataAnswer', id=first, answer='same')
    identity.remember(DBConnection(), 'b1', 'hc:1', fingerprint=['x'])
    assert 'already used' in change(questions, 'dataAnswer', id=first, answer='undo', status=409)['message']


def test_different_books_and_undo(questions):
    first = ask(questions, 'dataQuestions')['questions'][0]['id']
    with patch.object(metadata_jobs, '_wake'):
        change(questions, 'dataAnswer', id=first, answer='different')
        job = metadata_jobs.find_job('book', 'hc:1')
        assert job['Status'] == metadata_jobs.PENDING and job['NextTry'] > time.time() + 30
        change(questions, 'dataAnswer', id=first, answer='undo')
        assert metadata_jobs.find_job('book', 'hc:1')['Status'] == metadata_jobs.CANCELLED
        assert ask(questions, 'dataQuestions')['total'] == 2

        # someone else asked for the book too, and that must go on
        change(questions, 'dataAnswer', id=first, answer='different')
        importer.import_book('hc:1', 'Wanted', search_now=True)
        change(questions, 'dataAnswer', id=first, answer='undo', status=409)
        assert metadata_jobs.find_job('book', 'hc:1')['Status'] == metadata_jobs.PENDING


def test_undo_after_the_book_was_added(questions):
    first = ask(questions, 'dataQuestions')['questions'][0]['id']
    with patch.object(review, 'import_book'):
        change(questions, 'dataAnswer', id=first, answer='different')
    DBConnection().action("INSERT INTO books (BookID, AuthorID, BookName) VALUES ('hc:1', 'a1', 'x')")
    assert 'already added' in change(questions, 'dataAnswer', id=first, answer='undo', status=409)['message']


# FILES WITHOUT A BOOK #############################################


@pytest.fixture
def files(site):  # noqa: F811
    bookbagofholding.CONFIG['FOUND_STATUS'] = 'Open'
    for name, library, author, title in (('Sanderson - Warbreakr.epub', 'eBook', 'Sanderson', 'Warbreakr'),
                                         ('wolf.mp3', 'AudioBook', 'Jayne Lyons', '100% Wolf'),
                                         ('zz9.pdf', 'eBook', '', '')):
        path = site.tmp / library / name
        path.parent.mkdir(exist_ok=True)
        path.write_text('x' * 9)
        add_unmatched_file(str(path), library, author, title, extension=path.suffix)
    return site


def names(answer):
    return sorted(file['name'] for file in answer['files'])


def file_id(site, name):  # noqa: F811
    return next(file['id'] for file in ask(site, 'dataFiles')['files'] if name in file['name'])


def test_list_of_files(files):
    found = ask(files, 'dataFiles', 'manager')
    assert found['total'] == 3 and names(found) == ['Sanderson - Warbreakr.epub', 'wolf.mp3', 'zz9.pdf']
    wolf = next(file for file in found['files'] if file['name'] == 'wolf.mp3')
    assert (wolf['kind'], wolf['title'], wolf['size'], wolf['match']) == ('audiobook', '100% Wolf', 9, None)
    assert names(ask(files, 'dataFiles', kind='audiobook')) == ['wolf.mp3']
    assert names(ask(files, 'dataFiles', q='sanderson WARB')) == ['Sanderson - Warbreakr.epub']
    assert ask(files, 'dataFiles', show='ignored')['total'] == 0
    ask(files, 'dataFiles', 'friend', status=403)


def test_books_that_a_file_can_be(files):
    def titles(name, **query):
        return [b['title'] for b in ask(files, 'dataFileChoices', id=file_id(files, name), **query)['books']]
    assert titles('Warbreakr')[0] == 'Warbreaker'
    assert titles('zz9') == []  # the name says nothing
    assert titles('zz9', q='hero sanderson') == ['The Hero of Ages']
    assert titles('zz9', q='100%') == ['100% Wolf']
    ask(files, 'dataFileChoices', id='nonsense', status=404)


def test_choose_the_book(files):
    fileid = file_id(files, 'Warbreakr')
    change(files, 'dataMatchFile', id=fileid, BookID='gone', status=409)
    assert change(files, 'dataMatchFile', id=fileid, BookID='b2') == {'title': 'Warbreaker', 'problem': ''}
    row = book('b2')
    assert row['Status'] == 'Open' and row['BookFile'].endswith('Warbreakr.epub') and row['BookLibrary']
    assert row['AudioStatus'] == 'Wanted' and not row['AudioFile']
    assert ask(files, 'dataFiles')['total'] == 2
    matched = ask(files, 'dataFiles', show='matched')['files'][0]
    assert matched['match'] == {'id': 'b2', 'title': 'Warbreaker'}
    change(files, 'dataChangeFile', ids=fileid, action='forget', status=400)


def test_calibre_gets_the_file_too(files):
    bookbagofholding.CONFIG['IMP_CALIBREDB'] = '/usr/bin/calibredb'
    with patch.object(review, 'calibreImportBook', return_value=(False, 'no')) as calibre:
        answer = change(files, 'dataMatchFile', id=file_id(files, 'Warbreakr'), BookID='b2')
    assert 'Calibre' in answer['problem'] and calibre.call_args.args[1:] == ('b2', 'Brandon Sanderson', 'Warbreaker')
    assert book('b2')['Status'] == 'Open'


def test_a_file_that_is_gone(files):
    (files.tmp / 'eBook' / 'zz9.pdf').unlink()
    fileid = file_id(files, 'zz9')
    assert 'gone' in change(files, 'dataTryFile', id=fileid, status=409)['message']
    change(files, 'dataTryFile', id=fileid, status=404)


def test_try_again(files):
    assert change(files, 'dataTryFile', id=file_id(files, 'zz9'))['bookId'] == ''
    assert change(files, 'dataTryFile', id=file_id(files, 'wolf'))['title'] == '100% Wolf'
    assert book('b3')['AudioStatus'] == 'Open'


def test_try_all(files):
    change(files, 'dataTryFile', id='all')
    join('MATCHFILES')
    found = ask(files, 'dataFiles')
    assert found['trying'] == {'running': False, 'done': 3, 'total': 3, 'matched': 1} and found['total'] == 2


def test_ignore_and_forget(files):
    fileid = file_id(files, 'zz9')
    change(files, 'dataChangeFile', ids=fileid, action='ignore')
    assert names(ask(files, 'dataFiles', show='ignored')) == ['zz9.pdf'] and ask(files, 'dataFiles')['total'] == 2
    change(files, 'dataChangeFile', ids=fileid, action='unignore')
    change(files, 'dataChangeFile', ids=fileid, action='forget')
    assert ask(files, 'dataFiles')['total'] == 2 and (files.tmp / 'eBook' / 'zz9.pdf').exists()
    change(files, 'dataChangeFile', ids=fileid, action='forget', status=404)


def test_ignore_a_few_files(files):
    both = ','.join(file_id(files, name) for name in ('zz9', 'wolf')) + ',gone'
    assert change(files, 'dataChangeFile', ids=both, action='ignore') == {'count': 2}
    assert names(ask(files, 'dataFiles', show='ignored')) == ['wolf.mp3', 'zz9.pdf']
    change(files, 'dataChangeFile', ids='', action='ignore', status=404)


def test_only_files_that_someone_may_see(files, monkeypatch):
    fileid = file_id(files, 'wolf')
    monkeypatch.setattr(bookbagofholding, 'SHOW_AUDIO', 0)
    assert ask(files, 'dataFiles')['total'] == 2
    change(files, 'dataMatchFile', id=fileid, BookID='b3', status=404)


def test_the_old_page_still_matches(files):
    answer = ask(files, 'matchUnmatchedFile', fileid=file_id(files, 'zz9'), bookid='b2')
    assert answer['success'] and book('b2')['Status'] == 'Open'
    answer = ask(files, 'retryMatchUnmatchedFile', fileid=file_id(files, 'wolf'))
    assert (answer['matched'], answer['bookid']) == (True, 'b3')
    answer = ask(files, 'retryMatchUnmatchedFile', fileid=file_id(files, 'Warbreakr'))
    assert (answer['success'], answer['matched']) == (True, False)


# SCANS ############################################################


@pytest.fixture
def library(site, monkeypatch):  # noqa: F811
    for flag in ('EBOOK_UPDATE', 'AUDIO_UPDATE', 'AUTHORS_UPDATE', 'POSTPROCESS_UPDATE'):
        monkeypatch.setattr(bookbagofholding, flag, 0)
    monkeypatch.setattr(librarysync, 'SCANS', {})
    monkeypatch.setattr(care, 'SCANS', librarysync.SCANS)
    monkeypatch.setattr(librarysync, 'setWorkPages', lambda: None)
    bookbagofholding.CONFIG.update({
        'EBOOK_DIR': str(site.tmp / 'eBook'), 'AUDIO_DIR': '', 'FULL_SCAN': 1, 'NOTFOUND_STATUS': 'Skipped',
        'FOUND_STATUS': 'Open', 'IMP_RENAME': 0, 'EBOOK_DEST_FILE': '$Title - $Author'})
    for author in ('Brandon Sanderson', 'Jayne Lyons', 'Zoe'):
        (site.tmp / 'eBook' / author / 'Book').mkdir(parents=True)
    (site.tmp / 'eBook/Brandon Sanderson/Book/Warbreaker - Brandon Sanderson.epub').write_text('x')
    return site


def scan(site, kind='ebook'):  # noqa: F811
    return next(one for one in ask(site, 'dataMaintenance', 'manager')['scans'] if one['kind'] == kind)


def test_scan(library):
    assert scan(library)['finished'] == 0
    change(library, 'dataScan', 'manager', kind='ebook', action='start')
    join('EBOOK_SCAN')
    done = scan(library)
    assert (done['running'], done['result'], done['done'], done['total'], done['new']) == (False, 'finished', 3, 3, 1)
    assert book('b2')['Status'] == 'Open' and not bookbagofholding.AUTHORS_UPDATE
    change(library, 'dataScan', kind='ebook', action='stop', status=409)
    change(library, 'dataScan', kind='', action='start', status=400)
    change(library, 'dataScan', 'friend', kind='ebook', action='start', status=403)


@pytest.mark.parametrize('last', [False, True])
def test_stop_a_scan(library, last):
    """ What it did until then stays, and the rest is not touched. Also while it looks at the last folder """
    walk = os.walk

    def in_order(top):  # the order depends on the disk
        for folder, folders, files in walk(top):
            folders.sort(reverse=last)
            yield folder, folders, files
    seen, go_on = threading.Event(), threading.Event()

    def slow(*_, **__):
        seen.set()
        go_on.wait(10)
        return 0, ''
    with patch.object(librarysync, 'find_book_in_db', side_effect=slow), \
            patch.object(librarysync.os, 'walk', side_effect=in_order):
        change(library, 'dataScan', kind='ebook', action='start')
        assert seen.wait(10)
        running = scan(library)
        assert running['running'] and running['total'] == 3 and ask(library, 'dataSession')['scanning']
        assert 'running' in change(library, 'dataScan', kind='ebook', action='start', status=409)['message']
        change(library, 'dataScan', kind='ebook', action='stop')
        assert scan(library)['stopping']
        go_on.set()
        join('EBOOK_SCAN')
    done = scan(library)
    assert (done['running'], done['stopping'], done['result']) == (False, False, 'stopped')
    assert not ask(library, 'dataSession')['scanning']


def test_a_scan_that_fails(library):
    """ It must not look like it is running for ever """
    bookbagofholding.AUDIO_UPDATE = 1  # the other kind goes on
    with patch.object(librarysync, 'cleanup_unmatched_files', side_effect=OSError('disk')):
        librarysync.LibraryScan(None, 'eBook')
    assert scan(library)['result'] == 'failed' and not bookbagofholding.EBOOK_UPDATE and bookbagofholding.AUTHORS_UPDATE


def test_a_folder_that_is_not_connected(library):
    """ A scan would forget every file """
    DBConnection().action("UPDATE books SET BookFile='/x.epub' WHERE BookID='b1'")
    empty = library.tmp / 'empty'
    empty.mkdir()
    for folder, words in ((empty, 'is empty'), (library.tmp / 'none', 'can not be found'), ('', 'in Settings')):
        bookbagofholding.CONFIG['EBOOK_DIR'] = str(folder)
        assert words in scan(library)['problem']
        assert words in change(library, 'dataScan', kind='ebook', action='start', status=409)['message']
    assert book('b1')['Status'] == 'Open'


# THE REST OF MAINTENANCE ##########################################


def test_process_downloads(library):
    with patch.object(care, 'processDir') as process, patch.object(care, 'scheduleJob') as schedule:
        assert change(library, 'dataProcessDownloads', 'manager') == {'started': True}
        join('POSTPROCESS')
        assert change(library, 'dataProcessDownloads', 'manager') == {'started': False}  # the real one ends the flag
    assert process.call_count == schedule.call_count == 1


def test_export_can_be_imported(library):
    DBConnection().action("UPDATE books SET BookName='Ünder, \"quotes\"', BookIsbn='9780064471831' WHERE BookID='b2'")
    answer = library.get('/exportBooks?kind=audiobook&state=wanted', 'manager')
    assert 'bookbag-audiobooks-wanted-' in answer['headers']['Content-Disposition']
    file = care.export(books.AUDIOBOOK, 'wanted')
    rows = list(csv.DictReader(io.StringIO(file.decode('utf-8-sig'))))
    assert [row['BookID'] for row in rows] == ['b2', 'b3'] and rows[1]['Released'] == ''
    found, problem = adding.read_csv(file)
    assert not problem and found[0] == {'title': 'Ünder, "quotes"', 'author': 'Brandon Sanderson',
                                        'isbn': '9780064471831', 'bookid': 'b2'}
    assert library.get('/exportBooks?kind=ebook&state=x', 'manager')['status'] == 400
    assert library.get('/exportBooks?kind=ebook&state=have', 'friend', **AJAX)['status'] == 403


def test_restart(library, monkeypatch):
    monkeypatch.setattr(bookbagofholding, 'SIGNAL', None)
    librarysync.SCANS['eBook'] = {'stop': False}
    for name in ('restart', 'shutdown'):  # a link on another website can't do it
        answer = library.get('/' + name, 'admin')
        assert answer['status'] == 303 and answer['headers']['Location'].endswith('maintenance?ask=' + name)
    change(library, 'dataRestart', 'manager', action='restart', status=403)
    change(library, 'dataRestart', action='nonsense', status=400)
    assert bookbagofholding.SIGNAL is None
    started = change(library, 'dataRestart', action='restart')['started']
    assert started == ask(library, 'dataMaintenance')['started']
    assert bookbagofholding.SIGNAL == 'restart' and librarysync.SCANS['eBook']['stop']


@pytest.mark.parametrize('supervised, starts', [('1', 0), ('', 1)])
def test_docker_starts_it_again_by_itself(monkeypatch, supervised, starts):
    """ Otherwise two copies would use the same database """
    monkeypatch.setenv('BOOKBAG_SUPERVISED', supervised)
    monkeypatch.setattr(bookbagofholding, 'PIDFILE', '')
    monkeypatch.setattr(bookbagofholding, 'SCHED', None)
    monkeypatch.setattr(bookbagofholding, 'ARGS', [])
    monkeypatch.setattr(bookbagofholding, 'FULL_PATH', 'x.py')
    with patch.object(bookbagofholding.cherrypy.engine, 'exit'), patch.object(metadata_jobs, 'stop'), \
            patch.object(bookbagofholding.subprocess, 'Popen') as popen, pytest.raises(SystemExit):
        bookbagofholding.shutdown(restart=True)
    assert popen.call_count == starts


def test_update_and_cleanup_are_for_admins(library):
    migrate_state = {'Step': 'checked', 'Source': 'hardcover', 'Finished': int(time.time())}
    DBConnection().upsert('library_update', migrate_state, {'ID': 1})
    for bookid, outcome in (('b1', 'matched'), ('b2', 'unmatched')):
        DBConnection().upsert('library_check_books', {'AuthorID': 'a1', 'Outcome': outcome, 'SourceID': 'hc:9',
                                                      'SourceTitle': 'Theirs'}, {'BookID': bookid})
    found = ask(library, 'dataLibraryUpdate', show='matched')
    assert found['step'] == migrate.CHECKED and found['total'] == 1
    assert found['rows'][0] == {'id': 'b1', 'bookId': 'b1', 'authorId': 'a1', 'title': 'The Hero of Ages',
                                'author': 'Brandon Sanderson', 'found': 'Theirs', 'note': '', 'keep': False}
    assert ask(library, 'dataMaintenance')['update'] == {'step': 'checked', 'paused': False, 'done': 0, 'total': 0}
    assert 'update' not in ask(library, 'dataMaintenance', 'manager')
    assert ask(library, 'dataCleanup')['groups']['missing'] == 0
    change(library, 'dataChangeUpdate', action='pause', status=409)
    change(library, 'dataChangeUpdate', action='x', status=400)
    change(library, 'dataChangeCleanup', action='x', status=400)
    change(library, 'dataChangeCleanup', action='delete', status=409)
    change(library, 'dataChangeCleanup', action='keep', BookID='b2', status=409)
    for name in ('dataLibraryUpdate', 'dataCleanup', 'dataChangeUpdate', 'dataChangeCleanup'):
        ask(library, name, 'manager', status=403)
