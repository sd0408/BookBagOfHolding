#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the Maintenance page does: scans, finished downloads, exports, and restarting. The handlers that use this are in
web/care_data.py. Library Update and Library Cleanup are in metadata/migrate.py and metadata/cleanup.py.
"""

import csv
import io
import os
import threading
import time

import bookbagofholding
from bookbagofholding import images, logger
from bookbagofholding.common import scheduleJob
from bookbagofholding.database import DBConnection
from bookbagofholding.librarysync import SCANS, LibraryScan
from bookbagofholding.postprocess import processDir
from bookbagofholding.web import books

STARTED = time.time()  # changes with every restart, so that a page can see when one is done
FOLDERS = {'eBook': ('EBOOK_DIR', 'eBook'), 'AudioBook': ('AUDIO_DIR', 'audiobook')}
EXPORTS = ('have', 'wanted')
_lock = threading.Lock()


def _running(name):
    return any(thread.name == name for thread in threading.enumerate())


# SCANS ############################################################


def scanning(library):
    busy = bookbagofholding.EBOOK_UPDATE if library == 'eBook' else bookbagofholding.AUDIO_UPDATE
    return bool(busy) or _running('%s_SCAN' % library.upper())


def folder_problem(kind):
    """ Why a scan of this folder makes no sense. Without this, a disk that isn't connected looks like an empty
        library, and the scan would forget every file """
    setting, name = FOLDERS[kind.library]
    folder = bookbagofholding.CONFIG[setting]
    if not folder:
        return 'Choose the %s folder in Settings first.' % name
    if not os.path.isdir(folder):
        return 'The folder %s can not be found.' % folder
    try:
        with os.scandir(folder) as entries:
            empty = not any(entries)
    except OSError:
        return 'Bookbag may not read the folder %s.' % folder
    if empty and DBConnection().match("SELECT BookID FROM books WHERE ifnull(%s, '') != ''" % kind.file):
        return 'The folder %s is empty, but Bookbag has files in it. Check that its disk is connected.' % folder
    return ''


def start_scan(kind):
    """ Returns why we can't, or empty string """
    with _lock:
        if scanning(kind.library):
            return 'This scan is running already.'
        problem = folder_problem(kind)
        if problem:
            return problem
        threading.Thread(target=LibraryScan, name='%s_SCAN' % kind.library.upper(),
                         args=[None, kind.library, None, bool(bookbagofholding.CONFIG['FULL_SCAN'])]).start()
    return ''


def _author_folder(author, kind):
    """ Where the books of this author are, or None """
    root, name = bookbagofholding.DIRECTORY(kind.library), author['AuthorName']
    # Calibre has "Eric Van Lustbader" as the folder of Eric van Lustbader
    for folder in (name, ' '.join(word[0].upper() + word[1:] for word in name.split())):
        if os.path.isdir(os.path.join(root, folder)):
            return os.path.join(root, folder)
    book = DBConnection().match("SELECT %s AS File FROM books WHERE AuthorID=? AND ifnull(%s, '') != ''"
                                % (kind.file, kind.file), (author['AuthorID'],))
    folder = os.path.dirname(os.path.dirname(book['File'])) if book else ''
    return folder if os.path.isdir(folder) else None


def scan_author(author, kind):
    """ Returns False if this author has no folder """
    folder = _author_folder(author, kind)
    if not folder:
        logger.warn('Unable to find the folder of %s' % author['AuthorName'])
        return False
    threading.Thread(target=LibraryScan, name='AUTHOR_SCAN',
                     args=[folder, kind.library, author['AuthorID'], bool(bookbagofholding.CONFIG['FULL_SCAN'])]).start()
    return True


def stop_scan(kind):
    """ Returns False if there is none """
    if not scanning(kind.library) or kind.library not in SCANS:
        return False
    SCANS[kind.library]['stop'] = True
    return True


def _scan(kind):
    running = scanning(kind.library)
    # this is still the scan before, for the moment until the new one has started
    scan = SCANS.get(kind.library) or {}
    if running and scan.get('finished'):
        scan = {}
    return {'kind': kind.name, 'folder': bookbagofholding.CONFIG[FOLDERS[kind.library][0]], 'running': running,
            'problem': '' if running else folder_problem(kind), 'done': scan.get('done', 0),
            'total': scan.get('total', 0), 'new': scan.get('new', 0), 'stopping': running and scan.get('stop', False),
            'finished': scan.get('finished', 0), 'result': scan.get('result', '')}


def status(user):
    return {'started': STARTED, 'supervised': bookbagofholding.supervised(),
            'processing': processing(), 'pictures': _running('FINDPICTURES'), 'scans': [_scan(kind) for kind in books.kinds_for(user)]}


# DOWNLOADS ########################################################


def processing():
    return _running('POSTPROCESS') or bool(bookbagofholding.POSTPROCESS_UPDATE)


def process_downloads():
    """ Returns False if this is running already """
    with _lock:
        if processing():
            return False
        bookbagofholding.POSTPROCESS_UPDATE = True
        threading.Thread(target=processDir, name='POSTPROCESS', args=[True]).start()
    scheduleJob(action='Restart', target='PostProcessor')
    return True


# PICTURES #########################################################


def _find_pictures():
    logger.info('%s, and %s' % (images.getBookCovers(), images.getAuthorImages()))


def find_pictures():
    """ Looks for the covers and portraits that are missing. Returns False if this is running already """
    with _lock:
        if _running('FINDPICTURES'):
            return False
        threading.Thread(target=_find_pictures, name='FINDPICTURES').start()
    return True


# EXPORT ###########################################################


def export(kind, state):
    """ A csv file that our own import can read, and a spreadsheet as well """
    part, args = books._in('books.' + kind.status, books.STATES[state])
    rows = DBConnection().select(
        'SELECT BookID, AuthorName, BookName, BookSub, BookIsbn, SeriesDisplay, BookDate FROM books, authors WHERE '
        'books.AuthorID=authors.AuthorID AND ' + part + ' ORDER BY AuthorName COLLATE NOCASE, BookName COLLATE NOCASE', args)
    text = io.StringIO(newline='')
    writer = csv.writer(text)
    writer.writerow(['BookID', 'Author', 'Title', 'Subtitle', 'ISBN', 'Series', 'Released'])
    for row in rows:
        writer.writerow([row['BookID'], row['AuthorName'], row['BookName'] or '', row['BookSub'] or '',
                         row['BookIsbn'] or '', row['SeriesDisplay'] or '', books.year(row['BookDate'])])
    logger.info('Exported %s books' % len(rows))
    return text.getvalue().encode('utf-8-sig')


# RESTART ##########################################################


def stop_bookbag(restart):
    """ The main loop sees this within a second """
    for scan in SCANS.values():
        scan['stop'] = True  # otherwise the program waits until it is done
    bookbagofholding.SIGNAL = 'restart' if restart else 'shutdown'
