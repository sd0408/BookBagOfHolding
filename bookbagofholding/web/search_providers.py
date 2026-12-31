#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
The search providers of the new Settings pages: lists, tests, saves and removes them. The handlers that use this are in
web/settings_data.py, and providers.py asks them for releases.

Newznab, Torznab and RSS providers have a list each in bookbagofholding, where an empty one at the end is the place for
the next. The others are sites that Bookbag knows, with their settings in CONFIG.
"""

import re
import time

import bookbagofholding
from bookbagofholding import logger, providers
from bookbagofholding.formatter import check_int, today
from bookbagofholding.web import settings
from bookbagofholding.web.settings import Wrong

SITES = {'KAT': 'KickAss Torrents', 'LIME': 'LimeTorrents', 'TDL': 'TorrentDownloads', 'TPB': 'The Pirate Bay',
         'WWT': 'WorldWideTorrents', 'ZOO': 'Zooqle', 'GEN': 'LibGen', 'GEN2': 'LibGen, second address'}
DIRECT = ('GEN', 'GEN2')
KINDS = {'audiobook': 'A', 'ebook': 'E'}
# what an admin can change about a Newznab or Torznab provider besides the usual, with the name that the page uses
ADVANCED = {'generalSearch': 'GENERALSEARCH', 'bookSearch': 'BOOKSEARCH', 'audioSearch': 'AUDIOSEARCH',
            'bookCategories': 'BOOKCAT', 'audioCategories': 'AUDIOCAT', 'extended': 'EXTENDED'}


def _lists():
    return {'newznab': bookbagofholding.NEWZNAB_PROV, 'torznab': bookbagofholding.TORZNAB_PROV,
            'rss': bookbagofholding.RSS_PROV}


def _pause(name):
    now = time.time()
    return next(({'until': int(entry['resume']), 'reason': entry['reason']} for entry in bookbagofholding.PROVIDER_BLOCKLIST
                 if entry['name'] == name and entry['resume'] > now), None)


def _row(id, type, provider, pause_name):
    counted = type in ('newznab', 'torznab')
    return {
        'id': id, 'type': type, 'name': provider['DISPNAME'] or provider['NAME'], 'host': provider['HOST'],
        'enabled': bool(provider['ENABLED']), 'kinds': [kind for kind, letter in KINDS.items() if letter in provider['DLTYPES']],
        'order': check_int(provider['DLPRIORITY'], 0), 'pause': _pause(pause_name), 'saved': bool(provider.get('API')),
        'limit': check_int(provider['APILIMIT'], 0) if counted else 0,
        # Bookbag only counts the searches when there is a limit
        'used': check_int(provider['APICOUNT'], 0) if counted and check_int(provider['APILIMIT'], 0) and
        bookbagofholding.NABAPICOUNT == today() else 0,
        'path': provider.get('SEARCH', ''), 'manual': bool(provider.get('MANUAL')),
        'advanced': {name: str(provider.get(key) or '') for name, key in ADVANCED.items()} if counted else {}}


def _site(name):
    config = bookbagofholding.CONFIG
    return {'NAME': name, 'DISPNAME': SITES[name], 'HOST': config[name + '_HOST'], 'ENABLED': config[name],
            'DLTYPES': config[name + '_DLTYPES'], 'DLPRIORITY': config[name + '_DLPRIORITY'],
            'SEARCH': config[name + '_SEARCH'] if name in DIRECT else ''}


def show():
    """ The providers that someone added, and the sites that they can add """
    rows = [_row(provider['NAME'], type, provider, provider['HOST'])
            for type, saved in _lists().items() for provider in saved if provider['HOST']]
    sites = [_row(name, 'direct' if name in DIRECT else 'torrent', _site(name), name) for name in SITES]
    return {'providers': rows + [site for site in sites if site['enabled']],
            'sites': [site for site in sites if not site['enabled']]}


def _find(id, was):
    """ (type, provider) of a saved one. was is its address when the page loaded, because the names move up when
        another one is removed, for example by Prowlarr """
    for type, saved in _lists().items():
        for provider in saved:
            if id and provider['NAME'] == id and provider['HOST'] and provider['HOST'] == was:
                return type, provider
    raise Wrong('This provider has changed since the page loaded. Load the page again.')


def _address(values):
    host = str(values.get('host') or '').strip()
    if not host or re.search(r'\s', host):
        raise Wrong('Enter the address of this provider, without spaces.')
    return host


def _number(values, name, label):
    text = str(values.get(name) or '0').strip()
    if not re.fullmatch(r'\d{1,6}', text):
        raise Wrong('%s: Enter a whole number.' % label)
    return int(text)


def _letters(values, before):
    """ The kinds of books it is for. Keeps the letter for magazines, which only the old page can change """
    chosen = [letter for kind, letter in KINDS.items() if kind in (values.get('kinds') or [])]
    if not chosen:
        raise Wrong('Choose what this provider is for.')
    return ','.join(sorted(chosen + (['M'] if 'M' in before else [])))


def _filled(type, provider, values):
    """ A copy of a Newznab, Torznab or RSS provider with what someone typed """
    host = _address(values)
    if any(other is not provider and other['HOST'].lower().rstrip('/') == host.lower().rstrip('/')
           for other in _lists()[type]):
        raise Wrong('There is a provider with this address already.')
    found = {**provider, 'HOST': host, 'DISPNAME': ' '.join(str(values.get('name') or '').split()) or provider['NAME'],
             'ENABLED': bool(values.get('enabled')), 'DLTYPES': _letters(values, provider['DLTYPES']),
             'DLPRIORITY': _number(values, 'order', 'Priority')}
    if type == 'rss':
        return found
    # an empty key means that it stays, and None that it goes away
    key = values.get('key')
    if key is None or str(key).strip():
        found['API'] = str(key or '').strip()
        if re.search(r'\s', found['API']):
            raise Wrong('The API key can not have spaces.')
    found['APILIMIT'] = _number(values, 'limit', 'Searches a day')
    found['MANUAL'] = bool(values.get('manual'))
    if found['MANUAL']:
        advanced = values.get('advanced') or {}
        found.update({key: ' '.join(str(advanced[name]).split()) for name, key in ADVANCED.items() if name in advanced})
    elif host != provider['HOST'] or found['API'] != provider['API'] or provider['MANUAL']:
        found['UPDATED'] = ''  # ask it again what it can do, before the next search
    return found


def _site_values(name, values):
    found = {name + '_HOST': _address(values), name + '_DLTYPES': _letters(values, bookbagofholding.CONFIG[name + '_DLTYPES']),
             name + '_DLPRIORITY': _number(values, 'order', 'Priority'), name: 1 if values.get('enabled') else 0}
    if name in DIRECT:
        found[name + '_SEARCH'] = str(values.get('path') or '').strip()
    return found


def _chosen(id, was, values):
    """ (type, the saved provider, or the empty one for a new one) """
    if id:
        return _find(id, was)
    type = values.get('type')
    if type not in _lists():
        raise Wrong('Choose what kind of provider this is.')
    return type, _lists()[type][-1]


def save(id, was, values):
    with settings._lock:
        if id in SITES:
            bookbagofholding.CONFIG.update(_site_values(id, values))
        else:
            type, provider = _chosen(id, was, values)
            provider.update(_filled(type, provider, values))
        settings.write()
    logger.info('Saved a search provider: %s' % (SITES.get(id) or values.get('name') or 'without a name'))


def remove(id, was):
    with settings._lock:
        if id in SITES:
            bookbagofholding.CONFIG[id] = 0
        else:
            _, provider = _find(id, was)
            provider.update({'HOST': '', 'ENABLED': False})  # config_write leaves out the ones without an address
        settings.write()


def test(id, was, values):
    """ Returns whether it answers a search, with the settings on the page. Saves nothing """
    if id in SITES:
        wanted = _site_values(id, values)
        with settings._lock:
            before = {key: bookbagofholding.CONFIG[key] for key in wanted}
            bookbagofholding.CONFIG.update(wanted)
            try:
                return bool(providers.test_provider(id)[0])
            finally:
                bookbagofholding.CONFIG.update(before)
    type, provider = _chosen(id, was, values)
    found = _filled(type, provider, values)
    if type == 'rss':
        return bool(providers.test_feed(found))
    return bool(providers.test_indexer(found, type, save=False))


def unpause(id):
    """ Asks a provider again that Bookbag stopped asking after a problem """
    name = id if id in SITES else next((provider['HOST'] for saved in _lists().values() for provider in saved
                                        if provider['NAME'] == id), None)
    bookbagofholding.PROVIDER_BLOCKLIST[:] = [entry for entry in bookbagofholding.PROVIDER_BLOCKLIST if entry['name'] != name]
