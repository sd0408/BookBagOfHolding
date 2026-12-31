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
marks all of their books as Wanted once the author's books have loaded (only the
audiobooks, unless someone chose something else),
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
from bookbagofholding import bookrequests, logger, database, gbquota, metadata_jobs
from bookbagofholding.formatter import check_int, formatAuthorName, plural
from bookbagofholding.metadata import hardcover, sources
from bookbagofholding.importer import WANTED_PARAMS, addAuthorToDB, autosearch, find_existing_author, never_loaded, \
    update_totals

THREAD_NAME = 'BULKADDAUTHORS'
MAX_AUTHORS = 500

AUDIO = ('AudioBook',)
COLUMNS = {'AudioBook': 'AudioStatus', 'eBook': 'Status'}
COUNTS = {'AudioBook': 'audio_wanted', 'eBook': 'ebook_wanted'}

# Statuses that are safe to change to Wanted. Anything else (Have, Open,
# Snatched, Ignored, already Wanted...) is left alone.
REPLACEABLE_STATUS = ('Skipped', '', None)

_lock = threading.Lock()
_job = {}
# AuthorID: {library: books marked Wanted}, for authors the running bulk job is waiting for
_loading = {}
_jobs = {}  # AuthorID: JobID, for the authors that stop() has to cancel


