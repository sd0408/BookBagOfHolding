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


import json
import os
import shutil
import sys
import threading

import configparser
import queue
from urllib.parse import urlsplit, urlunsplit

import cherrypy
import bookbagofholding
from bookbagofholding import logger, database
from bookbagofholding.bookrename import audioProcess, nameVars
from bookbagofholding.bookwork import setWorkPages, getWorkPage, getBookAuthors, setAllBookAuthors, \
    setWorkID, get_book_desc
from bookbagofholding.cache import cache_img
from bookbagofholding.calibre import syncCalibreList, calibreList
from bookbagofholding.common import clearLog, cleanCache, restartJobs, showJobs, checkRunningJobs, aaUpdate, setperm, \
    logHeader, authorUpdate, showStats
from bookbagofholding.csvfile import import_CSV, export_CSV, dump_table
from bookbagofholding.formatter import formatAuthorName, check_int, plural, makeUnicode, makeBytestr
from bookbagofholding.gb import GoogleBooks
from bookbagofholding.images import getAuthorImage, getAuthorImages, getBookCover, getBookCovers
from bookbagofholding.importer import addAuthorToDB, addAuthorNameToDB, import_book, update_totals
from bookbagofholding.metadata_jobs import ACTIONS, FILTERS, PRIORITY_USER, held, list_jobs
from bookbagofholding.librarysync import LibraryScan
from bookbagofholding.manualbook import searchItem
from bookbagofholding.postprocess import processDir, processAlternate, processOPF, processIMG, getDownloadProgress, delete_task
from bookbagofholding.providers import get_capabilities
from bookbagofholding.rssfeed import genFeed
from bookbagofholding.searchbook import search_book
from bookbagofholding.searchrss import search_rss_book, search_wishlist


cmd_dict = {'help': 'list available commands. ' +
                    'Time consuming commands take an optional &wait parameter if you want to wait for completion, ' +
                    'otherwise they return OK straight away and run in the background',
            'showMonths': 'List installed monthnames',
            'dumpMonths': 'Save installed monthnames to file',
            'saveTable': '&table= Save a database table to a file',
            'getIndex': 'list all authors',
            'getAuthor': '&id= get author by AuthorID and list their books',
            'getAuthorImage': '&id= get an image for this author',
            'setAuthorImage': '&id= &img= set a new image for this author',
            'setAuthorLock': '&id= lock author name/image/dates',
            'setAuthorUnlock': '&id= unlock author name/image/dates',
            'setBookLock': '&id= lock book details',
            'setBookUnlock': '&id= unlock book details',
            'setBookImage': '&id= &img= set a new image for this book',
            'getAuthorImages': '[&wait] get images for all authors without one',
            'getWanted': 'list wanted books',
            'getRead': 'list read books for current user',
            'getToRead': 'list to-read books for current user',
            'getSnatched': 'list snatched books',
            'getHistory': 'list history',
            'getMetadataQueue': '[&show=unfinished/problems/finished/all] list metadata lookups, and why they are waiting',
            'retryMetadataJob': '&id= try a metadata lookup again by JobID (admin only)',
            'cancelMetadataJob': '&id= cancel a metadata lookup by JobID (admin only)',
            'prioritizeMetadataJob': '&id= move a metadata lookup to the front of the queue by JobID (admin only)',
            'getActiveDownloads': 'list active downloads with real-time progress',
            'cancelDownload': '&rowid= [&blacklist=0/1] cancel a download and optionally blacklist it',
            'cancelAllDownloads': '[&blacklist=0/1] cancel all active downloads',
            'getLogs': 'show current log',
            'getDebug': 'show debug log header',
            'getModules': 'show installed modules',
            'checkModules': 'Check using bookbagofholding library modules',
            'clearLogs': 'clear current log',
            'forceBookSearch': '[&wait] [&type=eBook/AudioBook] search for all wanted books',
            'forceRSSSearch': '[&wait] search all entries in rss feeds',
            'getRSSFeed': '&feed= [&limit=] show rss feed entries',
            'forceWishlistSearch': '[&wait] search all entries in wishlists',
            'forceProcess': '[&dir] [ignorekeepseeding] process books in download or named dir',
            'pauseAuthor': '&id= pause author by AuthorID',
            'resumeAuthor': '&id= resume author by AuthorID',
            'ignoreAuthor': '&id= ignore author by AuthorID',
            'refreshAuthor': '&name= [&refresh] reload author (and their books) by name, optionally refresh cache',
            'authorUpdate': 'update the oldest author, if any are overdue',
            'forceActiveAuthorsUpdate': '[&wait] [&refresh] reload all active authors and book data, refresh cache',
            'forceLibraryScan': '[&wait] [&remove] [&dir=] [&id=] rescan whole or part book library',
            'forceAudioBookScan': '[&wait] [&remove] [&dir=] [&id=] rescan whole or part audiobook library',
            'getVersion': 'show bookbagofholding version',
            'listNabProviders': 'list newznab and torznab providers (Prowlarr compatible)',
            'addProvider': '&type=newznab/torznab &host= &apikey= [&name=] [&categories=] add a provider',
            'add': '&type=newznab/torznab &host= &apikey= [&name=] [&categories=] add a provider (alias)',
            'delProvider': '&name= delete a provider by name',
            'del': '&name= delete a provider by name (alias)',
            'changeProvider': '&name= [&host=] [&apikey=] [&enabled=] [&categories=] modify a provider',
            'change': '&name= [&host=] [&apikey=] [&enabled=] [&categories=] modify a provider (alias)',
            'shutdown': 'stop bookbagofholding',
            'restart': 'restart bookbagofholding',
            'findAuthor': '&name= search googlebooks for named author',
            'findBook': '&name= search googlebooks for named book',
            'addBook': '&id= add book details to the database',
            'moveBooks': '&fromname= &toname= move all books from one author to another by AuthorName',
            'moveBook': '&id= &toid= move one book to new author by BookID and AuthorID',
            'addAuthor': '&name= add author to database by name',
            'addAuthorID': '&id= add author to database by AuthorID',
            'removeAuthor': '&id= remove author from database by AuthorID',
            'queueBook': '&id= [&type=eBook/AudioBook] mark book as Wanted, default eBook',
            'unqueueBook': '&id= [&type=eBook/AudioBook] mark book as Skipped, default eBook',
            'readCFG': '&name=&group= read value of config variable "name" in section "group"',
            'writeCFG': '&name=&group=&value= set config variable "name" in section "group" to value',
            'loadCFG': 'reload config from file',
            'getBookCover': '&id= [&src=] fetch cover link from cache/cover/librarything/google for BookID',
            'getAllBooks': 'list all books in the database',
            'listNoLang': 'list all books in the database with unknown language',
            'listNoDesc': 'list all books in the database with no description',
            'listNoISBN': 'list all books in the database with no isbn',
            'listNoBooks': 'list all authors in the database with no books',
            'listIgnoredAuthors': 'list all authors in the database marked ignored',
            'listIgnoredBooks': 'list all books in the database marked ignored',
            'listMissingWorkpages': 'list all books with errorpage or no workpage',
            'searchBook': '&id= [&wait] [&type=eBook/AudioBook] search for one book by BookID',
            'searchItem': '&item= get search results for an item (author, title, isbn)',
            'interactiveSearch': '&id= [&library=eBook/AudioBook] get all search results for a book by BookID',
            'blacklistResult': '&url= &title= &provider= &bookid= [&library=] add a search result to blacklist for this book',
            'showStats': 'show database statistics',
            'showJobs': 'show status of running jobs',
            'restartJobs': 'restart background jobs',
            'showThreads': 'show threaded processes',
            'checkRunningJobs': 'ensure all needed jobs are running',
            'vacuum': 'vacuum the database',
            'getWorkPage': '&id= Get url of Librarything BookWork using BookID',
            'getBookCovers': '[&wait] Check all books for cached cover and download one if missing',
            'getBookAuthors': '&id= Get list of authors associated with this book',
            'cleanCache': '[&wait] Clean unused and expired files from the Bookbag of Holding caches',
            'setNoDesc': 'Set book descriptions for all books without one',
            'setWorkPages': '[&wait] Set the WorkPages links in the database',
            'setAllBookAuthors': '[&wait] Set all authors for all books from book workpages',
            'setWorkID': '[&wait] [&bookids] Set WorkID for all books that dont have one, or bookids',
            'importAlternate': '[&wait] [&dir=] Import books from named or alternate folder and any subfolders',
            'includeAlternate': '[&wait] [&dir=] Include books from named or alternate folder and any subfolders',
            'importCSVwishlist': '[&wait] [&dir=] Import a CSV wishlist from named or alternate directory',
            'exportCSVwishlist': '[&wait] [&dir=] Export a CSV wishlist to named or alternate directory',
            'writeOPF': '&id= [&refresh] write out an opf file for a bookid, optionally overwrite existing opf',
            'writeAllOPF': '[&refresh] write out opf files for all books, optionally overwrite existing opf',
            'renameAudio': '&id Rename an audiobook using configured pattern',
            'createPlaylist': '&id Create playlist for an audiobook',
            'nameVars': '&id Show the name variables that would be used for a bookid',
            'showCaps': '&provider= get a list of capabilities from a provider',
            'calibreList': '[&toread=] [&read=] get a list of books in calibre library',
            'syncCalibreList': '[&toread=] [&read=] sync list of read/toread books with calibre',
            'logMessage': '&level= &text=  send a message to bookbagofholding logger',
            }


