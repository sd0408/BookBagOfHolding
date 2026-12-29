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

"""
Bulk author import.

Takes a list of author names, adds each one that the metadata source can find,
marks all of their audiobooks as Wanted once the author's books have loaded,
and reports back which names could not be found and how many books were added.

Only one bulk job runs at a time. Progress is kept in a module-level dict so the
web page can poll for it while the job runs in a background thread.
"""

import copy
import re
import threading
import time
import traceback

import bookbagofholding
from bookbagofholding import logger, database, gbquota
from bookbagofholding.formatter import formatAuthorName, plural
from bookbagofholding.gb import NEVER_LOADED
from bookbagofholding.importer import addAuthorToDB, find_existing_author, update_totals

THREAD_NAME = 'BULKADDAUTHORS'
MAX_AUTHORS = 500

# Audio statuses that are safe to change to Wanted. Anything else (Have, Open,
# Snatched, Ignored, already Wanted...) is left alone.
REPLACEABLE_AUDIO_STATUS = ('Skipped', '', None)

_lock = threading.Lock()
_job = {}


def _empty_job():
    return {
        'running': False,
        'total': 0,
        'processed': 0,
        'current': '',
        'added': [],        # [{'name', 'authorid', 'books', 'audio_wanted'}]
        'existing': [],     # authors already in the library
        'not_found': [],    # names the metadata source couldn't find
        'waiting': [],      # saved, but the metadata source couldn't be reached
        'notice': '',       # why authors are waiting
        'books_added': 0,
        'audio_wanted': 0,
        'started': None,
        'finished': None,
        'error': '',
    }


_job.update(_empty_job())


def parse_author_list(text):
    """ Split pasted text into a clean list of author names.
        One author per line (semicolons also accepted). Commas are NOT treated as
        separators because names are often written "Surname, Forename".
        Blank lines and lines starting with # are ignored. Duplicates (case
        insensitive) are removed, keeping the first occurrence's order.
    """
    if not text:
        return []
    names = []
    seen = set()
    for raw in re.split(r'[\r\n;]+', text):
        name = ' '.join(raw.strip().strip('"\'').split())
        if not name or name.startswith('#'):
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def get_status():
    """ Return a snapshot of the current (or last finished) bulk job. """
    with _lock:
        return copy.deepcopy(_job)


def is_running():
    with _lock:
        return _job['running']


def start_bulk_add(text):
    """ Validate input and start the bulk job in a background thread.
        Returns (started, message).
    """
    names = parse_author_list(text)
    if not names:
        return False, 'No author names found. Enter one author per line.'
    if len(names) > MAX_AUTHORS:
        return False, 'Too many authors (%s). The limit is %s per batch.' % (len(names), MAX_AUTHORS)
    if not bookbagofholding.CONFIG.get('GB_API'):
        return False, 'No GoogleBooks API key is set, so no books can be loaded. Add one in Settings first.'

    with _lock:
        if _job['running']:
            return False, 'A bulk add is already running.'
        _job.clear()
        _job.update(_empty_job())
        _job['running'] = True
        _job['total'] = len(names)
        _job['started'] = time.time()

    threading.Thread(target=bulk_add_authors, name=THREAD_NAME, args=[names]).start()
    return True, 'Adding %s author%s' % (len(names), plural(len(names)))


def _update(**kwargs):
    with _lock:
        _job.update(kwargs)


def _append(key, value):
    with _lock:
        _job[key].append(value)


def _book_count(myDB, authorid):
    res = myDB.match('SELECT COUNT(*) as cnt FROM books WHERE AuthorID=?', (authorid,))
    return res['cnt'] if res else 0


def _never_loaded(myDB, authorid):
    """ True if we've added this author but never managed to get their list of books """
    res = myDB.match('SELECT DateAdded FROM authors WHERE AuthorID=?', (authorid,))
    return bool(res) and res['DateAdded'] == NEVER_LOADED


