#  This file is part of Bookbag of Holding.
#  Bookbag of Holding is free software':'you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.


# example

"""
Saves books from the metadata sources in the database.
"""

import re
import traceback
from collections import Counter

import bookbagofholding
from bookbagofholding import database, logger, metadata_jobs
from bookbagofholding.bookwork import getWorkPage, setStatus, thingLang
from bookbagofholding.cache import cache_img
from bookbagofholding.formatter import getList, md5_utf8, plural, today
from bookbagofholding.images import getBookCover
from bookbagofholding.metadata import NEVER_LOADED, identity, sources
from bookbagofholding.metadata.matching import title_key
from bookbagofholding.metadata.record import Book, Result
from bookbagofholding.metadata.search import clean_title

# reasons to reject a book that IMP_IGNORE turns into adding it with status Ignored
IGNORABLE = ('future', 'date', 'isbn')


def load_author_books(authorid, authorname, bookstatus='Skipped', audiostatus='Skipped', entrystatus='Active',
                      refresh=False, first_load=False):
    """ Import the books by an author. Returns the Result. If it has an error we couldn't get the
        whole list, but any books we did get are still imported """
    # noinspection PyBroadException
    try:
        logger.debug('[%s] Now processing books' % authorname)
        myDB = database.DBConnection()
        myDB.upsert('authors', {'Status': 'Loading'}, {'AuthorID': authorid})
        own = '' if first_load else identity.author_source(myDB, authorid)
        answer = sources.author_books(authorname, refresh, own, identity.author_ids(myDB, authorid))
        if not answer.books and not answer.error:
            logger.warn('Found no results for %s' % authorname)
        counts = Counter()
        since = ''
        if own and answer.source and answer.source != own:
            # it's not news that another source knows more old books, so don't download them all
            logger.info('[%s] Books now come from %s and not from %s' % (authorname, answer.source, own))
            row = myDB.match('SELECT DateAdded FROM authors WHERE AuthorID=?', (authorid,))
            since = row['DateAdded'] or today()
        matches = identity.match(myDB, authorid, answer.books)
        deleted = _deleted_books(myDB, authorid, first_load)
        for book in answer.books:
            old = since and book.date[:10] < since[:len(book.date)]
            if matches[book.id].bookids:
                _update_books(myDB, book, matches[book.id], authorid, refresh, counts)
            elif _was_deleted(book, deleted):
                counts['deleted'] += 1
            elif book.author:  # no author is no book
                _import_book(myDB, book, authorid, authorname, _unwanted(bookstatus) if old else bookstatus,
                             _unwanted(audiostatus) if old else audiostatus, refresh, counts, matches[book.id])
            else:
                logger.debug('Skipped a result without author')

        if answer.books and not answer.error and answer.source:
            identity.remember_author(myDB, authorid, answer.source, answer.authorid)
        lastbook = myDB.match('SELECT BookName, BookLink, BookDate, BookImg, BookID from books WHERE AuthorID=? '
                              'AND Status != "Ignored" order by BookDate DESC', (authorid,))
        myDB.upsert('authors', {
            'Status': entrystatus,
            'LastBook': lastbook['BookName'] if lastbook else '',
            'LastLink': lastbook['BookLink'] if lastbook else '',
            'LastDate': lastbook['BookDate'] if lastbook else '',
            'LastBookID': lastbook['BookID'] if lastbook else '',
            'LastBookImg': lastbook['BookImg'] if lastbook else ''
        }, {'AuthorID': authorid})

        logger.debug('[%s] Found %s book%s with %s request%s: %s' %
                     (authorname, len(answer.books), plural(len(answer.books)), answer.requests,
                      plural(answer.requests), ', '.join('%s %s' % (counts[name], name) for name in sorted(counts))))
        myDB.action('insert into stats values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (authorname, answer.requests, 0, counts['thinglang'], counts['langchange'],
                     counts['langcached'], counts['language'], counts['removed'], 0, counts['duplicates']))
        logger.info('[%s] Book processing complete: Added %s book%s / Updated %s book%s' %
                    (authorname, counts['added'], plural(counts['added']),
                     counts['updated'], plural(counts['updated'])))
        return answer
    except Exception:
        logger.error('Unhandled exception in load_author_books: %s' % traceback.format_exc())
        return Result(error='Loading the books failed, check the log for details.')


