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

import threading
import traceback

import bookbagofholding
from bookbagofholding import bookrequests, logger, database, metadata_jobs
from bookbagofholding.images import getAuthorImage
from bookbagofholding.cache import cache_img
from bookbagofholding.formatter import today, formatAuthorName, makeUnicode
from bookbagofholding.metadata import NEVER_LOADED, library, search, sources
from bookbagofholding import fuzz

AUTHOR_STATUSES = ('Active', 'Wanted', 'Ignored', 'Paused')
SCAN_PARAM = 'scan '
# params of author_job, to get every book when the list has loaded
WANTED_PARAMS = {'AudioBook': 'audio_wanted', 'eBook': 'ebook_wanted'}


def addAuthorNameToDB(author=None, refresh=False, addbooks=True, priority=metadata_jobs.PRIORITY_USER,
                      requester=''):
    # get authors name in a consistent format, look them up in the database
    # if not in database, try to import them.
    # return authorname,authorid,new where new=False if author already in db, new=True if added
    # authorname returned is our preferred name, or empty string if not found or unable to add

    new = False
    if not author or len(author) < 2:
        logger.debug('Invalid Author Name [%s]' % author)
        return "", "", False

    author = formatAuthorName(author)
    myDB = database.DBConnection()

    # Check if the author exists, and import the author if not,
    check_exist_author = find_existing_author(author)
    if check_exist_author:
        author = check_exist_author['AuthorName']

    if not check_exist_author and bookbagofholding.CONFIG['ADD_AUTHOR']:
        logger.debug('Author %s not found in database, trying to add' % author)
        # no match for supplied author, but we're allowed to add new ones
        # To save loading hundreds of books by unknown authors, ignore unknown
        if author != "Unknown":
            logger.info("Adding new author [%s]" % author)
            try:
                addAuthorToDB(authorname=author, refresh=refresh, addbooks=addbooks, priority=priority,
                              requester=requester)
                check_exist_author = myDB.match('SELECT AuthorID FROM authors where AuthorName=?', (author,))
                if check_exist_author:
                    new = True
            except Exception as e:
                logger.error('Failed to add author [%s] to db: %s %s' % (author, type(e).__name__, str(e)))

    # check author exists in db, either newly loaded or already there
    if not check_exist_author:
        logger.debug("Failed to match author [%s] in database" % author)
        return "", "", False
    author = makeUnicode(author)
    return author, check_exist_author['AuthorID'], new


def find_existing_author(authorname):
    """ Look for an author already in the database, first by exact name, then by
        a close fuzzy match (>= 95%) to catch misspellings and accents.
        Return a row with AuthorID and AuthorName, or None if not found.
    """
    if not authorname:
        return None
    myDB = database.DBConnection()
    match = myDB.match('SELECT AuthorID,AuthorName FROM authors where AuthorName=?', (authorname,))
    if match:
        return match

    match_name = authorname.lower()
    for item in myDB.select('SELECT AuthorID,AuthorName from authors'):
        aname = item['AuthorName']
        if aname:
            match_fuzz = fuzz.ratio(aname.lower(), match_name)
            if match_fuzz >= 95:
                logger.debug("Fuzzy match [%s] %s%% for [%s]" % (aname, match_fuzz, authorname))
                return item
    return None


def addAuthorToDB(authorname=None, refresh=False, authorid=None, addbooks=True, wait=True,
                  priority=metadata_jobs.PRIORITY_USER, requester='', **params):
    """
    Add an author to the database, or load their books again if they're already there.
    The lookup goes through the metadata jobs queue, so it's never lost if the sources
    can't be reached. By default we wait for it, see metadata_jobs.wait()
    Extra params are passed to author_job.
    Returns a message to say how it went, or the JobID if wait is False
    """
    # noinspection PyBroadException
    try:
        myDB = database.DBConnection()
        dbauthor = None
        if authorid:
            dbauthor = myDB.match("SELECT * from authors WHERE AuthorID=?", (authorid,))
            if dbauthor and not authorname:
                authorname = dbauthor['AuthorName']

        # Ensure authorname is valid before proceeding
        if not authorname:
            logger.error("addAuthorToDB called without authorname or valid authorid")
            return None

        authorname = ' '.join(authorname.split())  # ensure no extra whitespace
        if not dbauthor:
            dbauthor = myDB.match("SELECT * from authors WHERE AuthorName=?", (authorname,))

        if dbauthor:
            authorid = dbauthor['AuthorID']
        else:
            authorid = library.new_author_id(authorname)
            logger.debug("Adding new author: %s to database" % authorname)
            entry_status = bookbagofholding.CONFIG['NEWAUTHOR_STATUS']
            if entry_status not in AUTHOR_STATUSES:
                entry_status = 'Active'
            # without books the author is complete already, so queue_unloaded_authors must never see them as unloaded
            myDB.upsert("authors", {"AuthorName": authorname, "AuthorImg": 'images/nophoto.png',
                                    "DateAdded": NEVER_LOADED if addbooks else today(),
                                    "Status": entry_status if addbooks else 'Ignored'}, {"AuthorID": authorid})

        if not addbooks:
            # if we're not loading any books, mark author as ignored
            update_author_image(authorid, refresh)
            myDB.upsert("authors", {"Status": 'Ignored', "DateAdded": today()}, {"AuthorID": authorid})
            return "[%s] Author added without books, status Ignored" % authorname

        params['authorid'] = authorid
        if refresh:
            params['refresh'] = True
        jobid = metadata_jobs.enqueue('author', authorid, authorname, params, priority, requester)
        if not wait:
            return jobid
        job = metadata_jobs.wait(jobid)
        if job and job['Status'] == metadata_jobs.DONE:
            msg = "[%s] Author update complete" % authorname
        else:
            msg = "[%s] Author update not complete. %s" % (authorname, job_message(job))
        logger.info(msg)
        return msg
    except Exception:
        msg = 'Unhandled exception in addAuthorToDB: %s' % traceback.format_exc()
        logger.error(msg)
        return msg


