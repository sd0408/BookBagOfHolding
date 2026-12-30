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


# example
"""
Sends requests to a source, at a pace it allows, and gives it a rest when it refuses or fails.

Google Books has a daily quota that needs more care, see gbquota.py
"""

import re
import threading
import time

import requests

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.common import proxyList
from bookbagofholding.formatter import check_int

SHORT_PAUSE = 60  # seconds, when refused and the source doesn't say for how long
LONGEST_PAUSE = 24 * 3600
TIMED_OUT = 408  # the source took too long, and is often quicker the second time
OUTAGE_FAILURES = 3  # failed requests in a row before we give it a rest
OUTAGE_PAUSES = (60, 120, 240, 480, 900)  # seconds, one request in between checks if it's back


def clock(when):
    """ A time in the next day or so, for people to read """
    local = time.localtime(when)
    tomorrow = '' if time.strftime('%Y%j', local) == time.strftime('%Y%j') else ' tomorrow'
    return time.strftime('%H:%M', local) + tomorrow


class Gate:
    """ The pause lives in PROVIDER_BLOCKLIST with the other blocked providers. It's not saved,
        after a restart it costs one request to find out again """

    def __init__(self, name, label):
        self.name = name
        self.label = label
        self.outage = False
        self._failures = 0
        self._next = 0
        self._lock = threading.Lock()

    def _entry(self):
        for entry in bookbagofholding.PROVIDER_BLOCKLIST:
            if entry['name'] == self.name:
                return entry
        return None

    def paused_until(self):
        """ Unix time when we can send requests again, or 0 if we can now """
        entry = self._entry()
        if not entry:
            return 0
        if time.time() < entry['resume']:
            return entry['resume']
        self.clear()
        return 0

    def clear(self):
        bookbagofholding.PROVIDER_BLOCKLIST[:] = [entry for entry in bookbagofholding.PROVIDER_BLOCKLIST
                                                  if entry['name'] != self.name]

    def pause(self, seconds, reason, outage=False):
        self.clear()
        self.outage = outage
        seconds = min(int(seconds), LONGEST_PAUSE)
        bookbagofholding.PROVIDER_BLOCKLIST.append({'name': self.name, 'resume': int(time.time()) + seconds,
                                                    'reason': reason})
        logger.warn('%s paused for %s seconds: %s' % (self.label, seconds, reason))

    def message(self):
        """ Something we can show to the user, or empty string if it isn't paused """
        resume = self.paused_until()
        if not resume:
            return ''
        reason = 'is not answering' if self.outage else 'has reached its limit'
        return '%s %s. Bookbag will start using it again at %s.' % (self.label, reason, clock(resume))

    def _failed(self, reason):
        logger.warn('%s did not answer: %s' % (self.label, reason))
        with self._lock:
            self._failures += 1
            extra = self._failures - OUTAGE_FAILURES
        if extra >= 0:
            self.pause(OUTAGE_PAUSES[min(extra, len(OUTAGE_PAUSES) - 1)], reason, outage=True)

    def _wait_turn(self, interval):
        """ Keep requests at least interval seconds apart """
        with self._lock:
            now = time.time()
            turn = max(now, self._next)
            self._next = turn + interval
        if turn > now:
            time.sleep(turn - now)

    def request(self, method, url, interval, headers, **kwargs):
        """ Returns the response, or None if we're paused or it failed. A response that says
            something is wrong with our request is returned for the caller to deal with """
        if self.paused_until():
            return None
        response = None
        for retry in (False, True):
            self._wait_turn(interval)
            try:
                response = requests.request(method, url, headers=headers, proxies=proxyList(),
                                            timeout=check_int(bookbagofholding.CONFIG['HTTP_TIMEOUT'], 30), **kwargs)
                if response.status_code != TIMED_OUT:
                    break
            except Exception as e:  # don't log the details, as they could include the url or headers
                if retry or not isinstance(e, requests.exceptions.ConnectionError):
                    self._failed(type(e).__name__)
                    return None
        if response.status_code == 429:
            retry_after = response.headers.get('Retry-After', '')
            self.pause(max(1, int(retry_after)) if re.fullmatch(r'\d+', retry_after) else SHORT_PAUSE,
                       'Too many requests')
            return None
        if response.status_code >= 500 or response.status_code == TIMED_OUT:
            self._failed('HTTP %s' % response.status_code)
            return None
        with self._lock:
            self._failures = 0
        return response
