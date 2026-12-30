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
Keeps track of the Google Books daily quota.

Google gives each API key a number of requests a day and resets it at midnight
Pacific time. Once the quota is spent every request fails, so all calls are
paused until the reset. The pause and the number of calls made today are saved
to disk so that a restart doesn't forget them and start calling Google again.

The pause itself lives in PROVIDER_BLOCKLIST with the other blocked providers.
"""

import datetime
import json
import os
import threading
import time
from zoneinfo import ZoneInfo

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.formatter import check_int

PROVIDER = 'googleapis'
STATE_FILE = 'googlebooks_quota.json'
SHORT_PAUSE = 60  # seconds, for a per-minute limit when google doesn't say how long
FORBIDDEN_PAUSE = 3600  # seconds, when refused for a reason that isn't a limit
RESET_MARGIN = 60  # seconds to wait after midnight, in case the clocks differ
DAILY_LIMIT = 1000  # requests, what google gives a new key. We can't ask it, but an admin can tell us
BACKGROUND_SHARE = 0.7  # of the daily limit, the rest is for people who are searching
OUTAGE_FAILURES = 3  # failed requests in a row before we give google a rest
OUTAGE_PAUSES = (60, 120, 240, 480, 900)  # seconds, one request in between checks if it's back
OUTAGE = 'Google Books is not answering'
KEY_RECHECK = 6 * 3600  # seconds before trying a rejected key again, in case it was fixed at google's end

_lock = threading.RLock()
_state = {'loaded_from': None, 'day': '', 'calls': 0, 'failures': 0}
_thread = threading.local()  # .background is True while running a job that nobody is waiting for
_rejected = {'key': None, 'until': 0}  # not saved, a restart costs one request to find out again


def _pacific_now(now=None):
    """ now is a unix timestamp, default is the current time """
    try:
        zone = ZoneInfo('America/Los_Angeles')
    except Exception:  # no timezone data on this system. Never early, at most an hour late
        zone = datetime.timezone(datetime.timedelta(hours=-8))
    return datetime.datetime.fromtimestamp(time.time() if now is None else now, zone)


def seconds_to_reset(now=None):
    """ Seconds until google resets the daily quota at midnight Pacific time """
    pacific = _pacific_now(now)
    tomorrow = pacific.date() + datetime.timedelta(days=1)
    midnight = datetime.datetime.combine(tomorrow, datetime.time(), tzinfo=pacific.tzinfo)
    return int(midnight.timestamp() - pacific.timestamp())


def _state_path():
    return os.path.join(bookbagofholding.DATADIR, STATE_FILE) if bookbagofholding.DATADIR else ''


def _blocklist_entry():
    for entry in bookbagofholding.PROVIDER_BLOCKLIST:
        if entry['name'] == PROVIDER:
            return entry
    return None


def _set_blocklist_entry(resume, reason):
    bookbagofholding.PROVIDER_BLOCKLIST[:] = [entry for entry in bookbagofholding.PROVIDER_BLOCKLIST
                                              if entry['name'] != PROVIDER]
    if resume:
        bookbagofholding.PROVIDER_BLOCKLIST.append({'name': PROVIDER, 'resume': resume, 'reason': reason})


def _load():
    """ Read the saved state the first time it's needed. Must hold _lock """
    path = _state_path()
    if _state['loaded_from'] == path:
        return
    _state.update({'loaded_from': path, 'day': '', 'calls': 0})
    if not path or not os.path.isfile(path):
        return
    try:
        with open(path) as f:
            saved = json.load(f)
        _state['day'] = str(saved.get('day', ''))
        _state['calls'] = int(saved.get('calls', 0))
        resume = int(saved.get('resume', 0))
        if resume > time.time() and not _blocklist_entry():
            _set_blocklist_entry(resume, str(saved.get('reason', '')))
    except Exception as e:
        logger.warn('Unable to read %s: %s %s' % (path, type(e).__name__, str(e)))


def _save():
    """ Must hold _lock """
    path = _state_path()
    if not path:
        return
    entry = _blocklist_entry()
    data = {'day': _state['day'], 'calls': _state['calls'],
            'resume': entry['resume'] if entry else 0,
            'reason': entry['reason'] if entry else ''}
    try:
        with open(path + '.tmp', 'w') as f:
            json.dump(data, f)
        os.replace(path + '.tmp', path)
    except Exception as e:
        logger.warn('Unable to save %s: %s %s' % (path, type(e).__name__, str(e)))


def _today():
    return _pacific_now().date().isoformat()


def record_call():
    """ Count a request that is about to be sent to google """
    with _lock:
        _load()
        today = _today()
        if _state['day'] != today:
            _state['day'] = today
            _state['calls'] = 0
        _state['calls'] += 1
        _save()


def calls_today():
    with _lock:
        _load()
        return _state['calls'] if _state['day'] == _today() else 0


