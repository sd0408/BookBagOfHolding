#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software':'you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.

import re
import traceback

import bookbagofholding
from bookbagofholding import indexers, logger, database
from bookbagofholding.common import scheduleJob
from bookbagofholding.database import add_to_blacklist
from bookbagofholding.downloadmethods import NZBDownloadMethod, TORDownloadMethod, DirectDownloadMethod
from bookbagofholding.formatter import unaccented_str, replace_all, getList, now, check_int
from bookbagofholding.providers import get_searchterm
from bookbagofholding import fuzz


RELEASE = {'...': '', '.': ' ', ' & ': ' ', ' = ': ' ', '?': '', '$': 's', ' + ': ' ', '"': '',
           ',': ' ', '*': '', '(': '', ')': '', '[': '', ']': '', '#': '', '0': '', '1': '',
           '2': '', '3': '', '4': '', '5': '', '6': '', '7': '', '8': '', '9': '', '\'': '',
           ':': '', '!': '', '-': ' ', '  ': ' '}
NAME = {'...': '', '.': ' ', ' & ': ' ', ' = ': ' ', '?': '', '$': 's', ' + ': ' ', '"': '',
        ',': '', '*': '', ':': '.', ';': '', '\'': ''}


def clean_release(title):
    """ The title of a release in the form that we compare """
    return re.sub(r"\s\s+", " ", unaccented_str(replace_all(title, RELEASE)).strip())


def clean_name(name):
    """ An author or a title of a book in the form that we compare """
    return unaccented_str(replace_all(name, NAME))


def content_problem(author, title, release, size, library):
    """ Why a release doesn't pass the filters for words and size, or an empty string if it does. size is in MB """
    kind = 'AUDIO' if library == 'AudioBook' else 'SIZE'
    words = getList(bookbagofholding.CONFIG['REJECT_AUDIO' if library == 'AudioBook' else 'REJECT_WORDS'], ',')
    for word in words:
        if word in getList(release.lower()) and word not in getList(author.lower()) \
                and word not in getList(title.lower()):
            return 'contains %s' % word
    maxsize = check_int(bookbagofholding.CONFIG['REJECT_MAX' + kind], 0)
    minsize = check_int(bookbagofholding.CONFIG['REJECT_MIN' + kind], 0)
    if maxsize and size > maxsize:
        return 'too large (%sMb)' % size
    if minsize and size < minsize:
        return 'too small (%sMb)' % size
    return ''


def release_score(author, title, release, library, rss=False):
    """ How well a release matches a book, as a percentage. Good file types can bring it above 100 """
    score = (fuzz.token_set_ratio(title, release) + fuzz.token_set_ratio(author, release)) / 2
    # lose a point for each unwanted word in the title so we get the closest match
    # but for RSS ignore anything at the end in square braces [keywords, genres etc]
    wordlist = getList((release.rsplit('[', 1)[0] if rss else release).lower())
    typelist = getList(bookbagofholding.CONFIG['AUDIOBOOK_TYPE' if library == 'AudioBook' else 'EBOOK_TYPE'])
    known = getList(author.lower()) + getList(title.lower()) + typelist
    score -= len([x for x in wordlist if x not in known])
    # prioritise titles that include the ebook types we want
    # add more points for booktypes nearer the left in the list
    # eg if epub, mobi, pdf  add 3 points if epub found, 2 for mobi, 1 for pdf
    typelist = list(reversed(typelist))
    for item in wordlist:
        score += sum(i + 1 for i, x in enumerate(typelist) if x == item)
    return score


def processResultList(resultlist, book, searchtype, source):
    """ Separated this out into two functions
        1. get the "best" match
        2. if over match threshold, send it to downloader
        This lets us try several searchtypes and stop at the first successful one
        and we can combine results from tor/nzb searches in one task
        Return 0 if not found, 1 if already snatched, 2 if we found it
    """
    match = findBestResult(resultlist, book, searchtype, source)
    if match:
        score = match[0]
        # resultTitle = match[1]
        # newValueDict = match[2]
        # controlValueDict = match[3]
        # dlpriority = match[4]

        if score < int(bookbagofholding.CONFIG['MATCH_RATIO']):
            return 0
        return downloadResult(match, book)
    return 0