def _deleted_books(myDB, authorid, first_load):
    """ What cleanup.py deleted of this author """
    if first_load:  # someone added the author again, so start afresh
        myDB.action('DELETE FROM deleted_books WHERE AuthorID=?', (authorid,))
    return myDB.select('SELECT BookID, TitleKey, Source FROM deleted_books WHERE AuthorID=?', (authorid,))


def _was_deleted(book, deleted):
    """ Books were deleted because Source didn't know them. If it does now, or someone asks for one with
        add_book, it's welcome. Other sources often have one book with several IDs """
    return any(book.id == row['BookID'] or (book.source != row['Source'] and title_key(book.title) == row['TitleKey'])
               for row in deleted)


def update_matched(myDB, authorid, books, matches):
    """ Update the books we have, without adding any or replacing their covers. See migrate.py """
    for book in books:
        _update_books(myDB, book, matches[book.id], authorid, False, Counter())
    update_series_totals(myDB, authorid)


def _update_books(myDB, book, match, authorid, refresh, counts):
    """ Update a book we have, or all of them if we have several editions """
    for bookid in match.bookids:
        updated = _update_book(myDB, book, bookid, authorid, refresh, counts)
        identity.remember(myDB, bookid, book.id, match.how, _fingerprint(book) if updated else None)


def _unwanted(status):
    return 'Skipped' if status == 'Wanted' else status


def _known_values(book, columns):
    """ Only the columns that the source knows """
    defaults = (None, '', 0, '0000', Book.description, Book.cover, 'Unknown')
    return {column: value for column, value in columns.items() if value not in defaults}


def _fingerprint(book):
    """ [details, cover], which only change if the book changes at the source. How popular it is changes all
        the time, so we leave that out """
    details = [book.title, book.series, book.series_num, book.language] + \
        [str(value) for column, value in _from_source(book).items() if column not in ('BookRate', 'BookImg')] + \
        ['%.1f' % book.rating]
    return [md5_utf8('\n'.join(value or '' for value in details)), md5_utf8(book.cover)]


def _update_book(myDB, book, bookid, authorid, refresh, counts):
    """ Update a book in our library. The title, isbn, language and status stay as they are, because
        files are named after them and people chose them. Returns True if we did """
    row = myDB.match('SELECT * FROM books WHERE BookID=?', (bookid,))
    if not row or row['AuthorID'] != authorid:  # we have it from a co-author
        return False
    # don't do the work again if nothing has changed since last time
    before = identity.fingerprint(myDB, bookid, book.id)
    details, cover = _fingerprint(book)
    has_cover = (row['BookImg'] or '').startswith('cache')
    if before == [details, cover] and (has_cover or not book.cover.startswith('http')):
        counts['unchanged'] += 1
        return False
    _save_series(myDB, book, bookid, authorid)
    if (row['Manual'] or '').isdigit() and int(row['Manual']):
        counts['locked'] += 1
        return False
    columns = _known_values(book, _from_source(book))
    if (row['BookDate'] or '').startswith(book.date):  # ours is more precise
        columns.pop('BookDate', None)
    columns.pop('BookImg', None)
    if row['BookIsbn']:
        columns.pop('BookIsbn', None)
    if book.language and row['BookLang'] in (None, '', 'Unknown'):
        columns['BookLang'] = book.language
    if refresh and bookbagofholding.CONFIG['FOUND_STATUS'] == 'Open':
        if row['Status'] == 'Have' and row['BookFile']:
            columns['Status'] = 'Open'
        if row['AudioStatus'] == 'Have' and row['AudioFile']:
            columns['AudioStatus'] = 'Open'
    if columns:
        myDB.upsert('books', columns, {'BookID': bookid})
    new_cover = refresh if before is None else before[-1] != cover
    if book.cover.startswith('http') and (new_cover or not has_cover):
        _cache_cover(myDB, bookid, book.cover, new_cover)
    if not row['WorkPage']:
        _save_work_page(myDB, bookid)
    counts['updated'] += 1
    return True