def daily_limit():
    return check_int(bookbagofholding.CONFIG['GB_LIMIT'], 0) or DAILY_LIMIT


def set_background(background):
    """ Say whether this thread is doing something that can wait """
    _thread.background = background


def _background_share_spent():
    """ We only keep a share back if an admin told us the limit, as it may be much higher than usual """
    limit = check_int(bookbagofholding.CONFIG['GB_LIMIT'], 0)
    return getattr(_thread, 'background', False) and limit and calls_today() >= limit * BACKGROUND_SHARE


def paused_until():
    """ Unix time when google calls can start again, or 0 if they aren't paused """
    with _lock:
        _load()
        entry = _blocklist_entry()
        if not entry:
            return int(time.time()) + seconds_to_reset() + RESET_MARGIN if _background_share_spent() else 0
        if time.time() < int(entry['resume']):
            return int(entry['resume'])
        _set_blocklist_entry(0, '')
        _save()
        return 0


def pause(seconds, reason):
    """ Stop calling google for a while """
    with _lock:
        _load()
        _set_blocklist_entry(int(time.time()) + int(seconds), reason)
        _save()
    logger.warn('Google Books calls paused for %s minutes: %s' % (int(seconds / 60) or 1, reason))


def clear():
    """ Forget any pause """
    with _lock:
        _load()
        _state['failures'] = 0
        _set_blocklist_entry(0, '')
        _save()


def request_failed():
    """ Google didn't answer, or not with anything useful """
    with _lock:
        _state['failures'] += 1
        extra = _state['failures'] - OUTAGE_FAILURES
    if extra >= 0:
        pause(OUTAGE_PAUSES[min(extra, len(OUTAGE_PAUSES) - 1)], OUTAGE)


def request_worked():
    with _lock:
        _state['failures'] = 0


def is_outage():
    """ True if the pause is because google isn't answering, and not for a limit """
    with _lock:
        entry = _blocklist_entry()
        return bool(entry) and entry['reason'] == OUTAGE


def pause_message():
    """ Something we can show to the user, or empty string if google calls aren't paused """
    resume = paused_until()
    if not resume:
        return ''
    entry = _blocklist_entry()
    if not entry:
        msg = "The rest of today's Google Books requests are for searches."
    elif is_daily_limit(entry['reason']):
        msg = 'Google Books has reached its daily limit.'
    elif entry['reason'] == OUTAGE:
        msg = OUTAGE + '.'
    else:
        msg = 'Google Books is not accepting requests at the moment.'
    when = time.localtime(resume)
    clock = time.strftime('%H:%M', when)
    if time.strftime('%Y%j', when) != time.strftime('%Y%j'):
        clock += ' tomorrow'
    return '%s Bookbag will start using it again at %s.' % (msg, clock)


def is_key_error(body):
    """ True if google's error means the API key is wrong, blocked, or not enabled for books """
    body = body.lower()
    return any(text in body for text in ('api_key_invalid', 'keyinvalid', 'api key not valid', 'api key expired',
                                         'accessnotconfigured', 'service_disabled', 'api_key_service_blocked'))


def reject_key():
    _rejected.update({'key': bookbagofholding.CONFIG['GB_API'], 'until': time.time() + KEY_RECHECK})
    logger.warn('Google Books rejected the API key, check it in Settings')


def end_hold():
    """ Forget any pause, and that the key was rejected """
    _rejected['key'] = None
    clear()


def key_problem():
    """ Something we can show to the user if the API key needs attention, or empty string.
        Changing the key clears a rejection """
    key = bookbagofholding.CONFIG['GB_API']
    if not key:
        return 'There is no Google Books API key. An admin can add one in Settings.'
    if key == _rejected['key'] and time.time() < _rejected['until']:
        return 'Google Books rejected the API key. An admin needs to check it in Settings.'
    return ''


def is_daily_limit(text):
    text = text.lower()
    return 'per day' in text or 'daily' in text


def handle_refusal(status_code, body, retry_after=None):
    """ Decide how long to pause after google refuses a request with a 403 or 429 """
    msg = body
    reason = ''
    try:
        error = json.loads(body)['error']
        msg = error.get('message') or body
        reason = error['errors'][0].get('reason') or ''
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        pass

    if is_daily_limit(msg) or is_daily_limit(reason):
        if not is_daily_limit(msg):
            msg = 'Daily limit exceeded: %s' % msg
        delay = seconds_to_reset() + RESET_MARGIN
    elif status_code == 429 or 'limit exceeded' in msg.lower() or 'limitexceeded' in reason.lower():
        try:
            delay = max(int(retry_after), 1)
        except (TypeError, ValueError):
            delay = SHORT_PAUSE
    else:
        # might be forbidden for a reason where midnight doesn't matter
        # eg "Cannot determine user location for geographically restricted operation"
        delay = FORBIDDEN_PAUSE
    pause(delay, msg)
