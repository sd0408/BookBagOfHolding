#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Counts what we ask the newznab and torznab indexers, so that Bookbag never uses up their daily limit by itself.

Searches that Bookbag does by itself, and searches for many books at once, may use a share of the limit (SEARCH_SHARE,
80 percent). The rest is for someone who wants one book now. The requests are counted over the last 24 hours, because
many indexers do that. It is also safe for one that starts again at midnight.

The limit comes from the settings of the indexer, or from its answers: many say how much of it is used, which includes
what other apps do with the same key. For an indexer whose limit nobody knows, we assume a low one.
"""

import re
import threading
import time

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import check_int

DAY = 24 * 3600
SEARCHES, DOWNLOADS = 'searches', 'downloads'
REFUSED_PAUSE = 6 * 3600  # seconds that we leave an indexer alone after it said that a limit is used up
DEAD = 3 * DAY  # an indexer that hasn't answered for this long doesn't count as one with a short outage
NEEDS = 4  # the most requests that one book takes at one indexer, see searchbook.py
LIMIT_WORDS = re.compile(r'(request|download|api|grab|hit|daily|query)\w*\s+(\w+\s+)?(limit|quota)|(limit|quota)\s+(reached|exceeded)', re.I)

_lock = threading.RLock()
_thread = threading.local()


# WHO IS SEARCHING #################################################


class Search:
    """ What happens in this thread while this is active. A search in the background may only use a share of each limit.
        This also remembers how the providers answered """
    def __init__(self, background):
        self.background, self.answered, self.missed = background, 0, 0

    def __enter__(self):
        _thread.search = self
        return self

    def __exit__(self, *_):
        _thread.search = None


def _search():
    return getattr(_thread, 'search', None)


def in_background():
    return bool(_search() and _search().background)


def answered(host=''):
    """ A provider answered a search, also if it had nothing """
    if _search():
        _search().answered += 1
    if host:
        _change(host, Answered=int(time.time()))


def missed(host=''):
    """ A provider could not be asked, because of an error. One that has been gone for days doesn't matter """
    if _search() and not (host and time.time() - (_row(host)['Answered'] or 0) > DEAD):
        _search().missed += 1


# WHAT WE USED #####################################################


def name_of(host):
    """ The same name for every way to write an address """
    return re.sub(r'^https?://', '', str(host or '').strip().lower()).rstrip('/')