def findBestResult(resultlist, book, searchtype, source):
    """ resultlist: collated results from search providers
        book:       the book we want to find
        searchtype: book, magazine, shortbook, audiobook etc.
        source:     nzb, tor, rss, direct
        return:     highest scoring match, or None if no match
    """
    # noinspection PyBroadException
    try:
        myDB = database.DBConnection()
        if source == 'rss':
            author, title = get_searchterm(book, searchtype)
        else:
            author, title = clean_name(book['authorName']), clean_name(book['bookName'])

        auxinfo = 'AudioBook' if book['library'] == 'AudioBook' else 'eBook'

        if source == 'nzb':
            prefix = 'nzb'
        else:  # rss and libgen return same names as torrents
            prefix = 'tor_'

        logger.debug('Searching %s %s results for best %s match' % (len(resultlist), source, auxinfo))

        matches = []
        ignored_messages = []
        for res in resultlist:
            resultTitle = clean_release(res[prefix + 'title'])
            Author_match = fuzz.token_set_ratio(author, resultTitle)
            Book_match = fuzz.token_set_ratio(title, resultTitle)
            if bookbagofholding.LOGLEVEL & bookbagofholding.log_fuzz:
                logger.debug("%s author/book Match: %s/%s %s at %s" %
                             (source.upper(), Author_match, Book_match, resultTitle, res[prefix + 'prov']))

            rejected = False

            url = res[prefix + 'url']
            if not url:
                rejected = True
                logger.debug("Rejecting %s, no URL found" % resultTitle)

            if not rejected and bookbagofholding.CONFIG['BLACKLIST_FAILED']:
                # Check for all failure-related reasons (Failed, TypeMismatch, UnsupportedFileType)
                blacklisted = myDB.match(
                    'SELECT * from blacklist WHERE NZBurl=? and Reason IN ("Failed", "TypeMismatch", "UnsupportedFileType")',
                    (url,))
                if blacklisted:
                    logger.debug("Rejecting %s, url blacklisted (%s) at %s" %
                                 (resultTitle, blacklisted['Reason'], blacklisted['NZBprov']))
                    rejected = True
                if not rejected:
                    blacklisted = myDB.match(
                        'SELECT * from blacklist WHERE NZBprov=? and NZBtitle=? and Reason IN ("Failed", "TypeMismatch", "UnsupportedFileType")',
                        (res[prefix + 'prov'], resultTitle))
                    if blacklisted:
                        logger.debug("Rejecting %s, title blacklisted (%s) at %s" %
                                     (resultTitle, blacklisted['Reason'], blacklisted['NZBprov']))
                        rejected = True

            if not rejected and bookbagofholding.CONFIG['BLACKLIST_PROCESSED']:
                blacklisted = myDB.match('SELECT * from blacklist WHERE NZBurl=?', (url,))
                if blacklisted:
                    logger.debug("Rejecting %s, url blacklisted (%s) at %s" %
                                 (resultTitle, blacklisted['Reason'], blacklisted['NZBprov']))
                    rejected = True
                if not rejected:
                    blacklisted = myDB.match('SELECT * from blacklist WHERE NZBprov=? and NZBtitle=?',
                                             (res[prefix + 'prov'], resultTitle))
                    if blacklisted:
                        logger.debug("Rejecting %s, title blacklisted (%s) at %s" %
                                     (resultTitle, blacklisted['Reason'], blacklisted['NZBprov']))
                        rejected = True

            # Check for per-book user blacklisting (interactive search feature)
            # Also filter by library type (AuxInfo) so ebook blocks don't affect audiobook searches
            if not rejected:
                bookid_to_check = book.get('bookid', '')
                if bookid_to_check:
                    blacklisted = myDB.match(
                        'SELECT * from blacklist WHERE NZBurl=? and BookID=? and AuxInfo=? and Reason="UserBlacklisted"',
                        (url, bookid_to_check, auxinfo))
                    if blacklisted:
                        logger.debug("Rejecting %s, url blacklisted for this %s by user" % (resultTitle, auxinfo))
                        rejected = True
                    if not rejected:
                        blacklisted = myDB.match(
                            'SELECT * from blacklist WHERE NZBprov=? and NZBtitle=? and BookID=? and AuxInfo=? and Reason="UserBlacklisted"',
                            (res[prefix + 'prov'], resultTitle, bookid_to_check, auxinfo))
                        if blacklisted:
                            logger.debug("Rejecting %s, title blacklisted for this %s by user" % (resultTitle, auxinfo))
                            rejected = True

            if not rejected and source == 'rss':
                if searchtype in ['book', 'shortbook'] and 'E' not in res['types']:
                    rejected = True
                    ignore_msg = "Ignoring %s for eBook" % res[prefix + 'prov']
                    if ignore_msg not in ignored_messages:
                        ignored_messages.append(ignore_msg)
                        logger.debug(ignore_msg)
                if 'audio' in searchtype and 'A' not in res['types']:
                    rejected = True
                    ignore_msg = "Ignoring %s for AudioBook" % res[prefix + 'prov']
                    if ignore_msg not in ignored_messages:
                        ignored_messages.append(ignore_msg)
                        logger.debug(ignore_msg)
                if 'mag' in searchtype and 'M' not in res['types']:
                    rejected = True
                    ignore_msg = "Ignoring %s for Magazine" % res[prefix + 'prov']
                    if ignore_msg not in ignored_messages:
                        ignored_messages.append(ignore_msg)
                        logger.debug(ignore_msg)

            if not rejected and not url.startswith('http') and not url.startswith('magnet'):
                rejected = True
                logger.debug("Rejecting %s, invalid URL [%s]" % (resultTitle, url))

            size_temp = check_int(res[prefix + 'size'], 1000)  # Need to cater for when this is NONE (Issue 35)
            size = round(float(size_temp) / 1048576, 2)
            if not rejected:
                problem = content_problem(author, title, resultTitle, size, auxinfo)
                if problem:
                    rejected = True
                    logger.debug("Rejecting %s, %s" % (resultTitle, problem))

            if not rejected:
                bookid = book['bookid']
                # newTitle = (author + ' - ' + title + ' LL.(' + book['bookid'] + ')').strip()
                # newTitle = resultTitle + ' LL.(' + book['bookid'] + ')'

                if source == 'nzb':
                    mode = res['nzbmode']  # nzb, torznab
                else:
                    mode = res['tor_type']  # torrent, magnet, nzb(from rss), direct

                controlValueDict = {"NZBurl": url}
                newValueDict = {
                    "NZBprov": res[prefix + 'prov'],
                    "BookID": bookid,
                    "NZBdate": now(),  # when we asked for it
                    "NZBsize": size,
                    "NZBtitle": resultTitle,
                    "NZBmode": mode,
                    "AuxInfo": auxinfo,
                    "Status": "Matched"
                }

                score = release_score(author, title, resultTitle, auxinfo, rss=source == 'rss')

                matches.append([score, newValueDict, controlValueDict, res['priority']])

        if matches:
            highest = max(matches, key=lambda s: (s[0], s[3]))
            score = highest[0]
            newValueDict = highest[1]
            # controlValueDict = highest[2]
            dlpriority = highest[3]

            if score < int(bookbagofholding.CONFIG['MATCH_RATIO']):
                logger.info('Nearest match (%s%%): %s using %s search for %s %s' %
                            (score, newValueDict['NZBtitle'], searchtype, book['authorName'], book['bookName']))
            else:
                logger.info('Best match (%s%%): %s using %s search, %s priority %s' %
                            (score, newValueDict['NZBtitle'], searchtype, newValueDict['NZBprov'], dlpriority))
            return highest
        else:
            logger.debug("No %s found for [%s] using searchtype %s" % (source, book["searchterm"], searchtype))
        return None
    except Exception:
        logger.error('Unhandled exception in findBestResult: %s' % traceback.format_exc())


