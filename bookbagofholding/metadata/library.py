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

import bookbagofholding
from bookbagofholding import database, logger, metadata_jobs
from bookbagofholding.bookwork import getWorkPage, setStatus, thingLang
from bookbagofholding.cache import cache_img
from bookbagofholding.formatter import getList, md5_utf8, plural, today
from bookbagofholding.images import getBookCover
from bookbagofholding.metadata import NEVER_LOADED, sources
from bookbagofholding.metadata.record import Result
from bookbagofholding.metadata.search import clean_title, find_in_library

# reasons to reject a book that IMP_IGNORE turns into adding it with status Ignored
IGNORABLE = ('future', 'date', 'isbn')


def load_author_books(authorid, authorname, bookstatus='Skipped', audiostatus='Skipped', entrystatus='Active',
                      refresh=False, only=''):
    """ Import the books by an author, with only from just that source. Returns the Result. If it has
        an error we couldn't get the whole list, but any books we did get are still imported """
    # noinspection PyBroadException
    try:
        logger.debug('[%s] Now processing books' % authorname)
        myDB = database.DBConnection()
        myDB.upsert('authors', {'Status': 'Loading'}, {'AuthorID': authorid})
        answer = sources.author_books(authorname, refresh, only)
        if not answer.books and not answer.error:
            logger.warn('Found no results for %s' % authorname)
        counts = dict.fromkeys(('added', 'updated', 'locked', 'ignored', 'language', 'duplicates', 'removed',
                                'thinglang', 'langchange', 'langcached'), 0)
        for book in answer.books:
            if book.author:  # no author is no book
                _import_book(myDB, book, authorid, authorname, bookstatus, audiostatus, refresh, counts)
            else:
                logger.debug('Skipped a result without author')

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
                      plural(answer.requests), ', '.join('%s %s' % item for item in counts.items())))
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


def _import_book(myDB, book, authorid, authorname, bookstatus, audiostatus, refresh, counts):
    """ Add or update one of an author's books, if it's one we want """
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

    check_status = False
    match = myDB.match('SELECT AuthorName,BookName,AudioStatus,books.Status FROM books,authors '
                       'WHERE authors.AuthorID = books.AuthorID AND BookID=?', (book.id,))
    if match:  # we have a book with this bookid already
        check_status = bookname == match['BookName'] and authorname == match['AuthorName']
        logger.debug('Already got bookid %s for [%s][%s] as [%s][%s]' %
                     (book.id, authorname, bookname, match['AuthorName'], match['BookName']))
        counts['duplicates'] += 1
        rejected, reason = 'got', 'Already got this book in database'
        # Make sure we don't reject books we have got
        if match['Status'] in ['Open', 'Have'] or match['AudioStatus'] in ['Open', 'Have']:
            rejected, reason = '', ''

    ignorable = rejected in IGNORABLE or (rejected == 'lang' and bookbagofholding.CONFIG['NO_LANG'])
    if rejected and not ignorable:
        counts['removed'] += 1
    if rejected and not check_status and not (bookbagofholding.CONFIG['IMP_IGNORE'] and ignorable):
        return

    status = {'Status': bookstatus, 'AudioStatus': audiostatus, 'BookAdded': today()}
    existing = myDB.match('SELECT Status,AudioStatus,BookFile,AudioFile,Manual,BookAdded FROM books WHERE BookID=?',
                          (book.id,))
    if existing:
        if (existing['Manual'] or '').isdigit() and int(existing['Manual']):
            counts['locked'] += 1
            return
        status = {column: existing[column] for column in status}
        if bookbagofholding.CONFIG['FOUND_STATUS'] == 'Open':
            if status['Status'] == 'Have' and existing['BookFile']:
                status['Status'] = 'Open'
            if status['AudioStatus'] == 'Have' and existing['AudioFile']:
                status['AudioStatus'] = 'Open'
    if ignorable:
        status.update({'Status': 'Ignored', 'AudioStatus': 'Ignored'})
        counts['ignored'] += 1

    _save(myDB, book, dict(status, AuthorID=authorid, BookName=bookname, BookLang=language, WorkID='',
                           ScanResult=reason))
    if book.cover and book.cover.startswith('http'):
        _cache_cover(myDB, book, refresh)
    setStatus(book.id, bookstatus)
    _save_work_page(myDB, book.id)
    counts['updated' if existing else 'added'] += 1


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
    other = find_in_library(myDB, book, authorname)
    if other and sources.source_of(other).name != book.source:  # their titles can be a little different
        logger.debug('Rejecting bookid %s for [%s][%s] already got %s' % (book.id, authorname, bookname, other))
        counts['duplicates'] += 1
        return 'bookid', 'Got under different bookid %s' % other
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
    answer.saved_as = find_in_library(myDB, book)
    if answer.saved_as:
        logger.debug('Already got %s as %s' % (bookid, answer.saved_as))
        return answer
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


def _save(myDB, book, columns):
    """ Add or update a row in the books table. columns are the ones that don't come from the source """
    myDB.upsert('books', dict({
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
    }, **columns), {'BookID': book.id})
    if 'nocover' in book.cover or 'nophoto' in book.cover:
        # try to get a cover from another source
        workcover, source = getBookCover(book.id)
        if workcover:
            logger.debug('Updated cover for %s using %s' % (columns['BookName'], source))
            myDB.upsert('books', {'BookImg': workcover}, {'BookID': book.id})


def _cache_cover(myDB, book, refresh=False):
    link, success, _ = cache_img('book', book.id, book.cover, refresh=refresh)
    if success:
        myDB.upsert('books', {'BookImg': link}, {'BookID': book.id})
    else:
        logger.debug('Failed to cache image for %s' % book.cover)


def _save_work_page(myDB, bookid):
    worklink = getWorkPage(bookid)
    if worklink:
        myDB.upsert('books', {'WorkPage': worklink}, {'BookID': bookid})