class Api(object):
    def __init__(self):

        self.apikey = None
        self.cmd = None
        self.id = None

        self.kwargs = None

        self.data = None

        self.callback = None

    def checkParams(self, **kwargs):

        if not bookbagofholding.CONFIG['API_ENABLED']:
            self.data = 'API not enabled'
            return

        if 'apikey' not in kwargs:
            self.data = 'Missing api key'
            return

        provided_key = kwargs['apikey']
        global_key = bookbagofholding.CONFIG.get('API_KEY', '')

        # Check global API key first (admin access)
        if global_key and len(global_key) == 32:
            if provided_key == global_key:
                self.apikey = kwargs.pop('apikey')
                self.user_perms = bookbagofholding.perm_admin
                self.api_user = 'admin'
            else:
                # Global key is configured but provided key doesn't match
                # Try per-user API key
                try:
                    myDB = database.DBConnection()
                    user = myDB.match(
                        'SELECT UserID, UserName, Perms FROM users WHERE ApiKey=?',
                        (provided_key,)
                    )
                    if user:
                        self.apikey = kwargs.pop('apikey')
                        self.user_perms = user['Perms'] or 0
                        self.api_user = user['UserName']
                    else:
                        self.data = 'Incorrect API key'
                        return
                except Exception:
                    self.data = 'Incorrect API key'
                    return
        elif not global_key:
            # No global key configured - check for per-user API keys only
            try:
                myDB = database.DBConnection()
                user = myDB.match(
                    'SELECT UserID, UserName, Perms FROM users WHERE ApiKey=?',
                    (provided_key,)
                )
                if user:
                    self.apikey = kwargs.pop('apikey')
                    self.user_perms = user['Perms'] or 0
                    self.api_user = user['UserName']
                else:
                    self.data = 'API key not generated'
                    return
            except Exception:
                self.data = 'API key not generated'
                return
        else:
            # Global key configured but invalid length
            self.data = 'API key is invalid'
            return

        if 'cmd' not in kwargs:
            self.data = 'Missing parameter: cmd, try cmd=help'
            return

        if kwargs['cmd'] not in cmd_dict:
            self.data = 'Unknown command: %s, try cmd=help' % kwargs['cmd']
            return
        else:
            self.cmd = kwargs.pop('cmd')

        self.kwargs = kwargs
        self.data = 'OK'

    @property
    def fetchData(self):

        threading.currentThread().name = "API"

        if self.data == 'OK':
            remote_ip = cherrypy.request.headers.get('X-Forwarded-For')  # apache2
            if not remote_ip:
                remote_ip = cherrypy.request.headers.get('X-Host')  # lighthttpd
            if not remote_ip:
                remote_ip = cherrypy.request.headers.get('Remote-Addr')
            else:
                remote_ip = cherrypy.request.remote.ip
            logger.debug('Received API command from %s: %s %s' % (remote_ip, self.cmd, self.kwargs))
            methodToCall = getattr(self, "_" + self.cmd)
            methodToCall(**self.kwargs)

            if 'callback' not in self.kwargs:
                if isinstance(self.data, str):
                    return self.data
                else:
                    return json.dumps(self.data)
            else:
                self.callback = self.kwargs['callback']
                self.data = json.dumps(self.data)
                self.data = self.callback + '(' + self.data + ');'
                return self.data
        else:
            return self.data

    @staticmethod
    def _dic_from_query(query):

        myDB = database.DBConnection()
        rows = myDB.select(query)

        rows_as_dic = []

        for row in rows:
            row_as_dic = dict(list(zip(list(row.keys()), row)))
            rows_as_dic.append(row_as_dic)

        return rows_as_dic

    def _getRSSFeed(self, **kwargs):
        if 'feed' in kwargs:
            ftype = kwargs['feed']
        else:
            ftype = 'eBook'

        if 'limit' in kwargs:
            limit = kwargs['limit']
        else:
            limit = 10

        # url might end in .xml
        if not limit.isdigit():
            try:
                limit = int(limit.split('.')[0])
            except (IndexError, ValueError):
                limit = 10

        userid = 0
        scheme, netloc, path, qs, anchor = urlsplit(cherrypy.url())
        netloc = cherrypy.request.headers.get('X-Forwarded-Host')
        if not netloc:
            netloc = cherrypy.request.headers.get('Host')
        path = path.replace('rssFeed', '').rstrip('/')
        baseurl = urlunsplit((scheme, netloc, path, qs, anchor))
        self.data = genFeed(ftype, limit=limit, user=userid, baseurl=baseurl)

    def _syncCalibreList(self, **kwargs):
        col1 = None
        col2 = None
        if 'toread' in kwargs:
            col2 = kwargs['toread']
        if 'read' in kwargs:
            col1 = kwargs['read']
        self.data = syncCalibreList(col1, col2)

    def _calibreList(self, **kwargs):
        col1 = None
        col2 = None
        if 'toread' in kwargs:
            col2 = kwargs['toread']
        if 'read' in kwargs:
            col1 = kwargs['read']
        self.data = calibreList(col1, col2)

    def _showCaps(self, **kwargs):
        if 'provider' not in kwargs:
            self.data = 'Missing parameter: provider'
            return

        prov = kwargs['provider']
        match = False
        for provider in bookbagofholding.NEWZNAB_PROV:
            if prov == provider['HOST']:
                prov = provider
                match = True
                break
        if not match:
            for provider in bookbagofholding.TORZNAB_PROV:
                if prov == provider['HOST']:
                    prov = provider
                    match = True
                    break
        if not match:
            self.data = 'Invalid parameter: provider'
            return
        self.data = get_capabilities(prov, True)

    def _help(self):
        self.data = dict(cmd_dict)

    def _getMetadataQueue(self, **kwargs):
        show = kwargs.get('show', 'unfinished')
        if show not in FILTERS:
            self.data = 'Invalid show: %s, use one of %s' % (show, ', '.join(FILTERS))
            return
        jobs, total = list_jobs(show)
        self.data = {'held': held(), 'total': total, 'jobs': jobs}

    def _metadata_job(self, action, **kwargs):
        if self.user_perms != bookbagofholding.perm_admin:
            self.data = 'Only admins can change the queue'
        elif 'id' not in kwargs:
            self.data = 'Missing parameter: id'
        elif ACTIONS[action](kwargs['id']):
            self.data = 'OK'
        else:
            self.data = "Invalid id: %s, or its status doesn't allow this" % kwargs['id']

    def _retryMetadataJob(self, **kwargs):
        self._metadata_job('retry', **kwargs)

    def _cancelMetadataJob(self, **kwargs):
        self._metadata_job('cancel', **kwargs)

    def _prioritizeMetadataJob(self, **kwargs):
        self._metadata_job('front', **kwargs)

    def _getHistory(self):
        self.data = self._dic_from_query(
            "SELECT * from wanted WHERE Status != 'Skipped' and Status != 'Ignored'")

    def _getActiveDownloads(self):
        """Return active downloads with real-time progress from clients."""
        myDB = database.DBConnection()
        downloads = myDB.select("SELECT rowid, * from wanted WHERE Status='Snatched'")
        result = []
        for dl in downloads:
            progress = -1
            if dl['Source'] and dl['DownloadID']:
                try:
                    progress = getDownloadProgress(dl['Source'], dl['DownloadID'])
                except Exception:
                    progress = -1
            result.append({
                'rowid': dl['rowid'],
                'title': dl['NZBtitle'],
                'type': dl['AuxInfo'],
                'bookId': dl['BookID'],
                'provider': dl['NZBprov'],
                'date': dl['NZBdate'],
                'size': dl['NZBsize'],
                'source': dl['Source'],
                'downloadId': dl['DownloadID'],
                'progress': progress
            })
        self.data = result

    def _cancelDownload(self, **kwargs):
        """Cancel a download and optionally blacklist it."""
        if 'rowid' not in kwargs:
            self.data = 'Missing parameter: rowid'
            return

        rowid = kwargs['rowid']
        blacklist = kwargs.get('blacklist', '0') == '1'

        myDB = database.DBConnection()
        item = myDB.match('SELECT * FROM wanted WHERE rowid=?', (rowid,))
        if not item:
            self.data = 'Download not found'
            return

        # Cancel in client
        if item['Source'] and item['DownloadID']:
            try:
                delete_task(item['Source'], item['DownloadID'], True)
            except Exception as e:
                logger.warn('Failed to cancel download from client: %s' % str(e))

        # Blacklist if requested
        if blacklist:
            add_to_blacklist(
                item['NZBurl'], item['NZBtitle'], item['NZBprov'],
                item['BookID'], item['AuxInfo'], 'Cancelled'
            )

        # Reset book status
        if item['BookID'] and item['BookID'] != 'unknown':
            if item['AuxInfo'] == 'AudioBook':
                myDB.action('UPDATE books SET AudioStatus="Wanted" WHERE BookID=? AND AudioStatus="Snatched"',
                            (item['BookID'],))
            else:
                myDB.action('UPDATE books SET Status="Wanted" WHERE BookID=? AND Status="Snatched"',
                            (item['BookID'],))

        # Remove from wanted
        myDB.action('DELETE FROM wanted WHERE rowid=?', (rowid,))
        self.data = 'Download cancelled'

    def _cancelAllDownloads(self, **kwargs):
        """Cancel all active downloads and optionally blacklist them."""
        blacklist = kwargs.get('blacklist', '0') == '1'

        myDB = database.DBConnection()
        rowlist = myDB.select('SELECT * FROM wanted WHERE Status="Snatched"')

        cancelled = 0
        for item in rowlist:
            # Cancel in client
            if item['Source'] and item['DownloadID']:
                try:
                    delete_task(item['Source'], item['DownloadID'], True)
                except Exception as e:
                    logger.warn('Failed to cancel download from client: %s' % str(e))

            # Blacklist if requested
            if blacklist:
                add_to_blacklist(
                    item['NZBurl'], item['NZBtitle'], item['NZBprov'],
                    item['BookID'], item['AuxInfo'], 'Cancelled'
                )

            # Reset book status
            if item['BookID'] and item['BookID'] != 'unknown':
                if item['AuxInfo'] == 'AudioBook':
                    myDB.action('UPDATE books SET AudioStatus="Wanted" WHERE BookID=? AND AudioStatus="Snatched"',
                                (item['BookID'],))
                else:
                    myDB.action('UPDATE books SET Status="Wanted" WHERE BookID=? AND Status="Snatched"',
                                (item['BookID'],))

            cancelled += 1

        # Remove all snatched from wanted
        myDB.action('DELETE FROM wanted WHERE Status="Snatched"')
        self.data = 'Cancelled %d downloads' % cancelled

    def _showThreads(self):
        self.data = [n.name for n in [t for t in threading.enumerate()]]

    def _showMonths(self):
        self.data = bookbagofholding.MONTHNAMES

    def _renameAudio(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        self.data = audioProcess(kwargs['id'], rename=True)

    def _createPlaylist(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        self.data = audioProcess(kwargs['id'], playlist=True)

    def _nameVars(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        self.data = nameVars(kwargs['id'])

    def _saveTable(self, **kwargs):
        if 'table' not in kwargs:
            self.data = 'Missing parameter: table'
            return
        valid = ['users']
        if kwargs['table'] not in valid:
            self.data = 'Invalid table. Only %s' % str(valid)
            return
        self.data = "Saved %s" % dump_table(kwargs['table'], bookbagofholding.DATADIR)

    def _writeAllOPF(self, **kwargs):
        myDB = database.DBConnection()
        books = myDB.select('select BookID from books where BookFile is not null')
        counter = 0
        if books:
            for book in books:
                bookid = book['BookID']
                if 'refresh' in kwargs:
                    self._writeOPF(id=bookid, refresh=True)
                else:
                    self._writeOPF(id=bookid)
                try:
                    if self.data[1] is True:
                        counter += 1
                except IndexError:
                    counter = counter
        self.data = 'Updated opf for %s book%s' % (counter, plural(counter))

    def _writeOPF(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
            myDB = database.DBConnection()
            cmd = 'SELECT AuthorName,BookID,BookName,BookDesc,BookIsbn,BookImg,BookDate,BookLang,BookPub,'
            cmd += 'BookFile,BookRate from books,authors WHERE BookID=? and books.AuthorID = authors.AuthorID'
            res = myDB.match(cmd, (kwargs['id'],))
            if not res:
                self.data = 'No data found for bookid %s' % kwargs['id']
                return
            if not res['BookFile']:
                self.data = 'No bookfile found for bookid %s' % kwargs['id']
                return
            dest_path = os.path.dirname(res['BookFile'])
            global_name = os.path.splitext(os.path.basename(res['BookFile']))[0]
            refresh = False
            if 'refresh' in kwargs:
                refresh = True
            processIMG(dest_path, kwargs['id'], res['BookImg'], global_name, refresh)
            self.data = processOPF(dest_path, res, global_name, refresh)

    @staticmethod
    def _dumpMonths():
        json_file = os.path.join(bookbagofholding.DATADIR, 'monthnames.json')
        with open(json_file, 'w') as f:
            json.dump(bookbagofholding.MONTHNAMES, f)

    def _getWanted(self):
        self.data = self._dic_from_query(
            "SELECT * from books WHERE Status='Wanted'")

    def _getRead(self):
        userid = None
        cookie = cherrypy.request.cookie
        if cookie and 'll_uid' in list(cookie.keys()):
            userid = cookie['ll_uid'].value
        if not userid:
            self.data = 'No userid'
        else:
            self.data = self._dic_from_query(
                "SELECT haveread from users WHERE userid='%s'" % userid)

    def _getToRead(self):
        userid = None
        cookie = cherrypy.request.cookie
        if cookie and 'll_uid' in list(cookie.keys()):
            userid = cookie['ll_uid'].value
        if not userid:
            self.data = 'No userid'
        else:
            self.data = self._dic_from_query(
                "SELECT toread from users WHERE userid='%s'" % userid)

    def _vacuum(self):
        msg1 = self._dic_from_query("vacuum")
        msg2 = self._dic_from_query("pragma integrity_check")
        self.data = str(msg1) + str(msg2)

    def _getSnatched(self):
        self.data = self._dic_from_query(
            "SELECT * from books WHERE Status='Snatched'")

    def _getLogs(self):
        self.data = bookbagofholding.LOGLIST

    def _logMessage(self, **kwargs):
        if 'level' not in kwargs:
            self.data = 'Missing parameter: level'
            return
        if 'text' not in kwargs:
            self.data = 'Missing parameter: text'
            return
        self.data = kwargs['text']
        if kwargs['level'].upper() == 'INFO':
            logger.info(self.data)
            return
        if kwargs['level'].upper() == 'WARN':
            logger.warn(self.data)
            return
        if kwargs['level'].upper() == 'ERROR':
            logger.error(self.data)
            return
        if kwargs['level'].upper() == 'DEBUG':
            logger.debug(self.data)
            return
        self.data = 'Invalid level: %s' % kwargs['level']
        return

    def _getDebug(self):
        self.data = logHeader().replace('\n', '<br>')

    def _getModules(self):
        lst = ''
        for item in sys.modules:
            lst = lst + "%s: %s<br>" % (item, str(sys.modules[item]).replace('<', '').replace('>', ''))
        self.data = lst

    def _checkModules(self):
        lst = []
        for item in sys.modules:
            data = str(sys.modules[item]).replace('<', '').replace('>', '')
            for libname in ['apscheduler', 'bs4', 'cherrypy_cors', 'feedparser', 'fuzzywuzzy', 'html5lib',
                            'httplib2', 'magic', 'mobi', 'requests', 'rfeed', 'tinytag',
                            'unrar', 'webencodings']:
                if libname in data and 'dist-packages' in data:
                    lst.append("%s: %s" % (item, data))
        self.data = lst

    def _clearLogs(self):
        self.data = clearLog()

    def _getIndex(self):
        self.data = self._dic_from_query(
            'SELECT * from authors order by AuthorName COLLATE NOCASE')

    def _listNoLang(self):
        q = 'SELECT BookID,BookISBN,BookName,AuthorName from books,authors where '
        q += '(BookLang="Unknown" or BookLang="" or BookLang is NULL) and books.AuthorID = authors.AuthorID'
        self.data = self._dic_from_query(q)

    def _listNoDesc(self):
        q = 'SELECT BookID,BookName,AuthorName from books,authors where '
        q += '(BookDesc="" or BookDesc is NULL) and books.AuthorID = authors.AuthorID'
        self.data = self._dic_from_query(q)

    def _setNoDesc(self):
        q = 'SELECT BookID,BookName,AuthorName,BookISBN from books,authors where '
        q += '(BookDesc="" or BookDesc="No Description" or BookDesc is NULL) and books.AuthorID = authors.AuthorID'
        myDB = database.DBConnection()
        res = myDB.select(q)
        descs = 0
        logger.debug("Checking description for %s book%s" % (len(res), plural(len(res))))
        for item in res:
            isbn = item['BookISBN']
            auth = item['AuthorName']
            book = item['BookName']
            data = get_book_desc(isbn, auth, book)
            if data:
                descs += 1
                logger.debug("Updated description for %s:%s" % (auth, book))
                myDB.action('UPDATE books SET bookdesc=? WHERE bookid=?', (data, item['BookID']))
            elif data is None:
                self.data = "Error reading description, see debug log"
                break
        self.data = "Scanned %s book%s, found %s new description%s" % (len(res), plural(len(res)), descs, plural(descs))
        logger.info(self.data)

    def _listNoISBN(self):
        q = 'SELECT BookID,BookName,AuthorName from books,authors where books.AuthorID = authors.AuthorID'
        q += ' and (BookISBN="" or BookISBN is NULL)'
        self.data = self._dic_from_query(q)

    def _listNoBooks(self):
        q = 'SELECT AuthorName from authors where TotalBooks=0'
        self.data = self._dic_from_query(q)

    def _listIgnoredBooks(self):
        q = 'SELECT BookID,BookName from books where Status="Ignored"'
        self.data = self._dic_from_query(q)

    def _listIgnoredAuthors(self):
        q = 'SELECT AuthorID,AuthorName from authors where Status="Ignored"'
        self.data = self._dic_from_query(q)

    def _listMissingWorkpages(self):
        # first the ones with no workpage
        q = 'SELECT BookID from books where length(WorkPage) < 4'
        res = self._dic_from_query(q)
        # now the ones with an error page
        cache = os.path.join(bookbagofholding.CACHEDIR, "WorkCache")
        if os.path.isdir(cache):
            for cached_file in os.listdir(makeBytestr(cache)):
                cached_file = makeUnicode(cached_file)
                target = os.path.join(cache, cached_file)
                if os.path.isfile(target):
                    if os.path.getsize(target) < 500 and '.' in cached_file:
                        bookid = cached_file.split('.')[0]
                        res.append({"BookID": bookid})
        self.data = res

    def _getAuthor(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']

        author = self._dic_from_query(
            'SELECT * from authors WHERE AuthorID="' + self.id + '"')
        books = self._dic_from_query(
            'SELECT * from books WHERE AuthorID="' + self.id + '"')

        self.data = {'author': author, 'books': books}

    def _getAllBooks(self):
        q = 'SELECT authors.AuthorID,AuthorName,AuthorLink,BookName,BookSub,BookGenre,BookIsbn,BookPub,'
        q += 'BookRate,BookImg,BookPages,BookLink,BookID,BookDate,BookLang,BookAdded,books.Status '
        q += 'from books,authors where books.AuthorID = authors.AuthorID'
        self.data = self._dic_from_query(q)

    def _getBook(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']

        book = self._dic_from_query('SELECT * from books WHERE BookID="' + self.id + '"')
        self.data = {'book': book}

    def _queueBook(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
        else:
            myDB = database.DBConnection()
            res = myDB.match('SELECT Status,AudioStatus from books WHERE BookID=?', (kwargs['id'],))
            if not res:
                self.data = "Invalid id: %s" % kwargs['id']
            else:
                if 'type' in kwargs and kwargs['type'] == 'AudioBook':
                    myDB.action('UPDATE books SET AudioStatus="Wanted" WHERE BookID=?', (kwargs['id'],))
                else:
                    myDB.action('UPDATE books SET Status="Wanted" WHERE BookID=?', (kwargs['id'],))
                self.data = 'OK'

    def _unqueueBook(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
        else:
            myDB = database.DBConnection()
            res = myDB.match('SELECT Status,AudioStatus from books WHERE BookID=?', (kwargs['id'],))
            if not res:
                self.data = "Invalid id: %s" % kwargs['id']
            else:
                if 'type' in kwargs and kwargs['type'] == 'AudioBook':
                    myDB.action('UPDATE books SET AudioStatus="Skipped" WHERE BookID=?', (kwargs['id'],))
                else:
                    myDB.action('UPDATE books SET Status="Skipped" WHERE BookID=?', (kwargs['id'],))
                self.data = 'OK'

    def _pauseAuthor(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
        else:
            myDB = database.DBConnection()
            res = myDB.match('SELECT AuthorName from authors WHERE AuthorID=?', (kwargs['id'],))
            if not res:
                self.data = "Invalid id: %s" % kwargs['id']
            else:
                myDB.action('UPDATE authors SET Status="Paused" WHERE AuthorID=?', (kwargs['id'],))
                self.data = 'OK'

    def _ignoreAuthor(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
        else:
            myDB = database.DBConnection()
            res = myDB.match('SELECT AuthorName from authors WHERE AuthorID=?', (kwargs['id'],))
            if not res:
                self.data = "Invalid id: %s" % kwargs['id']
            else:
                myDB.action('UPDATE authors SET Status="Ignored" WHERE AuthorID=?', (kwargs['id'],))
                self.data = 'OK'

    def _resumeAuthor(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
        else:
            myDB = database.DBConnection()
            res = myDB.match('SELECT AuthorName from authors WHERE AuthorID=?', (kwargs['id'],))
            if not res:
                self.data = "Invalid id: %s" % kwargs['id']
            else:
                myDB.action('UPDATE authors SET Status="Active" WHERE AuthorID=?', (kwargs['id'],))
                self.data = 'OK'

    def _authorUpdate(self):
        try:
            self.data = authorUpdate(restart=False)
        except Exception as e:
            self.data = "%s %s" % (type(e).__name__, str(e))

    def _refreshAuthor(self, **kwargs):
        refresh = False
        if 'refresh' in kwargs:
            refresh = True
        if 'name' not in kwargs:
            self.data = 'Missing parameter: name'
            return
        else:
            self.id = kwargs['name']

        try:
            addAuthorToDB(self.id, refresh=refresh)
        except Exception as e:
            self.data = "%s %s" % (type(e).__name__, str(e))

    def _forceActiveAuthorsUpdate(self, **kwargs):
        refresh = False
        if 'refresh' in kwargs:
            refresh = True
        if 'wait' in kwargs:
            self.data = aaUpdate(refresh=refresh, wait=True)
        else:
            threading.Thread(target=aaUpdate, name='API-AAUPDATE', args=[refresh]).start()

    def _forceRSSSearch(self, **kwargs):
        if bookbagofholding.USE_RSS():
            if 'wait' in kwargs:
                search_rss_book()
            else:
                threading.Thread(target=search_rss_book, name='API-SEARCHRSS', args=[]).start()
        else:
            self.data = 'No rss feeds set, check config'

    def _forceWishlistSearch(self, **kwargs):
        if bookbagofholding.USE_WISHLIST():
            if 'wait' in kwargs:
                search_wishlist()
            else:
                threading.Thread(target=search_wishlist, name='API-SEARCHWISHLIST', args=[]).start()
        else:
            self.data = 'No wishlists set, check config'

    def _forceBookSearch(self, **kwargs):
        if 'type' in kwargs:
            library = kwargs['type']
        else:
            library = None
        if bookbagofholding.USE_NZB() or bookbagofholding.USE_TOR() or bookbagofholding.USE_RSS() or bookbagofholding.USE_DIRECT():
            if 'wait' in kwargs:
                search_book(library=library)
            else:
                threading.Thread(target=search_book, name='API-SEARCHALLBOOK', args=[None, library]).start()
        else:
            self.data = "No search methods set, check config"

    @staticmethod
    def _forceProcess(**kwargs):
        startdir = None
        if 'dir' in kwargs:
            startdir = kwargs['dir']
        ignore = False
        if 'ignoreclient' in kwargs:
            ignore = True
        processDir(startdir=startdir, ignoreclient=ignore)

    @staticmethod
    def _forceLibraryScan(**kwargs):
        startdir = None
        authid = None
        remove = False
        if 'remove' in kwargs:
            remove = True
        if 'dir' in kwargs:
            startdir = kwargs['dir']
        if 'id' in kwargs:
            authid = kwargs['id']
        if 'wait' in kwargs:
            LibraryScan(startdir=startdir, library='eBook', authid=authid, remove=remove)
        else:
            threading.Thread(target=LibraryScan, name='API-LIBRARYSCAN',
                             args=[startdir, 'eBook', authid, remove]).start()

    @staticmethod
    def _forceAudioBookScan(**kwargs):
        startdir = None
        authid = None
        remove = False
        if 'remove' in kwargs:
            remove = True
        if 'dir' in kwargs:
            startdir = kwargs['dir']
        if 'id' in kwargs:
            authid = kwargs['id']
        if 'wait' in kwargs:
            LibraryScan(startdir=startdir, library='AudioBook', authid=authid, remove=remove)
        else:
            threading.Thread(target=LibraryScan, name='API-LIBRARYSCAN',
                             args=[startdir, 'AudioBook', authid, remove]).start()

    def _cleanCache(self, **kwargs):
        if 'wait' in kwargs:
            self.data = cleanCache()
        else:
            threading.Thread(target=cleanCache, name='API-CLEANCACHE', args=[]).start()

    def _setWorkPages(self, **kwargs):
        if 'wait' in kwargs:
            self.data = setWorkPages()
        else:
            threading.Thread(target=setWorkPages, name='API-SETWORKPAGES', args=[]).start()

    def _setWorkID(self, **kwargs):
        ids = None
        if 'bookids' in kwargs:
            ids = kwargs['bookids']
        if 'wait' in kwargs:
            self.data = setWorkID(ids)
        else:
            threading.Thread(target=setWorkID, name='API-SETWORKID', args=[ids]).start()

    def _setAllBookAuthors(self, **kwargs):
        if 'wait' in kwargs:
            self.data = setAllBookAuthors()
        else:
            threading.Thread(target=setAllBookAuthors, name='API-SETALLBOOKAUTHORS', args=[]).start()

    def _getBookCovers(self, **kwargs):
        if 'wait' in kwargs:
            self.data = getBookCovers()
        else:
            threading.Thread(target=getBookCovers, name='API-GETBOOKCOVERS', args=[]).start()

    def _getAuthorImages(self, **kwargs):
        if 'wait' in kwargs:
            self.data = getAuthorImages()
        else:
            threading.Thread(target=getAuthorImages, name='API-GETAUTHORIMAGES', args=[]).start()

    def _getVersion(self):
        from bookbagofholding.version import BOOKBAGOFHOLDING_VERSION
        self.data = {
            'Success': True,
            'install_type': BOOKBAGOFHOLDING_VERSION,
            'current_version': BOOKBAGOFHOLDING_VERSION,
            'latest_version': BOOKBAGOFHOLDING_VERSION,
            'commits_behind': 0,
        }

    def _listNabProviders(self):
        """Return newznab and torznab providers in Prowlarr-compatible format."""
        newznabs = []
        for provider in bookbagofholding.NEWZNAB_PROV:
            categories = []
            if provider.get('BOOKSCAT'):
                categories.append(provider['BOOKSCAT'])
            if provider.get('AUDIOCAT'):
                categories.append(provider['AUDIOCAT'])
            if provider.get('COMICSCAT'):
                categories.append(provider['COMICSCAT'])
            newznabs.append({
                'Name': provider.get('NAME', ''),
                'Dispname': provider.get('DISPNAME', provider.get('NAME', '')),
                'Host': provider.get('HOST', ''),
                'Apikey': provider.get('API', ''),
                'Enabled': bool(provider.get('ENABLED', False)),
                'Categories': ','.join(filter(None, categories)),
            })

        torznabs = []
        for provider in bookbagofholding.TORZNAB_PROV:
            categories = []
            if provider.get('BOOKSCAT'):
                categories.append(provider['BOOKSCAT'])
            if provider.get('AUDIOCAT'):
                categories.append(provider['AUDIOCAT'])
            if provider.get('COMICSCAT'):
                categories.append(provider['COMICSCAT'])
            torznabs.append({
                'Name': provider.get('NAME', ''),
                'Dispname': provider.get('DISPNAME', provider.get('NAME', '')),
                'Host': provider.get('HOST', ''),
                'Apikey': provider.get('API', ''),
                'Enabled': bool(provider.get('ENABLED', False)),
                'Categories': ','.join(filter(None, categories)),
            })

        self.data = {
            'Success': True,
            'Data': {
                'Newznabs': newznabs,
                'Torznabs': torznabs,
            },
            'Error': {'Code': 200, 'Message': 'OK'},
        }

    def _addProvider(self, **kwargs):
        """Add a new newznab or torznab provider (Prowlarr compatible)."""
        # Prowlarr uses 'providertype', also accept 'type' for compatibility
        prov_type = kwargs.get('providertype', kwargs.get('type', '')).lower()
        if prov_type not in ('newznab', 'torznab'):
            self.data = {
                'Success': False,
                'Error': {'Code': 400, 'Message': 'Missing or invalid type parameter (newznab/torznab)'},
            }
            return

        host = kwargs.get('host', '')
        if not host:
            self.data = {
                'Success': False,
                'Error': {'Code': 400, 'Message': 'Missing host parameter'},
            }
            return

        # Prowlarr uses 'prov_apikey', also accept 'apikey' for compatibility
        apikey = kwargs.get('prov_apikey', kwargs.get('apikey', ''))
        dispname = kwargs.get('name', kwargs.get('dispname', ''))
        categories = kwargs.get('categories', '')
        enabled = kwargs.get('enabled', '1')
        priority = kwargs.get('dlpriority', kwargs.get('priority', '0'))

        if prov_type == 'newznab':
            prov_list = bookbagofholding.NEWZNAB_PROV
            prov_prefix = 'Newznab'
            default_bookcat = '7000,7020'
            default_audiocat = '3030'
        else:
            prov_list = bookbagofholding.TORZNAB_PROV
            prov_prefix = 'Torznab'
            default_bookcat = '8000,8010'
            default_audiocat = '3030'

        # Find an empty slot or the last slot
        slot_index = None
        for i, prov in enumerate(prov_list):
            if not prov.get('HOST'):
                slot_index = i
                break

        if slot_index is None:
            slot_index = len(prov_list)
            # Need to add a new slot
            if prov_type == 'newznab':
                bookbagofholding.add_newz_slot()
            else:
                bookbagofholding.add_torz_slot()

        prov_name = '%s%i' % (prov_prefix, slot_index)
        if not dispname:
            dispname = prov_name

        # Update the provider
        try:
            dl_priority = int(priority)
        except (ValueError, TypeError):
            dl_priority = 0

        prov_list[slot_index].update({
            'HOST': host,
            'API': apikey,
            'DISPNAME': dispname,
            'ENABLED': 1 if str(enabled).lower() in ('1', 'true', 'yes') else 0,
            'BOOKCAT': categories if categories else default_bookcat,
            'AUDIOCAT': default_audiocat,
            'DLPRIORITY': dl_priority,
        })

        bookbagofholding.config_write(prov_name)

        self.data = {
            'Success': True,
            'Data': {'Name': prov_name, 'Dispname': dispname},
            'Error': {'Code': 200, 'Message': 'OK'},
        }

    def _delProvider(self, **kwargs):
        """Delete a provider by name (Prowlarr compatible)."""
        name = kwargs.get('name', '')
        if not name:
            self.data = {
                'Success': False,
                'Error': {'Code': 400, 'Message': 'Missing name parameter'},
            }
            return

        # Find and clear the provider
        found = False
        for prov_list in [bookbagofholding.NEWZNAB_PROV, bookbagofholding.TORZNAB_PROV]:
            for prov in prov_list:
                if prov.get('NAME', '').lower() == name.lower() or prov.get('DISPNAME', '').lower() == name.lower():
                    prov['HOST'] = ''
                    prov['API'] = ''
                    prov['ENABLED'] = 0
                    bookbagofholding.config_write(prov['NAME'])
                    found = True
                    break
            if found:
                break

        if found:
            self.data = {
                'Success': True,
                'Error': {'Code': 200, 'Message': 'OK'},
            }
        else:
            self.data = {
                'Success': False,
                'Error': {'Code': 404, 'Message': 'Provider not found'},
            }

    def _changeProvider(self, **kwargs):
        """Modify an existing provider (Prowlarr compatible)."""
        name = kwargs.get('name', '')
        if not name:
            self.data = {
                'Success': False,
                'Error': {'Code': 400, 'Message': 'Missing name parameter'},
            }
            return

        # Find the provider
        found_prov = None
        for prov_list in [bookbagofholding.NEWZNAB_PROV, bookbagofholding.TORZNAB_PROV]:
            for prov in prov_list:
                if prov.get('NAME', '').lower() == name.lower() or prov.get('DISPNAME', '').lower() == name.lower():
                    found_prov = prov
                    break
            if found_prov:
                break

        if not found_prov:
            self.data = {
                'Success': False,
                'Error': {'Code': 404, 'Message': 'Provider not found'},
            }
            return

        # Update fields if provided
        if 'host' in kwargs:
            found_prov['HOST'] = kwargs['host']
        if 'apikey' in kwargs:
            found_prov['API'] = kwargs['apikey']
        if 'dispname' in kwargs:
            found_prov['DISPNAME'] = kwargs['dispname']
        if 'enabled' in kwargs:
            found_prov['ENABLED'] = 1 if str(kwargs['enabled']).lower() in ('1', 'true', 'yes') else 0
        if 'categories' in kwargs:
            found_prov['BOOKCAT'] = kwargs['categories']
        if 'priority' in kwargs:
            try:
                found_prov['DLPRIORITY'] = int(kwargs['priority'])
            except (ValueError, TypeError):
                pass

        bookbagofholding.config_write(found_prov['NAME'])

        self.data = {
            'Success': True,
            'Error': {'Code': 200, 'Message': 'OK'},
        }

    def _add(self, **kwargs):
        """Alias for addProvider (Prowlarr compatibility)."""
        return self._addProvider(**kwargs)

    def _del(self, **kwargs):
        """Alias for delProvider (Prowlarr compatibility)."""
        return self._delProvider(**kwargs)

    def _change(self, **kwargs):
        """Alias for changeProvider (Prowlarr compatibility)."""
        return self._changeProvider(**kwargs)

    @staticmethod
    def _shutdown():
        bookbagofholding.SIGNAL = 'shutdown'

    @staticmethod
    def _restart():
        bookbagofholding.SIGNAL = 'restart'

    def _findAuthor(self, **kwargs):
        if 'name' not in kwargs:
            self.data = 'Missing parameter: name'
            return

        authorname = formatAuthorName(kwargs['name'])
        GB = GoogleBooks(authorname)
        myqueue = queue.Queue()
        search_api = threading.Thread(target=GB.find_results, name='API-GBRESULTS', args=[authorname, myqueue])
        search_api.start()
        search_api.join()
        self.data = myqueue.get()

    def _findBook(self, **kwargs):
        if 'name' not in kwargs:
            self.data = 'Missing parameter: name'
            return

        GB = GoogleBooks(kwargs['name'])
        myqueue = queue.Queue()
        search_api = threading.Thread(target=GB.find_results, name='API-GBRESULTS', args=[kwargs['name'], myqueue])
        search_api.start()
        search_api.join()
        self.data = myqueue.get()

    def _addBook(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return

        job = import_book(kwargs['id'], priority=PRIORITY_USER)
        self.data = job['Status']

    def _moveBook(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        if 'toid' not in kwargs:
            self.data = 'Missing parameter: toid'
            return
        try:
            myDB = database.DBConnection()
            authordata = myDB.match('SELECT AuthorName from authors WHERE AuthorID=?', (kwargs['toid'],))
            if not authordata:
                self.data = "No destination author [%s] in the database" % kwargs['toid']
            else:
                bookdata = myDB.match('SELECT AuthorID, BookName from books where BookID=?', (kwargs['id'],))
                if not bookdata:
                    self.data = "No bookid [%s] in the database" % kwargs['id']
                else:
                    controlValueDict = {'BookID': kwargs['id']}
                    newValueDict = {'AuthorID': kwargs['toid']}
                    myDB.upsert("books", newValueDict, controlValueDict)
                    update_totals(bookdata[0])  # we moved from here
                    update_totals(kwargs['toid'])  # to here
                    self.data = "Moved book [%s] to [%s]" % (bookdata[1], authordata[0])
            logger.debug(self.data)
        except Exception as e:
            self.data = "%s %s" % (type(e).__name__, str(e))

    def _moveBooks(self, **kwargs):
        if 'fromname' not in kwargs:
            self.data = 'Missing parameter: fromname'
            return
        if 'toname' not in kwargs:
            self.data = 'Missing parameter: toname'
            return
        try:
            myDB = database.DBConnection()
            q = 'SELECT bookid,books.authorid from books,authors where books.AuthorID = authors.AuthorID'
            q += ' and authorname=?'
            fromhere = myDB.select(q, (kwargs['fromname'],))

            tohere = myDB.match('SELECT authorid from authors where authorname=?', (kwargs['toname'],))
            if not len(fromhere):
                self.data = "No books by [%s] in the database" % kwargs['fromname']
            else:
                if not tohere:
                    self.data = "No destination author [%s] in the database" % kwargs['toname']
                else:
                    myDB.action('UPDATE books SET authorid=?, where authorname=?', (tohere[0], kwargs['fromname']))
                    self.data = "Moved %s books from %s to %s" % (len(fromhere), kwargs['fromname'], kwargs['toname'])
                    update_totals(fromhere[0][1])  # we moved from here
                    update_totals(tohere[0])  # to here

            logger.debug(self.data)
        except Exception as e:
            self.data = "%s %s" % (type(e).__name__, str(e))

    def _addAuthor(self, **kwargs):
        if 'name' not in kwargs:
            self.data = 'Missing parameter: name'
            return
        else:
            self.id = kwargs['name']
        try:
            self.data = addAuthorNameToDB(author=self.id, refresh=False)
        except Exception as e:
            self.data = "%s %s" % (type(e).__name__, str(e))

    def _addAuthorID(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
        try:
            self.data = addAuthorToDB(refresh=False, authorid=self.id)
        except Exception as e:
            self.data = "%s %s" % (type(e).__name__, str(e))

    def _searchItem(self, **kwargs):
        if 'item' not in kwargs:
            self.data = 'Missing parameter: item'
            return
        else:
            self.data = searchItem(kwargs['item'])

    def _interactiveSearch(self, **kwargs):
        """Get all search results for a book by BookID, allowing user to pick which to download.
        Parameters:
            id: BookID to search for
            library: 'eBook' or 'AudioBook' (default: eBook)
            showall: '1' to search all categories (default: '0')
        """
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return

        bookid = kwargs['id']
        library = kwargs.get('library', 'eBook')
        showall = kwargs.get('showall', '0')

        myDB = database.DBConnection()
        bookdata = myDB.match(
            'SELECT books.*, authors.AuthorName FROM books, authors '
            'WHERE books.AuthorID = authors.AuthorID AND BookID=?', (bookid,))

        if not bookdata:
            self.data = 'Book not found'
            return

        # Determine search category - use 'general' if showall is enabled
        if showall == '1':
            cat = 'general'
        else:
            cat = 'audio' if library == 'AudioBook' else 'book'

        # Build search term
        searchterm = '%s %s' % (bookdata['AuthorName'], bookdata['BookName'])
        searchterm = searchterm.strip()

        # Perform search using existing searchItem function
        results = searchItem(searchterm, bookid, cat)

        # Check blacklist status for each result
        for result in results:
            from urllib.parse import unquote_plus
            url = unquote_plus(result.get('url', ''))
            result_title = result.get('title', '')
            provider = result.get('provider', '')

            # Check if blacklisted for this book
            blacklisted = myDB.match(
                'SELECT * FROM blacklist WHERE (NZBurl=? OR (NZBprov=? AND NZBtitle=?)) '
                'AND BookID=? AND Reason="UserBlacklisted"',
                (url, provider, result_title, bookid))
            result['blacklisted'] = bool(blacklisted)

            # Format size for display
            try:
                size_bytes = int(result.get('size', 0))
                if size_bytes > 1073741824:  # > 1GB
                    result['size_display'] = '%.2f GB' % (size_bytes / 1073741824)
                elif size_bytes > 1048576:  # > 1MB
                    result['size_display'] = '%.2f MB' % (size_bytes / 1048576)
                elif size_bytes > 1024:  # > 1KB
                    result['size_display'] = '%.2f KB' % (size_bytes / 1024)
                else:
                    result['size_display'] = '%d B' % size_bytes
            except (ValueError, TypeError):
                result['size_display'] = result.get('size', 'Unknown')

        # Sort by score descending
        results = sorted(results, key=lambda x: x.get('score', 0), reverse=True)

        self.data = {
            'results': results,
            'count': len(results),
            'bookid': bookid,
            'library': library,
            'searchterm': searchterm
        }

    def _blacklistResult(self, **kwargs):
        """Add a search result to the blacklist for a specific book."""
        required = ['url', 'title', 'provider', 'bookid']
        for param in required:
            if param not in kwargs:
                self.data = 'Missing parameter: %s' % param
                return

        from bookbagofholding.database import add_to_blacklist
        from urllib.parse import unquote_plus

        url = unquote_plus(kwargs['url'])
        title = kwargs['title']
        provider = kwargs['provider']
        bookid = kwargs['bookid']
        library = kwargs.get('library')

        add_to_blacklist(url, title, provider, bookid, library, 'UserBlacklisted')
        logger.info('API: User blacklisted "%s" from %s for book %s' % (title, provider, bookid))

        self.data = 'Result blacklisted successfully'

    def _searchBook(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return

        books = [{"bookid": kwargs['id']}]
        if 'type' in kwargs:
            library = kwargs['type']
        else:
            library = None

        if bookbagofholding.USE_NZB() or bookbagofholding.USE_TOR() or bookbagofholding.USE_RSS() or bookbagofholding.USE_DIRECT():
            if 'wait' in kwargs:
                search_book(books=books, library=library)
            else:
                threading.Thread(target=search_book, name='API-SEARCHBOOK', args=[books, library]).start()
        else:
            self.data = "No search methods set, check config"

    def _removeAuthor(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']

        myDB = database.DBConnection()
        authorsearch = myDB.select('SELECT AuthorName from authors WHERE AuthorID=?', (kwargs['id'],))
        if len(authorsearch):  # to stop error if try to remove an author while they are still loading
            AuthorName = authorsearch[0]['AuthorName']
            logger.debug("Removing all references to author: %s" % AuthorName)
            myDB.action('DELETE from authors WHERE AuthorID=?', (kwargs['id'],))

    def _writeCFG(self, **kwargs):
        if 'name' not in kwargs:
            self.data = 'Missing parameter: name'
            return
        if 'value' not in kwargs:
            self.data = 'Missing parameter: value'
            return
        if 'group' not in kwargs:
            self.data = 'Missing parameter: group'
            return
        try:
            self.data = '["%s"]' % bookbagofholding.CFG.get(kwargs['group'], kwargs['name'])
            bookbagofholding.CFG.set(kwargs['group'], kwargs['name'], kwargs['value'])
            with open(bookbagofholding.CONFIGFILE, 'w') as configfile:
                bookbagofholding.CFG.write(configfile)
            bookbagofholding.config_read(reloaded=True)
        except Exception as e:
            self.data = 'Unable to update CFG entry for %s: %s, %s' % (kwargs['group'], kwargs['name'], str(e))

    def _readCFG(self, **kwargs):
        if 'name' not in kwargs:
            self.data = 'Missing parameter: name'
            return
        if 'group' not in kwargs:
            self.data = 'Missing parameter: group'
            return
        try:
            self.data = '["%s"]' % bookbagofholding.CFG.get(kwargs['group'], kwargs['name'])
        except configparser.Error:
            self.data = 'No CFG entry for %s: %s' % (kwargs['group'], kwargs['name'])

    @staticmethod
    def _loadCFG():
        bookbagofholding.config_read(reloaded=True)

    def _getBookAuthors(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
        self.data = getBookAuthors(self.id)

    def _getWorkPage(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
        self.data = getWorkPage(self.id)

    def _getBookCover(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
        if 'src' in kwargs:
            self.data = getBookCover(self.id, kwargs['src'])
        else:
            self.data = getBookCover(self.id)

    def _getAuthorImage(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
        self.data = getAuthorImage(self.id)

    def _lock(self, table, itemid, state):
        myDB = database.DBConnection()
        dbentry = myDB.match('SELECT %sID from %ss WHERE %sID=%s' % (table, table, table, itemid))
        if dbentry:
            myDB.action('UPDATE %ss SET Manual="%s" WHERE %sID=%s' % (table, state, table, itemid))
        else:
            self.data = "%sID %s not found" % (table, itemid)

    def _setAuthorLock(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self._lock("author", kwargs['id'], "1")

    def _setAuthorUnlock(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self._lock("author", kwargs['id'], "0")

    def _setAuthorImage(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
        if 'img' not in kwargs:
            self.data = 'Missing parameter: img'
            return
        else:
            self._setimage("author", kwargs['id'], kwargs['img'])

    def _setBookImage(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self.id = kwargs['id']
        if 'img' not in kwargs:
            self.data = 'Missing parameter: img'
            return
        else:
            self._setimage("book", kwargs['id'], kwargs['img'])

    def _setimage(self, table, itemid, img):
        msg = "%s Image [%s] rejected" % (table, img)
        cachedimg = None
        # Cache file image
        if os.path.isfile(img):
            extn = os.path.splitext(img)[1].lower()
            if extn and extn in ['.jpg', '.jpeg', '.png']:
                destfile = os.path.join(bookbagofholding.CACHEDIR, table, itemid + '.jpg')
                try:
                    shutil.copy(img, destfile)
                    setperm(destfile)
                    # Use forward slashes for web-safe path
                    cachedimg = 'cache/%s/%s.jpg' % (table, itemid)
                    msg = ''
                except Exception as why:
                    msg += " Failed to copy file: %s %s" % (type(why).__name__, str(why))
            else:
                msg += " invalid extension"

        if img.startswith('http'):
            # cache image from url
            extn = os.path.splitext(img)[1].lower()
            if extn and extn in ['.jpg', '.jpeg', '.png']:
                cachedimg, success, _ = cache_img(table, itemid, img)
                if success:
                    msg = ''
                else:
                    msg += " Failed to cache file"
            else:
                msg += " invalid extension"
        elif msg:
            msg += " Not found"

        if msg:
            self.data = msg
            return

        myDB = database.DBConnection()
        dbentry = myDB.match('SELECT %sID from %ss WHERE %sID=%s' % (table, table, table, itemid))
        if dbentry:
            myDB.action('UPDATE %ss SET %sImg="%s" WHERE %sID=%s' %
                        (table, table, cachedimg, table, itemid))
        else:
            self.data = "%sID %s not found" % (table, itemid)

    def _setBookLock(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self._lock("book", kwargs['id'], "1")

    def _setBookUnlock(self, **kwargs):
        if 'id' not in kwargs:
            self.data = 'Missing parameter: id'
            return
        else:
            self._lock("book", kwargs['id'], "0")

    @staticmethod
    def _restartJobs():
        restartJobs(start='Restart')

    @staticmethod
    def _checkRunningJobs():
        checkRunningJobs()

    def _showJobs(self):
        self.data = showJobs()

    def _showStats(self):
        self.data = showStats()

    def _importAlternate(self, **kwargs):
        if 'dir' in kwargs:
            usedir = kwargs['dir']
        else:
            usedir = bookbagofholding.CONFIG['ALTERNATE_DIR']
        if 'wait' in kwargs:
            self.data = processAlternate(usedir)
        else:
            threading.Thread(target=processAlternate, name='API-IMPORTALT', args=[usedir]).start()

    def _includeAlternate(self, **kwargs):
        if 'dir' in kwargs:
            startdir = kwargs['dir']
        else:
            startdir = bookbagofholding.CONFIG['ALTERNATE_DIR']
        if 'wait' in kwargs:
            self.data = LibraryScan(startdir, 'eBook', None, False)
        else:
            threading.Thread(target=LibraryScan, name='API-INCLUDEALT',
                             args=[startdir, 'eBook', None, False]).start()

    def _importCSVwishlist(self, **kwargs):
        if 'dir' in kwargs:
            usedir = kwargs['dir']
        else:
            usedir = bookbagofholding.CONFIG['ALTERNATE_DIR']
        if 'wait' in kwargs:
            self.data = import_CSV(usedir)
        else:
            threading.Thread(target=import_CSV, name='API-IMPORTCSV', args=[usedir]).start()

    def _exportCSVwishlist(self, **kwargs):
        if 'dir' in kwargs:
            usedir = kwargs['dir']
        else:
            usedir = bookbagofholding.CONFIG['ALTERNATE_DIR']
        if 'wait' in kwargs:
            self.data = export_CSV(usedir)
        else:
            threading.Thread(target=export_CSV, name='API-EXPORTCSV', args=[usedir]).start()