def downloadResult(match, book):
    """ match:  best result from search providers
        book:   book we are downloading (needed for reporting author name)
        return: 0 if failed to snatch
                1 if already snatched
                2 if we snatched it
    """
    # noinspection PyBroadException
    try:
        myDB = database.DBConnection()

        newValueDict = match[1]
        controlValueDict = match[2]

        # It's possible to get book and wanted tables "Snatched" status out of sync
        # for example if a user marks a book as "Wanted" after a search task snatches it and before postprocessor runs
        # so check status in both tables here
        snatched = myDB.match('SELECT BookID from wanted WHERE BookID=? and AuxInfo=? and Status="Snatched"',
                              (newValueDict["BookID"], newValueDict["AuxInfo"]))
        if snatched:
            logger.debug('%s %s %s already marked snatched in wanted table' %
                         (newValueDict["AuxInfo"], book['authorName'], book['bookName']))
            return 1  # someone else already found it

        if newValueDict["AuxInfo"] == 'eBook':
            snatched = myDB.match('SELECT BookID from books WHERE BookID=? and Status="Snatched"',
                                  (newValueDict["BookID"],))
        else:
            snatched = myDB.match('SELECT BookID from books WHERE BookID=? and AudioStatus="Snatched"',
                                  (newValueDict["BookID"],))
        if snatched:
            logger.debug('%s %s %s already marked snatched in book table' %
                         (newValueDict["AuxInfo"], book['authorName'], book['bookName']))
            return 1  # someone else already found it

        myDB.upsert("wanted", newValueDict, controlValueDict)
        if newValueDict['NZBmode'] == 'direct':
            snatch, res = DirectDownloadMethod(newValueDict["BookID"], newValueDict["NZBtitle"],
                                               controlValueDict["NZBurl"], newValueDict["AuxInfo"])
        elif newValueDict['NZBmode'] in ["torznab", "torrent", "magnet"]:
            indexers.record_download(newValueDict["NZBprov"])
            snatch, res = TORDownloadMethod(newValueDict["BookID"], newValueDict["NZBtitle"],
                                            controlValueDict["NZBurl"], newValueDict["AuxInfo"])
        elif newValueDict['NZBmode'] == 'nzb':
            indexers.record_download(newValueDict["NZBprov"])
            snatch, res = NZBDownloadMethod(newValueDict["BookID"], newValueDict["NZBtitle"],
                                            controlValueDict["NZBurl"], newValueDict["AuxInfo"])
        else:
            res = 'Unhandled NZBmode [%s] for %s' % (newValueDict['NZBmode'], controlValueDict["NZBurl"])
            logger.error(res)
            snatch = 0

        if snatch:
            logger.info('Downloading %s %s from %s' %
                        (newValueDict["AuxInfo"], newValueDict["NZBtitle"], newValueDict["NZBprov"]))
            # at this point we could add NZBprov to the blocklist with a short timeout, a second or two?
            # This would implement a round-robin search system. Blocklist with an incremental counter.
            # If number of active providers == number blocklisted, so no unblocked providers are left,
            # either sleep for a while, or unblock the one with the lowest counter.
            scheduleJob(action='Start', target='PostProcessor')
            return 2  # we found it
        else:
            myDB.action('UPDATE wanted SET status="Failed",DLResult=? WHERE NZBurl=?',
                        (res, controlValueDict["NZBurl"]))
            # Add to blacklist if BLACKLIST_FAILED is enabled
            if bookbagofholding.CONFIG['BLACKLIST_FAILED']:
                add_to_blacklist(controlValueDict["NZBurl"], newValueDict["NZBtitle"],
                                 newValueDict["NZBprov"], newValueDict.get("BookID"),
                                 newValueDict.get("AuxInfo"), 'Failed')
        return 0
    except Exception:
        logger.error('Unhandled exception in downloadResult: %s' % traceback.format_exc())
        return 0
