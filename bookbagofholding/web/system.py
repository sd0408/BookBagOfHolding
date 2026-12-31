#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What Schedules, Logs and System status show, and what their buttons do. The handlers that use this are in
web/settings_data.py.
"""

import os
import platform
import shutil
import sqlite3
import threading
import time

import bookbagofholding
from bookbagofholding import common, database, gbquota, logger, search_queue, searchbook, searchrss
from bookbagofholding.formatter import check_int, dispName
from bookbagofholding.metadata import hardcover
from bookbagofholding.version import BOOKBAGOFHOLDING_VERSION
from bookbagofholding.web import care

# SCHEDULES ########################################################


def _running(name):
    return any(thread.name == name for thread in threading.enumerate())


def _start(name, target):
    if _running(name):
        return False
    threading.Thread(target=target, name=name).start()
    return True


def _search():
    if search_queue.progress():
        return False
    return _start('SEARCHALLBOOKS', searchbook.search_book)


# name of the task: title, how often, the unit of that, what starts it now, and when it has nothing to do
TASKS = {
    'search_book': ('Search for wanted books', 'SEARCH_BOOKINTERVAL', 60, _search,
                    'Starts when there is a wanted book and a search provider'),
    'search_rss_book': ('Read RSS feeds', 'SEARCHRSS_INTERVAL', 60,
                        lambda: _start('SEARCHALLRSS', searchrss.search_rss_book), 'Starts when there is an RSS feed'),
    'search_wishlist': ('Read wish lists', 'WISHLIST_INTERVAL', 3600,
                        lambda: _start('SEARCHWISHLIST', searchrss.search_wishlist), 'Starts when there is a wish list'),
    'PostProcessor': ('Import finished downloads', 'SCAN_INTERVAL', 60, care.process_downloads,
                      'Starts when there is a download'),
    'authorUpdate': ('Update the authors with the oldest details', 'CACHE_AGE', 0,
                     lambda: _start('AUTHORUPDATE', lambda: common.authorUpdate(restart=False)), 'Paused'),
}


def _busy(name):
    return {'search_book': bool(search_queue.progress()), 'search_rss_book': _running('SEARCHALLRSS'),
            'search_wishlist': _running('SEARCHWISHLIST'), 'PostProcessor': care.processing(),
            'authorUpdate': _running('AUTHORUPDATE')}[name]


def tasks():
    found = []
    for name, (title, setting, _, _, idle) in TASKS.items():
        id = common.JOB_TARGET_MAP[name]
        job = bookbagofholding.SCHED.get_job(id) if bookbagofholding.SCHED else None
        next_run = getattr(job, 'next_run_time', None)
        found.append({'id': name, 'title': title, 'running': bool(_busy(name)),
                      'last': int(bookbagofholding.JOB_TIMES.get(id, 0)), 'next': int(next_run.timestamp()) if next_run else 0,
                      'idle': '' if next_run else idle if check_int(bookbagofholding.CONFIG[setting], 0) else 'Switched off'})
    return found


def run_task(name):
    """ Returns False if it's running already """
    if not TASKS[name][3]():
        return False
    bookbagofholding.JOB_TIMES[common.JOB_TARGET_MAP[name]] = time.time()
    return True


def pause_tasks(pause):
    """ Until someone starts them again, or Bookbag restarts """
    common.restartJobs(start='Stop' if pause else 'Restart')
    logger.info('Every scheduled task is paused' if pause else 'Every scheduled task is started again')


# LOGS #############################################################

LEVELS = ['DEBUG', 'INFO', 'WARNING', 'ERROR']
# which part of Bookbag a message is about, from the file that logged it
PLACES = {
    'Search': {'searchbook', 'search_queue', 'indexers', 'searchrss', 'providers', 'torrentparser', 'directparser', 'resultlist'},
    'Downloads': {'postprocess', 'downloadmethods', 'sabnzbd', 'nzbget', 'qbittorrent', 'transmission', 'deluge',
                  'rtorrent', 'utorrent', 'synology', 'magnet2torrent', 'calibre', 'bookrename', 'activity'},
    'Scan': {'librarysync', 'care', 'review'},
    'Lookups': {'metadata_jobs', 'importer', 'bookwork', 'images', 'gbquota', 'hardcover', 'openlibrary', 'google', 'gate',
                'identity', 'matching', 'sources', 'search', 'migrate', 'cleanup', 'library', 'csvfile'},
}
SHOWN = 200