def _import_book(myDB, book, authorid, authorname, bookstatus, audiostatus, refresh, counts, match):
    """ Add one of an author's books, if it's one we want """
    language = book.language
    valid_langs = getList(bookbagofholding.CONFIG['IMP_PREFLANG'])
    if 'All' not in valid_langs:  # do we care about language?
        language = _check_language(myDB, book, counts)
        if language not in valid_langs:
            logger.debug('Skipped [%s] with language %s' % (book.title, language))
            counts['language'] += 1
            return

    bookname = clean_title(book.title)
    rejected, reason = _reject(myDB, book, bookname, authorname, counts)

    ignorable = rejected in IGNORABLE or (rejected == 'lang' and bookbagofholding.CONFIG['NO_LANG'])
    if rejected and not ignorable:
        counts['removed'] += 1
    if rejected and not (bookbagofholding.CONFIG['IMP_IGNORE'] and ignorable):
        return
    if match.doubt:
        logger.debug('Not adding %s [%s], it may be the same as %s' % (book.id, bookname, match.doubt))
        identity.ask(myDB, book, authorid, match.doubt, match.reason)
        counts['review'] += 1
        return

    status = {'Status': bookstatus, 'AudioStatus': audiostatus, 'BookAdded': today()}
    if ignorable:
        status.update({'Status': 'Ignored', 'AudioStatus': 'Ignored'})
        counts['ignored'] += 1

    _save(myDB, book, dict(status, AuthorID=authorid, BookName=bookname, BookLang=language, WorkID='',
                           ScanResult=reason))
    if book.cover and book.cover.startswith('http'):
        _cache_cover(myDB, book.id, book.cover, refresh)
    setStatus(book.id, bookstatus)
    _save_work_page(myDB, book.id)
    counts['added'] += 1


def _reject(myDB, book, bookname, authorname, counts):
    """ Returns why we don't want a book as (code, reason), or empty strings if we do """
    if not book.title:
        logger.debug('Rejecting bookid %s for %s, no bookname' % (book.id, authorname))
        return 'name', 'No bookname'
    if re.match(r'[^\w-]', bookname):  # remove books with bad characters in title
        logger.debug('[%s] removed book for bad characters' % bookname)
        return 'chars', 'Bad characters in bookname'
    # dates are sometimes yyyy, sometimes yyyy-mm, sometimes yyyy-mm-dd
    if bookbagofholding.CONFIG['NO_FUTURE'] and book.date > today()[:len(book.date)]:
        logger.debug('Rejecting %s, future publication date %s' % (bookname, book.date))
        return 'future', 'Future publication date [%s]' % book.date
    if bookbagofholding.CONFIG['NO_PUBDATE'] and not book.date:
        logger.debug('Rejecting %s, no publication date' % bookname)
        return 'date', 'No publication date'
    if bookbagofholding.CONFIG['NO_ISBN'] and len(book.isbn) not in (10, 13):
        logger.debug('Rejecting %s, no isbn' % bookname)
        return 'isbn', 'No ISBN'
    match = myDB.match('SELECT BookID FROM books,authors WHERE books.AuthorID = authors.AuthorID '
                       'and BookName=? COLLATE NOCASE and AuthorName=? COLLATE NOCASE', (bookname, authorname))
    if match and match['BookID'] != book.id:  # we have a different book with this author/title already
        logger.debug('Rejecting bookid %s for [%s][%s] already got %s' %
                     (book.id, authorname, bookname, match['BookID']))
        counts['duplicates'] += 1
        return 'bookid', 'Got under different bookid %s' % book.id
    return '', ''


