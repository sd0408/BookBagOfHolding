#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Every setting that the new Settings pages show, and how one section is checked and saved. The handlers that use this
are in web/settings_data.py, and the search providers are in web/search_providers.py.

To add a setting to a page, add it to CONFIG_DEFINITIONS and to a group here. The page needs no change. A password or a
key is never sent to the browser: the page only hears whether there is one. In what the page sends back, an
empty one means that it stays as it is, and None that it goes away.
"""

import contextlib
import os
import re
import threading

import cherrypy

import bookbagofholding
from bookbagofholding import logger, nzbget, qbittorrent, rtorrent, sabnzbd, synology, transmission, utorrent, deluge
from bookbagofholding.common import checkRunningJobs
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import hardcover, sources
from bookbagofholding.metadata_jobs import release
from bookbagofholding.web import pages

_lock = threading.RLock()
_restart = set()  # the labels of what changed, and only works after a restart

STATUSES = [('Wanted', 'Wanted'), ('Skipped', 'Skipped'), ('Have', 'In library'), ('Ignored', 'Ignored')]
FOUND = [('Open', 'In library'), ('Have', 'In library, without its file')]


def F(key, label, hint='', kind='', options=None, low=0, high=None, unit='', scale=1, restart=False, place=''):
    """ One setting. Without a kind, it comes from its type in CONFIG_DEFINITIONS. The others are:
        secret, folder, folders and list, which is a list with commas. scale is for a number that is shown in
        larger units than it is saved in """
    return {'key': key, 'label': label, 'hint': hint, 'kind': kind, 'options': options, 'low': low, 'high': high,
            'unit': unit, 'scale': scale, 'restart': restart, 'place': place}


def G(title, *fields, text='', advanced=False, app='', switches=()):
    """ Fields that belong together. With an app, it is one that Bookbag sends downloads to, and the switches say
        whether it is in use """
    return {'title': title, 'text': text, 'advanced': advanced, 'app': app, 'fields': fields, 'switches': switches}


PORT = {'low': 0, 'high': 65535}
SECTIONS = [
    ('general', 'General', '', [
        G('Address',
          F('HTTP_HOST', 'Host', '0.0.0.0 lets other devices connect.', restart=True),
          F('HTTP_PORT', 'Port', restart=True, low=21, high=65535),
          F('HTTP_ROOT', 'Path', 'For use behind a web proxy, such as /bookbag.', restart=True),
          F('HTTP_PROXY', 'Bookbag is behind a web proxy', 'Bookbag then trusts the address that the proxy sends.', restart=True),
          F('HTTPS_ENABLED', 'Use HTTPS', 'Needs a certificate and a key.', restart=True),
          F('HTTPS_CERT', 'Certificate file', restart=True),
          F('HTTPS_KEY', 'Key file', restart=True)),
        G('Look',
          F('AUDIO_TAB', 'Use audiobooks', 'Without this, Bookbag only shows eBooks.'),
          F('SORT_SURNAME', 'Sort authors by last name'),
          F('SORT_DEFINITE', 'Ignore "The" and "A" when sorting titles')),
        G('Network',
          F('PROXY_HOST', 'Proxy address', 'For the requests that Bookbag makes, such as http://proxy:3128.'),
          F('PROXY_TYPE', 'Use the proxy for', options=[('', 'Nothing'), ('http', 'HTTP'), ('https', 'HTTPS'),
                                                        ('http, https', 'HTTP and HTTPS')])),
        G('Log files',
          F('LOGDIR', 'Folder', kind='folder', restart=True),
          F('LOGFILES', 'Files to keep', restart=True, high=100),
          F('LOGSIZE', 'Largest size', unit='KB', scale=1024, low=10, restart=True),
          F('LOGLIMIT', 'Messages on the Logs page', low=50, high=20000),
          F('LOGLEVEL', 'Level', '1 is normal, 2 adds details, and higher numbers add more for developers.')),
        G('Storage and startup',
          F('CACHE_AGE', 'Keep answers of the book sources for', 'Bookbag also updates every author once in this time.', unit='days'),
          F('LAUNCH_BROWSER', 'Open a browser when Bookbag starts'), advanced=True),
        G('Only for the old pages',
          F('AUTHOR_IMG', 'Show portraits of authors'), F('BOOK_IMG', 'Show covers'),
          F('TOGGLES', 'Show buttons to hide columns'),
          F('MAX_WALL', 'Covers on the cover wall', '0 means no limit.'),
          F('DATE_FORMAT', 'Dates', 'Uses $Y, $m, $d, $b and $B.'),
          text='The new pages do not use these.', advanced=True)]),

    ('folders', 'Library folders', 'Where Bookbag finds and puts files.', [
        G('Folders',
          F('EBOOK_DIR', 'eBooks', kind='folder'), F('AUDIO_DIR', 'Audiobooks', kind='folder'),
          F('DOWNLOAD_DIR', 'Finished downloads', 'Several folders are allowed, with commas between them.', 'folders'),
          F('ALTERNATE_DIR', 'Other import and export folder', 'Used for CSV files and for books from elsewhere.', 'folder')),
        G('Scanning',
          F('FULL_SCAN', 'Full scan', 'Books whose file is gone are marked as missing.'),
          F('ADD_AUTHOR', 'Add new authors that a scan finds'),
          F('IMP_SINGLEBOOK', 'Import one book from each folder'),
          F('IMP_RENAME', 'Rename books that are already in the library', 'Uses the names from File names.'),
          F('NOTFOUND_STATUS', 'A book whose file is gone becomes', options=STATUSES),
          F('FOUND_STATUS', 'A book whose file is found becomes', options=FOUND)),
        G('CSV files', F('DELETE_CSV', 'Delete a CSV file after its import'), advanced=True)]),

    ('sources', 'Book sources', 'Bookbag asks these in order, until one has a good answer.', [
        G('Order', F('SOURCE_ORDER', 'Sources to use', kind='sources')),
        G('Hardcover', F('HC_TOKEN', 'Token', 'It gives access to your Hardcover account.', 'secret'), app='hardcover'),
        G('Open Library', F('OL_CONTACT', 'Contact address', 'Open Library allows more requests with an email or web address.'),
          app='openlibrary'),
        G('Google Books', F('GB_API', 'API key', kind='secret'),
          F('GB_LIMIT', 'Requests a day', '0 if you do not know it.'),
          F('GB_COUNTRY', 'Country', 'Two letters, such as US. Only needed when Google asks for it.'), app='google'),
        G('Updates and pictures',
          F('SWITCH_SOURCE', 'Update all authors from the first source', 'The library update switches this on.'),
          F('IMP_GOOGLEIMAGE', 'Look for missing covers with a Google image search'),
          F('LT_DEVKEY', 'LibraryThing key', 'Only used to find covers.', 'secret'))]),

    ('providers', 'Search providers', 'Where Bookbag looks for releases.', [
        G('Torrents and Usenet',
          F('NUMBEROFSEEDERS', 'Fewest seeders of a torrent'),
          F('PREFER_MAGNET', 'Prefer magnet links to torrent files'),
          F('USENET_RETENTION', 'Oldest Usenet release', '0 means no limit.', unit='days'),
          F('MAX_PAGES', 'Most result pages to read', '0 means no limit.'))]),

    ('apps', 'Download apps', 'Bookbag sends what it finds to these apps.', [
        G('SABnzbd', F('SAB_HOST', 'Host'), F('SAB_PORT', 'Port', **PORT), F('SAB_API', 'API key', kind='secret'),
          F('SAB_CAT', 'Category'), F('SAB_USER', 'User name', place='more'), F('SAB_PASS', 'Password', kind='secret', place='more'),
          F('SAB_SUBDIR', 'Path', 'Such as sabnzbd, when its address ends with that.', place='more'),
          text='Usenet', app='sabnzbd', switches=['NZB_DOWNLOADER_SABNZBD']),
        G('NZBGet', F('NZBGET_HOST', 'Host'), F('NZBGET_PORT', 'Port', **PORT), F('NZBGET_USER', 'User name'),
          F('NZBGET_PASS', 'Password', kind='secret'), F('NZBGET_CATEGORY', 'Category'),
          F('NZBGET_PRIORITY', 'Priority', 'From -100 to 100, or 900 to go before everything.', low=-100, high=900, place='more'),
          text='Usenet', app='nzbget', switches=['NZB_DOWNLOADER_NZBGET']),
        G('qBittorrent', F('QBITTORRENT_HOST', 'Host'), F('QBITTORRENT_PORT', 'Port', **PORT), F('QBITTORRENT_USER', 'User name'),
          F('QBITTORRENT_PASS', 'Password', kind='secret'), F('QBITTORRENT_LABEL', 'Category'),
          F('QBITTORRENT_DIR', 'Download folder', 'As the app knows it. Empty uses its own.', place='more'),
          text='Torrents', app='qbittorrent', switches=['TOR_DOWNLOADER_QBITTORRENT']),
        G('Transmission', F('TRANSMISSION_HOST', 'Host'), F('TRANSMISSION_PORT', 'Port', **PORT), F('TRANSMISSION_USER', 'User name'),
          F('TRANSMISSION_PASS', 'Password', kind='secret'), F('TRANSMISSION_BASE', 'Path', place='more'),
          F('TRANSMISSION_DIR', 'Download folder', 'As the app knows it. Empty uses its own.', place='more'),
          text='Torrents', app='transmission', switches=['TOR_DOWNLOADER_TRANSMISSION']),
        G('Deluge', F('DELUGE_HOST', 'Host'), F('DELUGE_PORT', 'Port', 'Of the web interface, or of the daemon.', **PORT),
          F('DELUGE_USER', 'User name', 'Only for the daemon. Leave it empty for the web interface.'),
          F('DELUGE_PASS', 'Password', kind='secret'), F('DELUGE_LABEL', 'Label'), F('DELUGE_BASE', 'Path', place='more'),
          F('DELUGE_CERT', 'Certificate file', 'Only for the web interface.', place='more'),
          F('DELUGE_DIR', 'Download folder', 'As the app knows it. Empty uses its own.', place='more'),
          text='Torrents', app='deluge', switches=['TOR_DOWNLOADER_DELUGE']),
        G('rTorrent', F('RTORRENT_HOST', 'Host', 'With the path, such as localhost/RPC2.'), F('RTORRENT_USER', 'User name'),
          F('RTORRENT_PASS', 'Password', kind='secret'), F('RTORRENT_LABEL', 'Label'),
          F('RTORRENT_DIR', 'Download folder', 'As the app knows it. Empty uses its own.', place='more'),
          text='Torrents', app='rtorrent', switches=['TOR_DOWNLOADER_RTORRENT']),
        G('uTorrent', F('UTORRENT_HOST', 'Host'), F('UTORRENT_PORT', 'Port', **PORT), F('UTORRENT_USER', 'User name'),
          F('UTORRENT_PASS', 'Password', kind='secret'), F('UTORRENT_LABEL', 'Label'),
          text='Torrents', app='utorrent', switches=['TOR_DOWNLOADER_UTORRENT']),
        G('Synology Download Station', F('SYNOLOGY_HOST', 'Host'), F('SYNOLOGY_PORT', 'Port', **PORT), F('SYNOLOGY_USER', 'User name'),
          F('SYNOLOGY_PASS', 'Password', kind='secret'), F('SYNOLOGY_DIR', 'Download folder'),
          F('NZB_DOWNLOADER_SYNOLOGY', 'Use it for Usenet'), F('TOR_DOWNLOADER_SYNOLOGY', 'Use it for torrents'),
          text='Usenet and torrents', app='synology', switches=['USE_SYNOLOGY']),
        G('Watched folder for Usenet', F('NZB_BLACKHOLEDIR', 'Folder', 'Bookbag saves NZB files here for another app.', 'folder'),
          text='Usenet', app='nzbfolder', switches=['NZB_DOWNLOADER_BLACKHOLE']),
        G('Watched folder for torrents', F('TORRENT_DIR', 'Folder', 'Bookbag saves torrent files here for another app.', 'folder'),
          F('TOR_CONVERT_MAGNET', 'Turn magnet links into torrent files'),
          text='Torrents', app='torrentfolder', switches=['TOR_DOWNLOADER_BLACKHOLE']),
        G('After a download',
          F('KEEP_SEEDING', 'Keep sharing a torrent after its import'),
          F('SEED_WAIT', 'Do not delete a torrent that is still sharing'),
          F('TASK_AGE', 'Give up on a download after', '0 means never.', unit='hours'))]),

    ('filters', 'Filters and quality', 'Which releases Bookbag accepts.', [
        G('Match',
          F('DLOAD_RATIO', 'Lowest score to download', 'Out of 100.', high=100),
          F('MATCH_RATIO', 'Lowest score for a match', 'Out of 100. For files, lists and searches.', high=100)),
        G('File types',
          F('EBOOK_TYPE', 'eBooks', 'Bookbag prefers the first one.', 'list'),
          F('AUDIOBOOK_TYPE', 'Audiobooks', kind='list'),
          F('BANNED_EXT', 'Never accept', 'A download with one of these is refused.', 'list')),
        G('Words to refuse', F('REJECT_WORDS', 'eBooks', kind='list'), F('REJECT_AUDIO', 'Audiobooks', kind='list')),
        G('Size',
          F('REJECT_MINSIZE', 'Smallest eBook', unit='MB'), F('REJECT_MAXSIZE', 'Largest eBook', unit='MB'),
          F('REJECT_MINAUDIO', 'Smallest audiobook', unit='MB'), F('REJECT_MAXAUDIO', 'Largest audiobook', unit='MB'),
          text='0 means no limit.'),
        G('After a download',
          F('BLACKLIST_FAILED', 'Block a release that failed'),
          F('BLACKLIST_PROCESSED', 'Block a release that worked', 'Bookbag then never gets the same one twice.'),
          F('DELAYSEARCH', 'Wait longer after each search that finds nothing'))]),

    ('new', 'New books and authors', 'What happens when Bookbag learns about a book.', [
        G('Books by a new author',
          F('NEWAUTHOR_AUDIO', 'Audiobooks become', options=STATUSES), F('NEWAUTHOR_STATUS', 'eBooks become', options=STATUSES)),
        G('New books by an author you follow',
          F('NEWAUDIO_STATUS', 'Audiobooks become', options=STATUSES), F('NEWBOOK_STATUS', 'eBooks become', options=STATUSES),
          text='You can choose something else for one author, on the page of that author.'),
        G('When you ask for a book',
          F('IMP_AUTOSEARCH', 'Search for it at once', 'Otherwise the next scheduled search looks for it.'),
          F('NEWAUTHOR_BOOKS', 'Also add the other books by that author')),
        G('Leave out',
          F('IMP_PREFLANG', 'Languages to keep', 'Codes such as eng and en. Empty keeps every language.', 'list'),
          F('NO_FUTURE', 'Books that are not released yet'), F('NO_PUBDATE', 'Books without a release date'),
          F('NO_ISBN', 'Books without an ISBN'), F('NO_SETS', 'Parts and box sets'),
          F('IMP_IGNORE', 'Show what was left out, marked as Ignored'),
          F('NO_LANG', 'Also show books in other languages, marked as Ignored'))]),

    ('schedules', 'Schedules', 'What Bookbag does by itself.', [
        G('How often',
          F('SEARCH_BOOKINTERVAL', 'Look for newly wanted books every', unit='minutes'),
          F('SEARCHRSS_INTERVAL', 'Read RSS feeds every', unit='minutes'),
          F('WISHLIST_INTERVAL', 'Read wish lists every', unit='hours'),
          F('SCAN_INTERVAL', 'Import finished downloads every', unit='minutes'), text='0 switches a task off.')]),

    ('names', 'File names', 'How Bookbag names folders and files.', [
        G('Names', F('EBOOK_DEST_FOLDER', 'Folder'), F('EBOOK_DEST_FILE', 'eBook file'), F('AUDIOBOOK_DEST_FILE', 'Audiobook file')),
        G('Import',
          F('DESTINATION_COPY', 'Keep the original download', 'Needed to go on sharing a torrent.'),
          F('ONE_FORMAT', 'Keep only one eBook type', 'The first one in Filters and quality that a download has.'))]),

    ('calibre', 'Calibre', 'Adds your eBooks to a Calibre library.', [
        G('Program and library',
          F('IMP_CALIBREDB', 'Calibre program', 'Such as /usr/bin/calibredb. Empty means that Bookbag does not use Calibre.'),
          F('CALIBRE_LIBRARY', 'Calibre library', 'Empty uses the eBook folder.', 'folder')),
        G('Calibre content server',
          F('CALIBRE_USE_SERVER', 'Use a content server'), F('CALIBRE_SERVER', 'Address', 'Such as http://localhost:8080.'),
          F('CALIBRE_USER', 'User name'), F('CALIBRE_PASS', 'Password', kind='secret')),
        G('What to add',
          F('OPF_TAGS', 'Tags from the download'), F('WISHLIST_TAGS', 'The name of the wish list, as a tag')),
        G('Folder that Calibre watches',
          F('IMP_AUTOADD', 'Folder', 'Only for a Calibre that adds the books in it by itself.', 'folder'),
          F('IMP_AUTOADD_COPY', 'Keep a copy in the library folder'),
          F('IMP_AUTOADD_BOOKONLY', 'Only the eBook, without the details file and the cover'), advanced=True)]),

    ('access', 'Sign-in and access', 'Who can reach Bookbag, and how.', [
        G('Signing in',
          F('AUTH_METHOD', 'People sign in with', options=[
              ('Forms', 'A Bookbag account'), ('Basic', 'One password for everyone, in the browser prompt'),
              ('External', 'Another sign-in service'), ('None', 'Nothing, everyone is an admin')]),
          F('AUTH_HEADER', 'Header from the sign-in service', 'Only used with another sign-in service.'),
          F('ADMIN_EMAIL', 'Contact email', 'Shown to people who can not sign in.'),
          F('ASK_ACCOUNT', 'People can ask for an account', 'An admin sees the question on the Users page.')),
        G('Browser prompt',
          F('HTTP_USER', 'User name', restart=True), F('HTTP_PASS', 'Password', kind='secret', restart=True),
          text='While there is a password here, the browser asks for it before every other way of signing in.', advanced=True),
        G('E-reader apps',
          F('OPDS_ENABLED', 'Offer a catalog to e-reader apps', 'Its address is opds.'),
          F('OPDS_METAINFO', 'Include the book details'),
          F('OPDS_PAGE', 'Books on a page', low=0, high=1000),
          F('OPDS_AUTHENTICATION', 'Use one name and password for the catalog',
            'Otherwise people use their Bookbag user name and password.', restart=True),
          F('OPDS_USERNAME', 'User name', restart=True), F('OPDS_PASSWORD', 'Password', kind='secret', restart=True)),
        G('Other programs',
          F('API_ENABLED', 'Allow the API'), F('API_KEY', 'API key', kind='key'))]),
]
FIELDS = {field['key']: (section, field) for section, _, _, groups in SECTIONS for group in groups for field in group['fields']}
SWITCHES = {key for _, _, _, groups in SECTIONS for group in groups for key in group['switches']}
ADMINS_ONLY = ('access',)  # someone who may only change settings can't make themselves an admin


# READ #############################################################


def _kind(field):
    if field['kind']:
        return field['kind']
    return 'select' if field['options'] else {'bool': 'switch', 'int': 'number', 'str': 'text'}[
        bookbagofholding.CONFIG_DEFINITIONS[field['key']][0]]


def _show(field):
    kind = _kind(field)
    value = bookbagofholding.CONFIG.get(field['key'])
    shown = {'key': field['key'], 'label': field['label'], 'hint': field['hint'], 'kind': kind, 'unit': field['unit'],
             'more': field['place'] == 'more'}
    if kind in ('secret', 'key'):
        shown.update(value='', saved=bool(value))
    elif kind == 'switch':
        shown['value'] = '1' if value else ''
    elif kind == 'number':
        shown['value'] = str(round(int(value or 0) / field['scale']))
    else:
        shown['value'] = str(value or '')
    if kind == 'select':
        options = list(field['options'])
        if shown['value'] not in [option for option, _ in options]:
            options.append((shown['value'], shown['value'] or 'Not chosen'))
        shown['options'] = [{'value': option, 'label': label} for option, label in options]
    return shown


def visible(user):
    """ The sections that this person may see and change """
    return [section for section in SECTIONS if section[0] not in ADMINS_ONLY or pages.is_admin(user)]


def show(user):
    return {'restart': sorted(_restart), 'sections': [
        {'name': name, 'title': title, 'text': text, 'groups': [
            {'title': group['title'], 'text': group['text'], 'advanced': group['advanced'], 'app': group['app'],
             'switches': [{'key': key, 'value': '1' if bookbagofholding.CONFIG.get(key) else ''} for key in group['switches']],
             'fields': [_show(field) for field in group['fields']]} for group in groups]}
        for name, title, text, groups in visible(user)]}


# CHECK ############################################################


class Wrong(ValueError):
    """ What someone has to change first, as a sentence """


def _number(field, value):
    if not re.fullmatch(r'-?\d{1,9}', value or '0'):
        raise Wrong('%s: Enter a whole number.' % field['label'])
    number = int(value or 0)
    low, high = field['low'], field['high']
    if number < low or (high is not None and number > high):
        raise Wrong('%s: Enter a number %s.' % (
            field['label'], 'of %s or more' % low if high is None else 'from %s to %s' % (low, high)))
    return number * field['scale']


def _clean(key, value):
    """ The value as it belongs in CONFIG """
    if key in SWITCHES:
        return 1 if value else 0
    field = FIELDS[key][1]
    kind = _kind(field)
    if value is not None and not isinstance(value, str):
        raise Wrong('%s: This is not a text.' % field['label'])
    value = (value or '').strip()
    if kind == 'switch':
        return 1 if value else 0
    if kind == 'number':
        return _number(field, value)
    if any(ord(char) < 32 for char in value):
        raise Wrong('%s: This has to fit on one line.' % field['label'])  # a new line would add settings to the file
    if kind == 'select' and value not in [option for option, _ in field['options']] and \
            value != bookbagofholding.CONFIG.get(key):
        raise Wrong('%s: There is no such choice.' % field['label'])
    if kind in ('list', 'folders'):
        value = ', '.join(part.strip() for part in value.split(',') if part.strip())
        if key in ('EBOOK_TYPE', 'AUDIOBOOK_TYPE', 'BANNED_EXT'):
            value = ', '.join(part.lstrip('.') for part in value.lower().split(', '))
        elif key in ('REJECT_WORDS', 'REJECT_AUDIO'):
            value = value.lower()
    if key == 'SOURCE_ORDER':
        names = [part.strip() for part in value.split(',') if sources.source_named(part.strip())]
        if not names:
            raise Wrong('Use at least one book source.')
        value = ', '.join(dict.fromkeys(names))
    if key == 'HC_TOKEN' and value:
        value = hardcover.clean_token(value)
        if not value:
            raise Wrong('This is not a Hardcover token. Copy all of it, without spaces.')
    if key == 'HTTP_ROOT':
        value = '/' + value.strip('/') if value.strip('/') else ''
        if not re.fullmatch(r'[\w./~-]*', value):
            raise Wrong('Path: Use only letters, numbers and slashes.')
    if key == 'DELUGE_LABEL':
        value = value.lower()  # like Deluge does
    if key == 'GB_COUNTRY':
        value = value.upper()
        if value and not re.fullmatch('[A-Z]{2}', value):
            raise Wrong('Country: Use the two letters of a country, such as US.')
    return value


def _changed(section, values):
    """ What is different from the settings we use now, as {key: value for CONFIG}. Raises Wrong """
    found = {}
    names = {key for name, _, _, groups in SECTIONS if name == section for group in groups
             for key in [*group['switches'], *(field['key'] for field in group['fields'])]}
    if not isinstance(values, dict) or not set(values) <= names:
        raise Wrong('There is no such setting.')
    for key, value in values.items():
        kind = '' if key in SWITCHES else _kind(FIELDS[key][1])
        if kind == 'key':
            raise Wrong('Make a new API key instead.')
        if kind == 'secret' and value == '':
            continue  # the page doesn't know it, and nobody typed a new one
        value = _clean(key, value)
        if value != bookbagofholding.CONFIG.get(key):
            found[key] = value
    return found


def _check_together(found):
    """ Some settings only make sense with others. Raises Wrong """
    config = {**bookbagofholding.CONFIG, **found}

    if config['HTTPS_ENABLED'] and any(key.startswith('HTTPS_') for key in found):
        for key, name in (('HTTPS_CERT', 'certificate'), ('HTTPS_KEY', 'key')):
            if not os.path.isfile(config[key] or ''):
                raise Wrong('Bookbag can not find the %s file for HTTPS.' % name)
    for low, high, name in (('REJECT_MINSIZE', 'REJECT_MAXSIZE', 'eBook'), ('REJECT_MINAUDIO', 'REJECT_MAXAUDIO', 'audiobook')):
        if (low in found or high in found) and config[high] and config[low] > config[high]:
            raise Wrong('The smallest %s is larger than the largest one.' % name)
    if found.keys() & {'EBOOK_DEST_FOLDER', 'EBOOK_DEST_FILE', 'AUDIOBOOK_DEST_FILE'}:
        if '$Title' not in config['EBOOK_DEST_FILE']:
            raise Wrong('eBook file: The name needs the title, or books replace each other.')
        if '$Title' not in config['AUDIOBOOK_DEST_FILE'] or '$Part' not in config['AUDIOBOOK_DEST_FILE']:
            raise Wrong('Audiobook file: The name needs the title and the part, or files replace each other.')
        if not config['EBOOK_DEST_FOLDER']:
            raise Wrong('Folder: Enter a name.')
    if 'EBOOK_TYPE' in found and not found['EBOOK_TYPE'] or 'AUDIOBOOK_TYPE' in found and not found['AUDIOBOOK_TYPE']:
        raise Wrong('File types: Enter at least one type.')
    if config['OPDS_AUTHENTICATION'] and any(key.startswith('OPDS_') for key in found) and \
            not (config['OPDS_USERNAME'] and config['OPDS_PASSWORD']):
        raise Wrong('Enter a user name and a password for the catalog.')
    if found.keys() & {'AUTH_METHOD', 'AUTH_HEADER', 'HTTP_USER', 'HTTP_PASS'}:
        _check_sign_in(config)


def _check_sign_in(config):
    """ Nobody could undo a mistake here, because it would lock everyone out """
    method = config['AUTH_METHOD']
    if method == 'Basic' or config['HTTP_PASS']:
        if not config['HTTP_USER'] or not config['HTTP_PASS']:
            raise Wrong('Enter a user name and a password for the browser prompt first.')
        if ':' in config['HTTP_USER']:
            raise Wrong('Browser prompt: The user name can not have a colon.')
    if method == 'Forms' and not DBConnection().match("SELECT UserID FROM users WHERE Role='admin' OR Perms=65535"):
        raise Wrong('Add a user who is an admin first, or nobody can change settings any more.')
    if method == 'External':
        header = config['AUTH_HEADER']
        name = cherrypy.request.headers.get(header, '') if header else ''
        user = DBConnection().match('SELECT Role, Perms FROM users WHERE UserName=?', (name,)) if name else None
        if not name:
            raise Wrong('Your sign-in service did not send the header %s with this request. Open Bookbag through that '
                        'service, and try again.' % (header or 'you chose'))
        if not user or not pages.is_admin(user):
            raise Wrong('Your sign-in service calls you %s. Add an admin with that user name first, or nobody can '
                        'change settings any more.' % name)


# SAVE #############################################################


def save(user, section, values):
    """ Changes only the settings in values. Raises Wrong, and then nothing has changed """
    if section not in [name for name, _, _, _ in visible(user)]:
        raise Wrong('There is no such section.')
    with _lock:
        found = _changed(section, values)
        _check_together(found)
        if not found:
            return
        if 'HC_TOKEN' in found:
            hardcover.set_token(found['HC_TOKEN'])  # also remembers when it expires
        bookbagofholding.CONFIG.update(found)
        write()
        _restart.update(FIELDS[key][1]['label'] for key in found if key in FIELDS and FIELDS[key][1]['restart'])
        # never what they are, because some are passwords
        logger.info('%s changed these settings: %s' % (user['UserName'], ', '.join(sorted(found))))


def write():
    """ What has to happen after every change """
    bookbagofholding.config_write()
    release()  # the lookups that were waiting for one of these settings
    checkRunningJobs()


# TRY ##############################################################


@contextlib.contextmanager
def trying(section, values):
    """ Uses settings that aren't saved yet, for a test. Other threads see them too, so this has to be short """
    with _lock:
        found = _changed(section, values)
        before = {key: bookbagofholding.CONFIG.get(key) for key in found}
        bookbagofholding.CONFIG.update(found)
        try:
            yield
        finally:
            bookbagofholding.CONFIG.update(before)