def _place(program):
    name = program.rsplit('.', 1)[0]
    return next((place for place, names in PLACES.items() if name in names), 'Other')


def logs(q='', level='INFO', place='', limit=0):
    lowest = LEVELS.index(level) if level in LEVELS else 1
    words = q.lower().split()
    found = []
    for time_, name, thread, program, method, line, message in list(bookbagofholding.LOGLIST):
        where = _place(program)
        text = str(message)
        if (LEVELS.index(name) if name in LEVELS else 3) < lowest or (place and place != where):
            continue
        if words and not all(word in ('%s %s %s' % (text, thread, program)).lower() for word in words):
            continue
        found.append({'time': time_, 'level': name, 'place': where, 'thread': thread,
                      'where': '%s, %s, line %s' % (program, method, line), 'message': text})
    limit = max(SHOWN, limit)
    return {'total': len(found), 'messages': [dict(row, id=len(found) - n) for n, row in enumerate(found[:limit])],
            'kept': len(bookbagofholding.LOGLIST), 'most': check_int(bookbagofholding.CONFIG['LOGLIMIT'], 500),
            'details': bookbagofholding.LOGLEVEL > 1, 'folder': bookbagofholding.CONFIG['LOGDIR'], 'places': [*PLACES, 'Other']}


def log_details(on):
    """ Writes everything to the log, or the normal messages """
    bookbagofholding.LOGLEVEL = bookbagofholding.CONFIG['LOGLEVEL'] = 2 if on else 1
    bookbagofholding.config_write('General')
    logger.info('The log has %s now' % ('every detail' if on else 'the normal messages'))


def save_logs():
    """ The path of a zip file with the log files and the settings, without passwords, or None """
    logger.info(common.saveLog())
    path = os.path.join(bookbagofholding.CONFIG['LOGDIR'], 'debug.zip')
    return path if os.path.isfile(path) else None


# STATUS ###########################################################


def _disks():
    """ How full the disks of our folders are, each once """
    found = {}
    for name, folder in (('eBooks', bookbagofholding.CONFIG['EBOOK_DIR']), ('Audiobooks', bookbagofholding.CONFIG['AUDIO_DIR']),
                         ('Settings and database', bookbagofholding.DATADIR)):
        try:
            disk = found.setdefault(os.stat(folder).st_dev, {'names': [], 'usage': shutil.disk_usage(folder)})
        except (OSError, TypeError):
            continue  # it isn't there, which Library folders shows
        disk['names'].append(name)
    return [{'names': disk['names'], 'free': disk['usage'].free, 'total': disk['usage'].total} for disk in found.values()]


def _counters():
    """ What came from each provider, with how many downloads in the history failed """
    db = database.DBConnection()
    found = {}
    for row in db.select('SELECT Provider, Count FROM downloads'):
        found[(row['Provider'] or '').strip('/')] = {'books': row['Count'], 'failed': 0}
    for row in db.select("SELECT NZBprov, count(*) AS n FROM wanted WHERE Status='Failed' GROUP BY NZBprov"):
        entry = found.setdefault((row['NZBprov'] or '').strip('/'), {'books': 0, 'failed': 0})
        entry['failed'] += row['n']
    rows = [{'id': name or 'unknown', 'name': dispName(name) or 'Unknown', **entry} for name, entry in found.items()]
    return sorted(rows, key=lambda row: (-row['books'], row['name'].lower()))


def reset_counters():
    database.DBConnection().action('DELETE FROM downloads')
    logger.info('Reset the download counters of the search providers')


def status():
    db = database.DBConnection()
    return {
        'version': BOOKBAGOFHOLDING_VERSION, 'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
        'system': platform.platform(), 'docker': bookbagofholding.supervised(), 'started': care.STARTED,
        'database': {'size': os.path.getsize(bookbagofholding.DBFILE),
                     'version': db.match('PRAGMA user_version')[0]},
        'disks': _disks(), 'providers': _counters(),
        'google': {'used': gbquota.calls_today(), 'limit': check_int(bookbagofholding.CONFIG['GB_LIMIT'], 0)},
        'hardcoverLeft': hardcover.requests_left()}