def _check_language(myDB, book, counts):
    """ Sources sometimes tell us books are in english when they are not, so look at the isbn as well """
    if not book.isbn or book.language not in ('Unknown', 'en'):
        return book.language
    isbnhead = ''
    if len(book.isbn) == 10:
        isbnhead = book.isbn[0:3]
    elif len(book.isbn) == 13:
        isbnhead = book.isbn[3:6]

    cached = myDB.match('SELECT lang FROM languages where isbn=?', (isbnhead,))
    if cached:
        language = cached['lang']
        counts['langcached'] += 1
    else:
        language = ''
        if isbnhead:
            prefixes = bookbagofholding.isbn_978_dict
            if len(book.isbn) == 13 and book.isbn.startswith('979'):
                prefixes = bookbagofholding.isbn_979_dict
            elif len(book.isbn) == 13 and not book.isbn.startswith('978'):
                prefixes = {}
            for prefix in prefixes:
                if isbnhead.startswith(prefix):
                    language = prefixes[prefix]
                    break
        if not language:
            language = thingLang(book.isbn)
            counts['thinglang'] += 1
            if not language:  # No match anywhere, accept what the source says
                return book.language
        myDB.upsert('languages', {'lang': language}, {'isbn': isbnhead})

    if book.language == 'en' and language not in ['en-US', 'en-GB', 'eng']:
        # these are all english, may need to expand this list
        logger.debug('%s should be [%s], we think [%s]' % (book.title, book.language, language))
        counts['langchange'] += 1
    return language


def add_book(bookid, bookstatus=None, audiostatus=None):
    """ Add a single book, unless we have it from another source. Returns the Result, where saved_as is
        its BookID in our database. If that's empty and there's no error, nobody knows it """
    answer = sources.book(bookid)
    if not answer.books:
        logger.debug('No results found for %s' % bookid)
        return answer
    book = answer.books[0]
    bookname = clean_title(book.title)
    if not book.author:
        logger.debug('Book %s does not contain author field, skipping' % bookname)
        return answer

    # warn if it's one we wouldn't normally import, but user said they wanted this book
    valid_langs = getList(bookbagofholding.CONFIG['IMP_PREFLANG'])
    if book.language not in valid_langs and 'All' not in valid_langs:
        logger.debug('Book %s language does not match preference, %s' % (bookname, book.language))
    if bookbagofholding.CONFIG['NO_PUBDATE'] and book.date in ('', '0000'):
        logger.warn('Book %s Publication date does not match preference, %s' % (bookname, book.date))
    if bookbagofholding.CONFIG['NO_FUTURE'] and book.date > today()[:4]:
        logger.warn('Book %s Future publication date does not match preference, %s' % (bookname, book.date))

    myDB = database.DBConnection()
    answer.saved_as = identity.find(myDB, book)
    if answer.saved_as:
        logger.debug('Already got %s as %s' % (bookid, answer.saved_as))
        identity.remember(myDB, answer.saved_as, bookid, 'found')
        return answer
    myDB.action('DELETE FROM deleted_books WHERE BookID=?', (book.id,))
    bookstatus = bookstatus or bookbagofholding.CONFIG['NEWBOOK_STATUS']
    audiostatus = audiostatus or bookbagofholding.CONFIG['NEWAUDIO_STATUS']
    _save(myDB, book, {'AuthorID': _find_or_add_author(myDB, book.author), 'BookName': bookname,
                       'BookLang': book.language, 'Status': bookstatus, 'AudioStatus': audiostatus,
                       'BookAdded': today()})
    logger.info('%s by %s added to the books database, %s/%s' % (bookname, book.author, bookstatus, audiostatus))
    _save_work_page(myDB, bookid)
    answer.saved_as = bookid
    return answer


def _find_or_add_author(myDB, authorname):
    """ Returns the AuthorID. A new author's other books are loaded later """
    match = myDB.match('SELECT AuthorID from authors WHERE AuthorName=?', (authorname,))
    if match:
        return match['AuthorID']
    authorid = new_author_id(authorname)
    if myDB.match('SELECT AuthorID from authors WHERE AuthorID=?', (authorid,)):
        return authorid
    # User hit "add book" button from a search or a wishlist import
    load_books = bookbagofholding.CONFIG['NEWAUTHOR_BOOKS']
    paused = bookbagofholding.CONFIG['NEWAUTHOR_STATUS'] in ['Skipped', 'Ignored']
    myDB.upsert('authors', {
        'AuthorName': authorname,
        'AuthorImg': 'images/nophoto.png',
        'DateAdded': NEVER_LOADED if load_books else today(),
        'Status': 'Paused' if paused else 'Active'
    }, {'AuthorID': authorid})
    if load_books:
        # only this book was asked for, so don't mark the others as wanted
        metadata_jobs.enqueue('author', authorid, authorname,
                              {'authorid': authorid, 'bookstatus': 'Skipped', 'audiostatus': 'Skipped'},
                              metadata_jobs.PRIORITY_BULK)
    return authorid