def _hour(moment=None):
    return int((time.time() if moment is None else moment) // 3600)


def record(host, what=SEARCHES):
    """ Counts a request that we are about to send """
    with _lock:
        myDB = DBConnection()
        myDB.action('INSERT OR IGNORE INTO indexer_use (Indexer, Hour, What) VALUES (?, ?, ?)', (name_of(host), _hour(), what))
        myDB.action('UPDATE indexer_use SET Count=Count+1 WHERE Indexer=? AND Hour=? AND What=?',
                    (name_of(host), _hour(), what))


def record_download(host):
    """ Fetching an nzb file counts for the limit of downloads, and at many indexers also for the one of requests """
    if any(name_of(p['HOST']) == name_of(host) for p in providers()):
        record(host, DOWNLOADS)
        record(host)


def _ours(host, what=SEARCHES):
    """ How many requests we sent in the last 24 hours, or a little more """
    return DBConnection().match('SELECT ifnull(sum(Count), 0) AS n FROM indexer_use WHERE Indexer=? AND What=? AND Hour>=?',
                                (name_of(host), what, _hour(time.time() - DAY)))['n']


def forget_old():
    DBConnection().action('DELETE FROM indexer_use WHERE Hour<?', (_hour(time.time() - 2 * DAY),))


_NOTHING = {'MaxSearches': 0, 'OtherSearches': 0, 'MaxDownloads': 0, 'OtherDownloads': 0, 'Told': 0, 'Paused': 0,
            'Reason': '', 'Answered': 0}


def _row(host):
    row = DBConnection().match('SELECT * FROM indexer_limits WHERE Indexer=?', (name_of(host),))
    return dict(row) if row else dict(_NOTHING)


def _change(host, **values):
    with _lock:
        DBConnection().upsert('indexer_limits', values, {'Indexer': name_of(host)})


# WHAT THE INDEXERS SAY ############################################


def _tell(host, what, used, limit):
    column = what.capitalize()
    # what isn't ours is from another app with the same key
    _change(host, **{'Max' + column: limit, 'Other' + column: max(0, used - _ours(host, what)), 'Told': int(time.time())})


def read_limits(host, root):
    """ Reads the element that many indexers add to an answer, like <newznab:apilimits apicurrent="12" apimax="100"
        grabcurrent="1" grabmax="20"/>. It isn't in the specification, so the names differ a little """
    for element in root.iter():
        tag = str(element.tag).rpartition('}')[2].lower()
        if tag not in ('apilimits', 'limits'):
            continue
        found = {name.rpartition('}')[2].lower().replace('_', ''): value for name, value in element.attrib.items()}
        for what, prefix in ((SEARCHES, 'api'), (DOWNLOADS, 'grab')):
            limit = check_int(found.get(prefix + 'max'), 0)
            if limit > 0:
                _tell(host, what, check_int(found.get(prefix + 'current'), 0), limit)


def refused(host, message):
    """ Remembers that a limit is used up, if that is what an error is about. Returns whether it is """
    if not LIMIT_WORDS.search(str(message)):
        return False
    what = DOWNLOADS if re.search('download|grab', str(message), re.I) else SEARCHES
    numbers = re.search(r'\((\d+)\s*/\s*(\d+)\)', str(message))
    if numbers and int(numbers.group(2)):
        _tell(host, what, int(numbers.group(1)), int(numbers.group(2)))
    elif not _known_limit(host, what) and _ours(host, what):
        _tell(host, what, _ours(host, what), _ours(host, what))  # we have just found out how many it allows
    _change(host, Paused=int(time.time()) + REFUSED_PAUSE, Reason=str(message)[:200])
    logger.warn('%s says that its limit is used up: %s' % (name_of(host), message))
    return True


# HOW MUCH IS LEFT #################################################


def providers():
    return [p for p in bookbagofholding.NEWZNAB_PROV + bookbagofholding.TORZNAB_PROV if p['ENABLED'] and p['HOST']]


def for_library(library):
    """ The indexers that we use for eBook or AudioBook """
    return [p for p in providers() if ('A' if library == 'AudioBook' else 'E') in str(p['DLTYPES'])]


def share():
    return min(100, max(0, check_int(bookbagofholding.CONFIG['SEARCH_SHARE'], 80))) / 100


def _known_limit(host, what=SEARCHES):
    """ The lower one of what the settings and the indexer say, or 0 """
    setting = 'APILIMIT' if what == SEARCHES else 'DLLIMIT'
    said = [check_int(p.get(setting), 0) for p in providers() if name_of(p['HOST']) == name_of(host)]
    said.append(_row(host)['Max' + what.capitalize()])
    return min([limit for limit in said if limit > 0], default=0)


def used(host, what=SEARCHES):
    row = _row(host)
    others = row['Other' + what.capitalize()] if time.time() - (row['Told'] or 0) < DAY else 0
    return _ours(host, what) + (others or 0)


def _budget(host, what=SEARCHES):
    """ What Bookbag may use by itself in 24 hours, or None if there is no limit """
    limit = _known_limit(host, what)
    if not limit and what == SEARCHES:
        limit = max(1, check_int(bookbagofholding.CONFIG['SEARCH_ASSUMED'], 100))
    return int(limit * share()) if limit else None


def room(host):
    """ How many requests Bookbag may still send by itself """
    if _row(host)['Paused'] > time.time():
        return 0
    downloads = _budget(host, DOWNLOADS)
    if downloads is not None and used(host, DOWNLOADS) >= downloads:
        return 0  # there is no use in finding something that we can't fetch
    return max(0, _budget(host) - used(host))


def may_ask(host):
    """ Whether the search in this thread may send one more request """
    if in_background():
        return room(host) > 0
    limit = _known_limit(host)
    return not limit or used(host) < limit


def needed(host):
    """ How much room there must be before we start with a book. A very low limit has less than that """
    return max(1, min(NEEDS, _budget(host)))


def _free_at(host, what, budget, need):
    """ When enough of our requests are more than 24 hours ago """
    now, row = time.time(), _row(host)
    moments = [now]
    if row['Told'] and now - row['Told'] < DAY and row['Other' + what.capitalize()]:
        moments.append(row['Told'] + DAY)
    moments += [(use['Hour'] + 1) * 3600 + DAY for use in DBConnection().select(
        'SELECT Hour FROM indexer_use WHERE Indexer=? AND What=? AND Hour>=? ORDER BY Hour', (
            name_of(host), what, _hour(now - DAY)))]
    for moment in sorted(moments):
        ours = DBConnection().match('SELECT ifnull(sum(Count), 0) AS n FROM indexer_use WHERE Indexer=? AND What=? AND Hour>=?',
                                    (name_of(host), what, _hour(moment - DAY)))['n']
        others = row['Other' + what.capitalize()] if moment - (row['Told'] or 0) < DAY else 0
        if budget - ours - (others or 0) >= need:
            return moment
    return now + DAY


def back_at(host):
    """ When Bookbag can start with the next book at this indexer. Not later than now if it can start now """
    if room(host) >= needed(host):
        return 0
    moments = [_row(host)['Paused'], _free_at(host, SEARCHES, _budget(host), needed(host))]
    downloads = _budget(host, DOWNLOADS)
    if downloads is not None:
        moments.append(_free_at(host, DOWNLOADS, downloads, 1))
    return max(moments)


def report():
    """ What the page about searches shows for each indexer """
    from bookbagofholding.providers import blocked_entry
    found = []
    for provider in providers():
        host = provider['HOST']
        row, known, now = _row(host), _known_limit(host), time.time()
        blocked = blocked_entry(host)
        waits = max(back_at(host), blocked['resume'] if blocked else 0)
        found.append({
            'id': provider['NAME'], 'name': provider['DISPNAME'] or name_of(host), 'used': used(host),
            'limit': known or check_int(bookbagofholding.CONFIG['SEARCH_ASSUMED'], 100), 'known': bool(known),
            'may': _budget(host), 'downloads': used(host, DOWNLOADS), 'maxDownloads': _known_limit(host, DOWNLOADS),
            'setLimit': check_int(provider['APILIMIT'], 0), 'setDownloads': check_int(provider.get('DLLIMIT'), 0),
            'waits': waits if waits > now + 1 else 0,
            'why': blocked['reason'] if blocked else row['Reason'] if row['Paused'] > now else ''})
    return found
