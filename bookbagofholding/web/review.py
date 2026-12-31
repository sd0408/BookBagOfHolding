#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
The questions of the Review page: which books are the same, and which book a file is. The handlers that use this are
in web/care_data.py.

A scan puts the files that it can't match in the table unmatchedfiles. Nothing here changes a file.
"""

import json
import os
import re
import threading
import traceback

import bookbagofholding
from bookbagofholding import fuzz, logger, metadata_jobs
from bookbagofholding.calibre import calibreImportBook
from bookbagofholding.database import DBConnection, mark_unmatched_file_ignored, mark_unmatched_file_matched
from bookbagofholding.formatter import check_int, now
from bookbagofholding.importer import import_book, update_totals
from bookbagofholding.librarysync import find_book_in_db
from bookbagofholding.metadata import identity
from bookbagofholding.web import books

PAGE = 60
CHOICES = 30  # books to choose from for a file
CANDIDATES = 2000  # that are compared to find those
FILTERS = {'unmatched': 'Unmatched', 'ignored': 'Ignored', 'matched': 'Matched'}
_SOURCE = " FROM unmatchedfiles LEFT JOIN books ON books.BookID=MatchedBookID WHERE unmatchedfiles.Status=?"

UNDO_TIME = 60  # seconds before the queue adds the other book, so that a click by mistake can be undone
_trying = {'running': False, 'done': 0, 'total': 0, 'matched': 0}  # how far trying all files again is
_lock = threading.Lock()


# THE SAME BOOK ####################################################


def list_questions(user, q='', offset=0):
    rows, total = identity.reviews(q, max(0, check_int(offset, 0)), PAGE)
    kinds = books.kinds_for(user)
    return {'total': total, 'questions': [{
        'id': row['ReviewID'], 'reason': row['Reason'] or '', 'author': row['AuthorName'], 'source': row['Source'],
        'ours': {'id': row['BookID'], 'title': books.title_of(row), 'subtitle': row['BookSub'] or '',
                 'released': books.year(row['BookDate']), 'isbn': row['BookIsbn'] or '',
                 'cover': books.cover_link(row['BookImg']), 'link': '', 'states': books.states(row, kinds)},
        'theirs': {'id': row['SourceID'], 'title': row['Title'] or 'No title', 'subtitle': row['Subtitle'] or '',
                   'released': books.year(row['NewDate']), 'isbn': row['Isbn'] or '', 'cover': '',
                   'link': row['Link'] or ''},
    } for row in rows]}


def answer(user, reviewid, decision):
    """ Returns False if somebody else answered it first """
    title = identity.review_title(reviewid)
    sourceid = identity.decide(reviewid, decision)
    if sourceid and decision == identity.DIFFERENT:
        import_book(sourceid, 'Skipped', 'Skipped', title=title, requester=user['UserID'], review=str(reviewid),
                    delay=UNDO_TIME)
    return bool(sourceid)


def take_back(reviewid):
    """ Asks the question again. Returns why that is too late, or empty string """
    myDB = DBConnection()
    row = myDB.match('SELECT * FROM book_reviews WHERE ReviewID=? AND Decision IS NOT NULL', (reviewid,))
    if not row:
        return 'This question is open again already.'
    if not myDB.match('SELECT BookID FROM books WHERE BookID=?', (row['BookID'],)):
        return 'The book in your library is gone, so this can not be undone.'
    if row['Decision'] == identity.SAME:
        # with a fingerprint, the author was refreshed and the details of the book have changed
        undone = myDB.action("DELETE FROM book_ids WHERE BookID=? AND SourceID=? AND How='admin' AND Fingerprint IS NULL",
                             (row['BookID'], row['SourceID'])).rowcount
        if not undone:
            return 'Bookbag has already used this answer to update the book, so this can not be undone.'
    else:
        problem = _stop_adding(myDB, row)
        if problem:
            return problem
    myDB.action('UPDATE book_reviews SET Decision=NULL WHERE ReviewID=?', (reviewid,))
    return ''


def _stop_adding(myDB, row):
    if myDB.match('SELECT BookID FROM books WHERE BookID=?', (row['SourceID'],)):
        return 'Bookbag has already added the other book. You can remove it on its own page.'
    job = metadata_jobs.find_job('book', row['SourceID'])
    if job and job['Status'] in metadata_jobs.UNFINISHED:
        ours = {'bookid', 'ebook', 'audio', 'review'}
        if job['Status'] == metadata_jobs.RUNNING or set(json.loads(job['Params'])) != ours \
                or not metadata_jobs.cancel(job['JobID']):
            return 'Bookbag is adding the other book now, so this can not be undone.'
    return ''


# FILES WITHOUT A BOOK #############################################


def _libraries(user, kind=''):
    return [kind.library for kind in books.kinds_for(user, kind)]


def list_files(user, show='unmatched', kind='', q='', offset=0):
    source, args = _SOURCE, [FILTERS.get(show, 'Unmatched')]
    part, values = books._in('LibraryType', _libraries(user, kind))
    source, args = source + ' AND ' + part, args + values
    for word in q.split()[:10]:
        source += " AND (FilePath || ' ' || ifnull(ExtractedAuthor, '') || ' ' || ifnull(ExtractedTitle, '')) LIKE ? ESCAPE '\\'"
        args.append(books.like(word))
    myDB = DBConnection()
    rows = myDB.select('SELECT unmatchedfiles.*, BookID, BookName, BookSub' + source + ' ORDER BY DateAdded DESC, '
                       'FilePath COLLATE NOCASE LIMIT ? OFFSET ?', args + [PAGE, max(0, check_int(offset, 0))])
    return {'total': myDB.match('SELECT count(*) AS n' + source, args)['n'], 'trying': dict(_trying),
            'files': [_file(row) for row in rows]}


def _file(row):
    return {'id': row['FileID'], 'name': row['FileName'] or os.path.basename(row['FilePath']),
            'folder': os.path.dirname(row['FilePath']), 'title': row['ExtractedTitle'] or '',
            'author': row['ExtractedAuthor'] or '', 'size': row['FileSize'] or 0,
            'kind': 'audiobook' if row['LibraryType'] == 'AudioBook' else 'ebook',
            'match': {'id': row['BookID'], 'title': books.title_of(row)} if row['BookID'] else None}


def find_file(user, fileid):
    """ A file in a library that this person may see, or None """
    row = DBConnection().match('SELECT * FROM unmatchedfiles WHERE FileID=?', (fileid,))
    return row if row and (row['LibraryType'] or 'eBook') in _libraries(user) else None


def choices(user, row, q=''):
    """ The books that a file may be, best first. Without words to look for, those are the ones like its name """
    myDB = DBConnection()
    if q.strip():
        words, args = books._words(q)
        where = ' AND '.join(words)
    else:
        name = '%s %s' % (row['ExtractedTitle'] or '', row['ExtractedAuthor'] or '')
        if not name.strip():
            name = os.path.splitext(row['FileName'] or '')[0]
        q = re.sub(r'[\W_]+', ' ', name).strip()
        # any word may be wrong, so one is enough, and then the comparison decides
        parts = [books._words(word) for word in sorted(set(q.split()), key=len, reverse=True)[:6] if len(word) > 3]
        if not parts:
            return []
        where, args = ' OR '.join(part[0][0] for part in parts), [part[1][0] for part in parts]
    rows = myDB.select('SELECT BookID, BookName, BookSub, BookImg, BookDate, AuthorName, books.Status, AudioStatus FROM '
                       'books, authors WHERE books.AuthorID=authors.AuthorID AND (%s) LIMIT %s' % (where, CANDIDATES), args)
    text = q.casefold()
    rows = sorted(rows, key=lambda book: -fuzz.token_set_ratio(
        text, ('%s %s' % (books.title_of(book), book['AuthorName'])).casefold()))
    kinds = books.kinds_for(user)
    return [{'id': book['BookID'], 'title': books.title_of(book), 'author': book['AuthorName'],
             'cover': books.cover_link(book['BookImg']), 'released': books.year(book['BookDate']),
             'states': books.states(book, kinds)} for book in rows[:CHOICES]]


def link(row, bookid, how):
    """ Says that a file is a book of ours. Returns (its title, what went wrong) """
    myDB = DBConnection()
    if not os.path.isfile(row['FilePath']):
        myDB.action('DELETE FROM unmatchedfiles WHERE FileID=?', (row['FileID'],))
        return '', 'The file is gone, so it is not in this list any more.'
    book = myDB.match('SELECT BookName, BookSub, books.AuthorID, AuthorName FROM books, authors WHERE '
                      'books.AuthorID=authors.AuthorID AND BookID=?', (bookid,))
    if not book:
        return '', 'This book is not in Bookbag any more.'
    kind = books.AUDIOBOOK if row['LibraryType'] == 'AudioBook' else books.EBOOK
    myDB.action('UPDATE books SET %s=?, %s=?, %s=? WHERE BookID=?' % (kind.file, kind.status, kind.added),
                (row['FilePath'], bookbagofholding.CONFIG.get('FOUND_STATUS') or 'Open', now(), bookid))
    mark_unmatched_file_matched(row['FileID'], bookid, how)
    update_totals(book['AuthorID'])
    logger.info('The file %s is %s (%s)' % (row['FilePath'], book['BookName'], how))
    problem = ''
    if kind is books.EBOOK and bookbagofholding.CONFIG.get('IMP_CALIBREDB'):
        works, message = calibreImportBook(row['FilePath'], bookid, book['AuthorName'], book['BookName'])
        if not works:
            logger.warn('Calibre import failed: %s' % message)
            problem = 'Bookbag has the file now, but Calibre could not add it. The log says more.'
    return books.title_of(book), problem


def try_again(row):
    """ Looks whether we know the book by now. Returns (BookID or empty string, title, what went wrong) """
    if not os.path.isfile(row['FilePath']):
        return '', *link(row, '', '')
    bookid = ''
    if row['ExtractedAuthor'] and row['ExtractedTitle']:
        bookid = find_book_in_db(row['ExtractedAuthor'], row['ExtractedTitle'], library=row['LibraryType'] or 'eBook')[0]
    if bookid:
        return bookid, *link(row, bookid, 'Found when trying again')
    DBConnection().action('UPDATE unmatchedfiles SET ScanCount=ifnull(ScanCount, 0)+1, DateScanned=? WHERE FileID=?',
                          (now(), row['FileID']))
    return '', '', ''


def try_all(user):
    """ The same for all files, in the background. Returns False if that is running already """
    part, args = books._in('LibraryType', _libraries(user))
    with _lock:
        if _trying['running']:
            return False
        ids = [row['FileID'] for row in DBConnection().select(
            "SELECT FileID FROM unmatchedfiles WHERE Status='Unmatched' AND " + part, args)]
        _trying.update(running=True, done=0, total=len(ids), matched=0)
    threading.Thread(target=_try_all, name='MATCHFILES', args=[ids], daemon=True).start()
    return True


def _try_all(ids):
    # noinspection PyBroadException
    try:
        for fileid in ids:
            # someone may have matched or ignored it in the meantime
            row = DBConnection().match("SELECT * FROM unmatchedfiles WHERE FileID=? AND Status='Unmatched'", (fileid,))
            if row and try_again(row)[0]:
                _trying['matched'] += 1
            _trying['done'] += 1
    except Exception:
        logger.error('Unhandled exception while matching files: %s' % traceback.format_exc())
    finally:
        _trying['running'] = False


def ignore(row):
    mark_unmatched_file_ignored(row['FileID'], 'Ignored by user')


def forget(row):
    """ Only from our list. The next scan adds the file again if it still has no book """
    DBConnection().action('DELETE FROM unmatchedfiles WHERE FileID=?', (row['FileID'],))


def stop_ignoring(row):
    DBConnection().action("UPDATE unmatchedfiles SET Status='Unmatched', Notes='' WHERE FileID=?", (row['FileID'],))