def job_message(job):
    """ Something we can show to the user about a job that isn't done yet, or didn't work """
    if not job:
        return ''
    if job['Status'] in metadata_jobs.UNFINISHED:
        reason = job['Reason'] or metadata_jobs.held()
        return ('It is saved in the queue and will be done automatically. %s' % reason).strip()
    return job['Reason']


def never_loaded(authorid):
    """ True if we've added this author but never managed to get their list of books """
    res = database.DBConnection().match('SELECT DateAdded FROM authors WHERE AuthorID=?', (authorid,))
    return bool(res) and res['DateAdded'] == NEVER_LOADED


def author_notice(authorid):
    """ What to say on the author page if their books haven't loaded, or the last refresh is held up.
        Returns (heading, details), empty strings if all is well """
    job = metadata_jobs.find_job('author', authorid)
    unfinished = job and job['Status'] in metadata_jobs.UNFINISHED
    if job and job['Status'] == metadata_jobs.RUNNING:
        return '', ''  # the page says so already
    reason = job['Reason'] if job else ''
    if unfinished:
        reason = reason or metadata_jobs.held()
        if reason or never_loaded(authorid):
            return 'Waiting for the book list', reason or 'The books are in the queue to load.'
    elif never_loaded(authorid):
        if job and job['Status'] == metadata_jobs.CANCELLED:
            reason = 'The lookup was cancelled.'
        return 'Never loaded', reason or "The books haven't been looked up yet. Refresh the author to do that."
    return '', ''


def queue_unloaded_authors():
    """ Queue any author who has no books yet and isn't in the queue, for example
        because they were added before there was one """
    cmd = 'SELECT AuthorID, AuthorName FROM authors WHERE DateAdded=? AND Status != "Ignored" AND AuthorID NOT IN '
    cmd += '(SELECT JobKey FROM metadata_jobs WHERE JobType="author")'
    for author in database.DBConnection().select(cmd, (NEVER_LOADED,)):
        metadata_jobs.enqueue('author', author['AuthorID'], author['AuthorName'], {'authorid': author['AuthorID']},
                              metadata_jobs.PRIORITY_BULK)


def update_author_image(authorid, refresh=False):
    myDB = database.DBConnection()
    match = myDB.match("SELECT Manual from authors WHERE AuthorID=?", (authorid,))
    if match and match['Manual']:
        return
    authorimg = getAuthorImage(authorid)
    if authorimg:
        if authorimg.startswith('http'):
            cached, success, _ = cache_img("author", authorid, authorimg, refresh=refresh)
            if success:
                authorimg = cached
        myDB.upsert("authors", {"AuthorImg": authorimg}, {"AuthorID": authorid})