def mark_audiobooks_wanted(authorid):
    """ Set every audiobook for an author to Wanted, unless it's already in the
        library, snatched, ignored, or wanted. Books whose eBook is Ignored (wrong
        language etc.) are skipped too. Returns the list of BookIDs changed.
    """
    myDB = database.DBConnection()
    rows = myDB.select('SELECT BookID, AudioStatus FROM books WHERE AuthorID=? AND Status != "Ignored"',
                       (authorid,))
    bookids = [row['BookID'] for row in rows if row['AudioStatus'] in REPLACEABLE_AUDIO_STATUS]
    for bookid in bookids:
        myDB.action('UPDATE books SET AudioStatus="Wanted" WHERE BookID=?', (bookid,))
    if bookids:
        update_totals(authorid)
    return bookids


def add_one_author(name):
    """ Add a single author and mark their audiobooks Wanted.
        Returns (result, info) where result is 'added', 'existing', 'waiting' or
        'not_found' and info is a dict of details for the report.
    """
    myDB = database.DBConnection()
    authorname = formatAuthorName(name)
    if not authorname or len(authorname) < 2 or authorname == 'Unknown':
        return 'not_found', {'name': name}

    existing = find_existing_author(authorname)
    if existing and not _never_loaded(myDB, existing['AuthorID']):
        authorid = existing['AuthorID']
        wanted = mark_audiobooks_wanted(authorid)
        return 'existing', {'name': existing['AuthorName'], 'authorid': authorid,
                            'books': 0, 'audio_wanted': wanted}

    if existing:
        authorname = existing['AuthorName']

    # addAuthorToDB runs synchronously here, so the author's books have finished
    # loading by the time it returns.
    addAuthorToDB(authorname=authorname, refresh=False, addbooks=True)

    match = myDB.match('SELECT AuthorID, AuthorName FROM authors WHERE AuthorName=?', (authorname,))
    if not match:
        return 'not_found', {'name': name}

    authorid = match['AuthorID']
    books = _book_count(myDB, authorid)
    if _never_loaded(myDB, authorid):
        # Not the same as an unknown author. Keep the entry, and authorUpdate will load it later
        return 'waiting', {'name': match['AuthorName'], 'authorid': authorid}

    if books == 0:
        # The metadata source didn't know this author, don't leave an empty entry behind
        logger.info('Bulk add: no books found for [%s], removing' % authorname)
        myDB.action('DELETE FROM authors WHERE AuthorID=?', (authorid,))
        return 'not_found', {'name': name}

    wanted = mark_audiobooks_wanted(authorid)
    return 'added', {'name': match['AuthorName'], 'authorid': authorid,
                     'books': books, 'audio_wanted': wanted}


def bulk_add_authors(names):
    """ Run the bulk job over a list of names. Updates the module job state as it
        goes and returns the final status dict.
    """
    all_wanted = []
    try:
        for name in names:
            _update(current=name)
            try:
                result, info = add_one_author(name)
            except Exception:
                logger.error('Bulk add failed for [%s]: %s' % (name, traceback.format_exc()))
                result, info = 'not_found', {'name': name}

            if result == 'not_found':
                _append('not_found', info['name'])
            elif result == 'waiting':
                _append('waiting', info)
                _update(notice=gbquota.pause_message() or 'Google Books did not answer.')
            else:
                wanted = info.pop('audio_wanted')
                all_wanted.extend(wanted)
                info['audio_wanted'] = len(wanted)
                _append(result, info)
                with _lock:
                    _job['books_added'] += info['books']
                    _job['audio_wanted'] += len(wanted)

            with _lock:
                _job['processed'] += 1

        status = get_status()
        logger.info('Bulk add complete: %s added, %s already in library, %s not found, '
                    '%s waiting, %s book%s added, %s audiobook%s marked Wanted' %
                    (len(status['added']), len(status['existing']), len(status['not_found']),
                     len(status['waiting']), status['books_added'], plural(status['books_added']),
                     status['audio_wanted'], plural(status['audio_wanted'])))
        if status['not_found']:
            logger.info('Bulk add authors not found: %s' % ', '.join(status['not_found']))

        _start_audio_search(all_wanted)

    except Exception:
        msg = 'Unhandled exception in bulk_add_authors: %s' % traceback.format_exc()
        logger.error(msg)
        _update(error='Bulk add stopped unexpectedly, check the log for details.')
    finally:
        _update(running=False, current='', finished=time.time())

    return get_status()


def _start_audio_search(bookids):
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
    threading.Thread(target=search_book, name='SEARCHBOOK', args=[books, 'AudioBook']).start()