def _empty_job():
    return {
        'running': False,
        'total': 0,
        'processed': 0,
        'current': '',
        'stopping': False,
        'added': [],        # [{'name', 'authorid', 'books', 'audio_wanted', 'ebook_wanted'}]
        'existing': [],     # authors already in the library
        'not_found': [],    # names the metadata source couldn't find
        'waiting': [],      # saved, but the metadata source couldn't be reached
        'stopped': [],      # names that were left when someone stopped it
        'notice': '',       # why authors are waiting
        'books_added': 0,
        'audio_wanted': 0,
        'ebook_wanted': 0,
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


def estimate(count):
    """ Say how many requests a bulk add of count authors needs, and how long that takes.
        We can't know how many books they have, so it's a range """
    if count < 1:
        return ''
    ahead = metadata_jobs.count_unfinished(metadata_jobs.PRIORITY_BULK)
    source = sources.for_authors()
    least, most = [count * requests for requests in source.author_requests]
    if source.name == 'google':
        used = gbquota.calls_today()
        limit = gbquota.daily_limit()
        left = max(0, limit - used)
        msg = 'This needs between {:,} and {:,} requests to Google Books. '.format(least, most)
        msg += 'The {} is {:,} a day, and {:,} {} been used today. '.format(
            'limit' if check_int(bookbagofholding.CONFIG['GB_LIMIT'], 0) else 'standard limit', limit, used,
            'has' if used == 1 else 'have')
    else:
        msg = 'This needs about {:,} requests to {}. '.format(most, source.label)
        limit = left = None
        if source.name == 'hardcover':
            limit = hardcover.DAILY_LIMIT
            left = hardcover.requests_left()
            if left is None:
                left = limit
                msg += 'The standard limit is {:,} a day. '.format(limit)
            else:
                msg += '{:,} are left today. '.format(left)
    if ahead:
        msg += '{:,} lookup{} ahead of these authors. '.format(ahead, ' is' if ahead == 1 else 's are')
    needed = most + ahead * source.author_requests[1]
    if limit is None or (needed <= left and source.name != 'google' and not source.state().message):
        minutes = -(-needed // 60)  # we send one a second
        return msg + 'It takes about {:,} minute{}.'.format(minutes, plural(minutes))
    short = needed - (0 if source.state().message else left)
    if short <= 0:
        return msg + 'All of them should load today.'
    days = -(-short // limit)
    return msg + ('It could take up to %s more day%s for all of them to load, and you can leave it to run.' %
                  (days, plural(days)))


def get_status():
    """ Return a snapshot of the current (or last finished) bulk job. """
    with _lock:
        return copy.deepcopy(_job)


def is_running():
    with _lock:
        return _job['running']


def start_bulk_add(text, requester='', libraries=AUDIO):
    """ Validate input and start the bulk job in a background thread.
        libraries are the kinds of books to get, which can be none.
        Returns (started, message).
    """
    names = parse_author_list(text)
    if not names:
        return False, 'No author names found. Enter one author per line.'
    if len(names) > MAX_AUTHORS:
        return False, 'Too many authors (%s). The limit is %s per batch.' % (len(names), MAX_AUTHORS)
    problem = sources.state().problem
    if problem:
        return False, problem

    with _lock:
        if _job['running']:
            return False, 'A bulk add is already running.'
        _job.clear()
        _job.update(_empty_job())
        _job['running'] = True
        _job['total'] = len(names)
        _job['started'] = time.time()

    threading.Thread(target=bulk_add_authors, name=THREAD_NAME, args=[names, requester, tuple(libraries)]).start()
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


def stop():
    """ Leave out the authors that haven't loaded yet. Returns False if nothing is running """
    with _lock:
        if not _job['running']:
            return False
        _job['stopping'] = True
        jobs = list(_jobs.values())
    for jobid in jobs:
        metadata_jobs.cancel(jobid)
    return True


def _stopping():
    with _lock:
        return _job.get('stopping', False)


def mark_wanted(authorid, library, asked_by=''):
    """ Set every book of an author to Wanted, unless it's already in the library,
        snatched, ignored, or wanted. Audiobooks whose eBook is Ignored (wrong
        language etc.) are skipped too. Returns the list of BookIDs changed.
    """
    myDB = database.DBConnection()
    column = COLUMNS[library]
    rows = myDB.select('SELECT BookID, %s AS State FROM books WHERE AuthorID=? AND Status != "Ignored"' % column,
                       (authorid,))
    bookids = [row['BookID'] for row in rows if row['State'] in REPLACEABLE_STATUS]
    bookrequests.remember(asked_by, bookids, library)
    for bookid in bookids:
        myDB.action('UPDATE books SET %s="Wanted" WHERE BookID=?' % column, (bookid,))
    if bookids:
        update_totals(authorid)
    return bookids


def author_loaded(authorid, libraries=AUDIO, asked_by=''):
    """ Called by the metadata job when the books of an author we queued have loaded,
        which can be long after the bulk add finished """
    wanted = {library: mark_wanted(authorid, library, asked_by) for library in libraries}
    with _lock:
        if authorid in _loading:
            _loading[authorid] = wanted  # bulk_add_authors will report it and start one search for them all
            return
    for library, bookids in wanted.items():
        autosearch(bookids, library)


def queue_author(name, requester='', libraries=AUDIO):
    """ Queue a single author, whose books will be Wanted when they load.
        Returns (result, info) where result is 'queued', 'existing' or 'not_found'
        and info is a dict of details for the report.
    """
    authorname = formatAuthorName(name)
    if not authorname or len(authorname) < 2 or authorname == 'Unknown':
        return 'not_found', {'name': name}

    existing = find_existing_author(authorname)
    if existing:
        authorname = existing['AuthorName']
        authorid = existing['AuthorID']
        if not never_loaded(authorid):
            return 'existing', {'name': authorname, 'authorid': authorid, 'books': 0,
                                'wanted': {library: mark_wanted(authorid, library, requester) for library in libraries}}

    params = {WANTED_PARAMS[library]: True for library in libraries}
    if libraries:
        params['asked_by'] = requester
    if set(libraries) != set(AUDIO):  # someone chose, so the settings for new authors don't decide
        params.update({'bookstatus': 'Skipped', 'audiostatus': 'Skipped'})
    jobid = addAuthorToDB(authorname=authorname, wait=False, priority=metadata_jobs.PRIORITY_BULK,
                          requester=requester, remove_if_empty=True, **params)
    job = metadata_jobs.get_job(jobid)
    return 'queued', {'name': authorname, 'authorid': job['JobKey'], 'jobid': jobid}


def wait_for_author(info):
    """ Wait for a queued author. Returns (result, info) like queue_author, where
        result is 'added', 'not_found', 'waiting' or 'stopped'
    """
    jobid = info.pop('jobid')
    job = metadata_jobs.wait(jobid)
    if job and job['Status'] == metadata_jobs.NOT_FOUND:
        return 'not_found', info
    if _stopping() and (not job or job['Status'] == metadata_jobs.CANCELLED):
        myDB = database.DBConnection()
        if never_loaded(info['authorid']) and not _book_count(myDB, info['authorid']):
            myDB.action('DELETE FROM authors WHERE AuthorID=?', (info['authorid'],))
        return 'stopped', info
    if not job or job['Status'] != metadata_jobs.DONE:
        return 'waiting', info
    with _lock:
        wanted = _loading.pop(info['authorid'], None) or {}
    info['books'] = _book_count(database.DBConnection(), info['authorid'])
    info['wanted'] = wanted
    return 'added', info


def _report(result, info, all_wanted):
    if result in ('not_found', 'stopped'):
        _append(result, info['name'])
    elif result == 'waiting':
        _append('waiting', info)
        _update(notice=metadata_jobs.held() or 'Some lookups did not get an answer. These authors will be tried again.')
    else:
        wanted = info.pop('wanted')
        for library, count in COUNTS.items():
            bookids = wanted.get(library, [])
            if bookids:
                all_wanted.setdefault(library, []).extend(bookids)
            info[count] = len(bookids)
        _append(result, info)
        with _lock:
            _job['books_added'] += info['books']
            for count in COUNTS.values():
                _job[count] += info[count]
    with _lock:
        _job['processed'] += 1


def bulk_add_authors(names, requester='', libraries=AUDIO):
    """ Run the bulk job over a list of names. Updates the module job state as it
        goes and returns the final status dict.
        All the authors are saved in the queue first, so none are lost if we stop
    """
    all_wanted = {}
    queued = []
    try:
        for name in names:
            if _stopping():
                _report('stopped', {'name': name}, all_wanted)
                continue
            _update(current=name)
            try:
                result, info = queue_author(name, requester, libraries)
            except Exception:
                logger.error('Bulk add failed for [%s]: %s' % (name, traceback.format_exc()))
                result, info = 'not_found', {'name': name}
            if result == 'queued':
                queued.append(info)
                with _lock:
                    _loading.setdefault(info['authorid'], None)
                    _jobs[info['authorid']] = info['jobid']
                if _stopping():  # stop() may have looked just before we added it
                    metadata_jobs.cancel(info['jobid'])
            else:
                _report(result, info, all_wanted)

        for info in queued:
            _update(current=info['name'])
            result, info = wait_for_author(info)
            _report(result, info, all_wanted)

        status = get_status()
        logger.info('Bulk add complete: %s added, %s already in library, %s not found, '
                    '%s waiting, %s book%s added, %s audiobook%s and %s eBook%s marked Wanted' %
                    (len(status['added']), len(status['existing']), len(status['not_found']),
                     len(status['waiting']), status['books_added'], plural(status['books_added']),
                     status['audio_wanted'], plural(status['audio_wanted']),
                     status['ebook_wanted'], plural(status['ebook_wanted'])))
        if status['not_found']:
            logger.info('Bulk add authors not found: %s' % ', '.join(status['not_found']))

    except Exception:
        msg = 'Unhandled exception in bulk_add_authors: %s' % traceback.format_exc()
        logger.error(msg)
        _update(error='Bulk add stopped unexpectedly, check the log for details.')
    finally:
        with _lock:
            # any that load after this start their own search
            for wanted in _loading.values():
                for library, bookids in (wanted or {}).items():
                    all_wanted.setdefault(library, []).extend(bookids)
            _loading.clear()
            _jobs.clear()
        for library, bookids in all_wanted.items():
            autosearch(bookids, library)
        _update(running=False, current='', finished=time.time())

    return get_status()