def new_author_id(authorname):
    return 'GB:' + md5_utf8(authorname)


def _from_source(book):
    return {
        'BookSub': book.subtitle,
        'BookDesc': book.description,
        'BookIsbn': book.isbn,
        'BookPub': book.publisher,
        'BookGenre': book.genre,
        'BookImg': book.cover,
        'BookLink': book.link,
        'BookRate': float(book.rating),
        'BookPages': book.pages,
        'BookDate': book.date,
    }


def _save(myDB, book, columns):
    """ Add a row to the books table. columns are the ones that don't come from the source """
    myDB.upsert('books', dict(_from_source(book), **columns), {'BookID': book.id})
    identity.remember(myDB, book.id, book.id, 'added', _fingerprint(book))
    _save_series(myDB, book, book.id, columns['AuthorID'])
    if 'nocover' in book.cover or 'nophoto' in book.cover:
        # try to get a cover from another source
        workcover, source = getBookCover(book.id)
        if workcover:
            logger.debug('Updated cover for %s using %s' % (columns['BookName'], source))
            myDB.upsert('books', {'BookImg': workcover}, {'BookID': book.id})


def _save_series(myDB, book, bookid, authorid):
    """ Set the series a book is in, if the source knows. We only keep the main one """
    if not book.series:
        return
    row = myDB.match('SELECT SeriesID FROM series WHERE SeriesName=? COLLATE NOCASE', (book.series,))
    if row:
        seriesid = row['SeriesID']
    else:
        seriesid = (myDB.match('SELECT max(SeriesID) AS last FROM series')['last'] or 0) + 1
        myDB.action('INSERT INTO series (SeriesID, SeriesName, Status) VALUES (?, ?, "Active")',
                    (seriesid, book.series))
    myDB.action('DELETE FROM member WHERE BookID=?', (bookid,))
    myDB.action('INSERT INTO member (SeriesID, BookID, WorkID, SeriesNum) VALUES (?, ?, "", ?)',
                (seriesid, bookid, book.series_num))
    myDB.action('INSERT OR IGNORE INTO seriesauthors (SeriesID, AuthorID) VALUES (?, ?)', (seriesid, authorid))
    display = '%s #%s' % (book.series, book.series_num) if book.series_num else book.series
    myDB.action('UPDATE books SET SeriesDisplay=? WHERE BookID=?', (display, bookid))


def update_series_totals(myDB, authorid):
    """ Count the books in the series of an author """
    cmd = "select series.seriesid as Series,sum(case books.status when 'Ignored' then 0 else 1 end) as Total,"
    cmd += "sum(case when books.status == 'Have' then 1 when books.status == 'Open' then 1"
    cmd += " when books.audiostatus == 'Have' then 1 when books.audiostatus == 'Open' then 1"
    cmd += " else 0 end) as Have from books,member,series,seriesauthors where member.bookid=books.bookid"
    cmd += " and member.seriesid = series.seriesid and seriesauthors.seriesid = series.seriesid"
    cmd += " and seriesauthors.authorid=? group by series.seriesid"
    res = myDB.select(cmd, (authorid,))
    if len(res):
        for series in res:
            myDB.action('UPDATE series SET Have=?, Total=? WHERE SeriesID=?',
                        (series['Have'], series['Total'], series['Series']))


def _cache_cover(myDB, bookid, cover, refresh=False):
    link, success, _ = cache_img('book', bookid, cover, refresh=refresh)
    if success:
        myDB.upsert('books', {'BookImg': link}, {'BookID': bookid})
    else:
        logger.debug('Failed to cache image for %s' % cover)


def _save_work_page(myDB, bookid):
    worklink = getWorkPage(bookid)
    if worklink:
        myDB.upsert('books', {'WorkPage': worklink}, {'BookID': bookid})