def folder_problem(path):
    if not os.path.isdir(path):
        return 'Bookbag can not find this folder.'
    if not os.access(path, os.R_OK | os.X_OK):
        return 'Bookbag may not read this folder.'
    if not os.access(path, os.W_OK):
        return 'Bookbag may not write in this folder.'
    return ''


def check_folders(paths):
    """ {path: what is wrong with it, or empty string} """
    return {path: folder_problem(path) for path in paths}


def _watched(key):
    folder = bookbagofholding.CONFIG[key]
    return folder_problem(folder) or 'Success. Bookbag can write in this folder.' if folder else 'Enter a folder.'


APPS = {'sabnzbd': sabnzbd.checkLink, 'nzbget': nzbget.checkLink, 'qbittorrent': qbittorrent.checkLink,
        'transmission': transmission.checkLink, 'deluge': deluge.check_connection, 'rtorrent': rtorrent.checkLink,
        'utorrent': utorrent.checkLink, 'synology': synology.checkLink,
        'nzbfolder': lambda: _watched('NZB_BLACKHOLEDIR'), 'torrentfolder': lambda: _watched('TORRENT_DIR')}


def test_app(name, values):
    """ Returns (whether Bookbag can use this download app, what it says) """
    if name not in APPS:
        raise Wrong('There is no such app.')
    with trying('apps', values):
        try:
            message = str(APPS[name]())
        except Exception as e:
            logger.debug('Test of %s failed: %s %s' % (name, type(e).__name__, e))
            message = 'The app did not answer.'
    works = 'success' in message.lower() and 'fail' not in message.lower()
    message = ' '.join(message.replace('Check debug log', 'Check the address, the user name and the password.').split())
    return works, message