def load_author(authorid, refresh=False, bookstatus=None, audiostatus=None):
    """ Fetch the books of an author in our database. Only call this from a metadata job,
        or the database upgrade. Raises NotFound or SourceError if there aren't any """
    threadname = threading.current_thread().name
    if "Thread-" in threadname:
        threading.current_thread().name = "AddAuthorToDB"
    myDB = database.DBConnection()
    dbauthor = myDB.match("SELECT * from authors WHERE AuthorID=?", (authorid,))
    if not dbauthor:
        raise metadata_jobs.NotFound('The author has been deleted.')

    authorname = dbauthor['AuthorName']
    logger.debug("Updating author %s" % authorname)
    entry_status = dbauthor['Status']
    if entry_status not in AUTHOR_STATUSES:
        entry_status = 'Active'  # default for invalid/unknown or "loading"
    first_load = dbauthor['DateAdded'] == NEVER_LOADED
    if first_load:
        bookstatus = bookstatus or bookbagofholding.CONFIG['NEWAUTHOR_STATUS']
        audiostatus = audiostatus or bookbagofholding.CONFIG['NEWAUTHOR_AUDIO']
    else:
        bookstatus = dbauthor['NewBooks'] or bookbagofholding.CONFIG['NEWBOOK_STATUS']
        audiostatus = dbauthor['NewAudio'] or bookbagofholding.CONFIG['NEWAUDIO_STATUS']

    newValueDict = {"Status": entry_status}
    myDB.upsert("authors", {"Status": "Loading"}, {"AuthorID": authorid})
    try:
        if first_load or refresh:
            update_author_image(authorid, refresh)
        answer = library.load_author_books(authorid, authorname, bookstatus=bookstatus, audiostatus=audiostatus,
                                           entrystatus=entry_status, refresh=refresh, first_load=first_load)
        update_totals(authorid)
        if not answer.error:
            # leave the date alone if the books didn't load, so the author is still due an update
            newValueDict["DateAdded"] = today()
    finally:
        myDB.action('UPDATE authors SET %s WHERE AuthorID=?' % ', '.join(myDB.genParams(newValueDict)),
                    list(newValueDict.values()) + [authorid])

    if answer.error:
        logger.warn("[%s] Author update incomplete. %s" % (authorname, answer.error))
        raise metadata_jobs.SourceError(answer.error, answer.state)
    if not myDB.match('SELECT BookID FROM books WHERE AuthorID=?', (authorid,)):
        raise metadata_jobs.NotFound('No books were found by this author.')
    logger.info("[%s] Author update complete, status %s" % (authorname, entry_status))


def author_job(params):
    """ Metadata job to load an author's books. Params are:
            authorid, refresh, bookstatus, audiostatus   see load_author
            audio_wanted      then mark their audiobooks as Wanted
            ebook_wanted      then mark their eBooks as Wanted
            asked_by          UserID of the friend who asked for those
            remove_if_empty   delete the author if there are no books
            scan ...          see scan_param
    """
    authorid = params['authorid']
    try:
        load_author(authorid, params.get('refresh', False), params.get('bookstatus'), params.get('audiostatus'))
    except metadata_jobs.NotFound:
        if any(param.startswith(SCAN_PARAM) for param in params):
            run_scans(params)  # to list the files as unmatched
        elif params.get('remove_if_empty'):
            logger.info('No books found for author %s, removing' % authorid)
            database.DBConnection().action('DELETE FROM authors WHERE AuthorID=?', (authorid,))
        raise
    libraries = [library for library, param in WANTED_PARAMS.items() if params.get(param)]
    if libraries:
        from bookbagofholding.bulkadd import author_loaded
        author_loaded(authorid, libraries, params.get('asked_by', ''))
    run_scans(params)


def scan_param(library, folder):
    """ A param for a job, to scan a folder again when the job is done. Each folder is
        a param of its own, so joining a job adds to the list """
    return {'%s%s:%s' % (SCAN_PARAM, library, folder): True}


def run_scans(params):
    from bookbagofholding.librarysync import LibraryScan
    for param in params:
        if param.startswith(SCAN_PARAM):
            library, folder = param[len(SCAN_PARAM):].split(':', 1)
            LibraryScan(folder, library, None, False)


def update_totals(AuthorID):
    myDB = database.DBConnection()
    # author totals needs to be updated every time a book is marked differently
    match = myDB.select('SELECT AuthorID from authors WHERE AuthorID=?', (AuthorID,))
    if not match:
        logger.debug('Update_totals - authorid [%s] not found' % AuthorID)
        return

    cmd = 'SELECT BookName, BookLink, BookDate, BookID from books WHERE AuthorID=?'
    cmd += ' AND Status != "Ignored" order by BookDate DESC'
    lastbook = myDB.match(cmd, (AuthorID,))

    cmd = "select sum(case status when 'Ignored' then 0 else 1 end) as unignored,"
    cmd += "sum(case when status == 'Have' then 1 when status == 'Open' then 1 "
    cmd += "when audiostatus == 'Have' then 1 when audiostatus == 'Open' then 1 "
    cmd += "else 0 end) as have, count(*) as total from books where authorid=?"
    totals = myDB.match(cmd, (AuthorID,))

    controlValueDict = {"AuthorID": AuthorID}
    newValueDict = {
        "TotalBooks": totals['total'],
        "UnignoredBooks": totals['unignored'],
        "HaveBooks": totals['have'],
        "LastBook": lastbook['BookName'] if lastbook else None,
        "LastLink": lastbook['BookLink'] if lastbook else None,
        "LastBookID": lastbook['BookID'] if lastbook else None,
        "LastDate": lastbook['BookDate'] if lastbook else None
    }
    myDB.upsert("authors", newValueDict, controlValueDict)

    library.update_series_totals(myDB, AuthorID)

    res = myDB.match('SELECT AuthorName from authors WHERE AuthorID=?', (AuthorID,))
    logger.debug('Updated totals for [%s]' % res['AuthorName'])


def import_book(bookid, ebook=None, audio=None, wait=False, title='', priority=metadata_jobs.PRIORITY_BULK,
                requester='', delay=0, **params):
    """ Add a book to the database by its ID, through the metadata jobs queue
        ebook/audio=None uses the configured default status
        wait can be True, or the most seconds to wait. Extra params are passed to book_job
        Returns the job """
    params['bookid'] = bookid
    if ebook:
        params['ebook'] = ebook
    if audio:
        params['audio'] = audio
    jobid = metadata_jobs.enqueue('book', bookid, title or bookid, params, priority, requester, delay)
    if wait:
        return metadata_jobs.wait(jobid, None if wait is True else wait)
    return metadata_jobs.get_job(jobid)


KINDS = {'ebook': 'eBook', 'audio': 'AudioBook'}


def book_job(params):
    """ Metadata job to add a book. Params are:
            bookid
            ebook, audio   status for the new book
            wishlist       name of the wishlist it's on
            search         then search for a download, if IMP_AUTOSEARCH is on
            search_now     then search for what is Wanted, whatever the settings are
            asked_by       UserID of a friend who asked for it, and can take that back while it waits
            scan ...       see scan_param
    """
    myDB = database.DBConnection()
    bookid = params['bookid']
    asked = {name: bookrequests.still_asked(bookid, library) for name, library in KINDS.items()}
    if params.get('asked_by'):
        if not any(asked.values()):
            return
        params = {**params, 'ebook': 'Skipped', 'audio': 'Skipped'}
    # several people can ask for the same book while it waits here, and each for another kind
    params = {**params, **{name: 'Wanted' for name in asked if asked[name]}}
    book = myDB.match('SELECT * FROM books WHERE BookID=?', (bookid,))
    existing = bool(book)
    if not book:
        answer = library.add_book(bookid, params.get('ebook'), params.get('audio'))
        existing = answer.saved_as not in ('', bookid)
        bookid = answer.saved_as or bookid
        book = myDB.match('SELECT * FROM books WHERE BookID=?', (bookid,))
        if not book:
            if answer.error:
                raise metadata_jobs.SourceError(answer.error, answer.state)
            raise metadata_jobs.NotFound('This book was not found.')
    bookrequests.saved_as(params['bookid'], bookid)
    if existing:
        # we had it from another source, or it arrived while we were waiting with the author's other books
        for column, status in [('Status', params.get('ebook')), ('AudioStatus', params.get('audio'))]:
            if status == 'Wanted' and book[column] in ('Skipped', 'Ignored', '', None):
                myDB.upsert('books', {column: status}, {'BookID': bookid})
    update_totals(book['AuthorID'])

    wishlist = params.get('wishlist')
    if wishlist:
        for column in ('Requester', 'AudioRequester'):
            if wishlist not in (book[column] or ''):
                myDB.upsert('books', {column: (book[column] or '') + wishlist + ' '}, {'BookID': bookid})
    if params.get('search'):
        autosearch([bookid])
    if params.get('search_now'):
        from bookbagofholding.searchbook import have_providers, search_now
        for kind, status in (('eBook', params.get('ebook')), ('AudioBook', params.get('audio'))):
            if status == 'Wanted' and have_providers():
                search_now([bookid], kind)
    run_scans(params)


def autosearch(bookids, library=None):
    """ Same behaviour as marking books Wanted by hand: search straight away if
        IMP_AUTOSEARCH is on and there are providers, otherwise the scheduled
        search will pick them up.
    """
    if not bookids or not bookbagofholding.CONFIG.get('IMP_AUTOSEARCH'):
        return
    if not (bookbagofholding.USE_NZB() or bookbagofholding.USE_TOR() or
            bookbagofholding.USE_RSS() or bookbagofholding.USE_DIRECT()):
        return
    from bookbagofholding.searchbook import search_book
    books = [{'bookid': bookid} for bookid in bookids]
    threading.Thread(target=search_book, name='SEARCHBOOK', args=[books, library]).start()


metadata_jobs.HANDLERS.update({'author': author_job, 'book': book_job})


def search_for(searchterm):
    """ search the metadata sources for a searchterm, return a list of results, best first """
    return search_with_error(searchterm)[0]


def search_with_error(searchterm, source=sources.AUTOMATIC):
    """ search the metadata sources for a searchterm, return a list of results and a message
        for the user if the search failed, which is not the same as finding nothing.
        source is the name of a source, to ask only that one
    """
    return search.search(searchterm, source)
