#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software: you can redistribute it and/or modify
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

"""
Unit tests for bookbagofholding.gbquota module.

Tests cover:
- when the daily quota resets
- how long each kind of refusal pauses google
- the pause and call count surviving a restart
- the message shown to users
"""

import datetime
import json
import time

import pytest
from unittest.mock import patch

import bookbagofholding
from bookbagofholding import gbquota


def refusal(message, reason=''):
    return json.dumps({'error': {'code': 429, 'message': message, 'errors': [{'message': message, 'reason': reason}]}})


DAILY = refusal("Quota exceeded for quota metric 'Queries' and limit 'Queries per day' of service "
                "'books.googleapis.com' for consumer 'project_number:1'.", 'rateLimitExceeded')
PER_MINUTE = refusal("Quota exceeded for quota metric 'Queries' and limit 'Queries per minute per user' "
                     "of service 'books.googleapis.com'.", 'rateLimitExceeded')


def restart():
    """ Forget everything held in memory, like a restart does """
    bookbagofholding.PROVIDER_BLOCKLIST = []
    gbquota._state.update({'loaded_from': None, 'day': '', 'calls': 0})


def pause_length():
    return gbquota.paused_until() - time.time()


class TestSecondsToReset:
    @pytest.mark.parametrize('utc, hours', [
        ((2026, 1, 15, 7, 0), 1),    # 23:00 PST
        ((2026, 1, 15, 8, 0), 24),   # midnight PST
        ((2026, 7, 15, 6, 0), 1),    # 23:00 PDT
        ((2026, 3, 8, 8, 0), 23),    # the clocks go forward this day
        ((2026, 11, 1, 7, 0), 25),   # the clocks go back this day
    ])
    def test_midnight_pacific(self, utc, hours):
        now = datetime.datetime(*utc, tzinfo=datetime.timezone.utc).timestamp()
        assert gbquota.seconds_to_reset(now) == hours * 3600

    def test_without_timezone_data(self, monkeypatch):
        def missing(name):
            raise KeyError(name)
        monkeypatch.setattr(gbquota, 'ZoneInfo', missing)
        now = datetime.datetime(2026, 1, 15, 7, 0, tzinfo=datetime.timezone.utc).timestamp()
        assert gbquota.seconds_to_reset(now) == 3600


class TestHandleRefusal:
    @pytest.mark.parametrize('status, body', [
        (429, DAILY),
        (403, refusal('Daily Limit Exceeded', 'dailyLimitExceeded')),
        (403, refusal('No more for you', 'dailyLimitExceeded')),
    ])
    def test_daily_limit_pauses_until_reset(self, status, body):
        gbquota.handle_refusal(status, body)
        assert pause_length() == pytest.approx(gbquota.seconds_to_reset() + gbquota.RESET_MARGIN, abs=3)
        assert 'daily limit' in gbquota.pause_message()

    def test_daily_limit_ignores_a_short_retry_after(self):
        gbquota.handle_refusal(429, DAILY, retry_after='1')
        assert pause_length() == pytest.approx(gbquota.seconds_to_reset() + gbquota.RESET_MARGIN, abs=3)

    @pytest.mark.parametrize('retry_after, expected', [
        ('20', 20), (None, gbquota.SHORT_PAUSE), ('Wed, 21 Oct 2026 07:28:00 GMT', gbquota.SHORT_PAUSE)])
    def test_per_minute_limit_is_short(self, retry_after, expected):
        gbquota.handle_refusal(429, PER_MINUTE, retry_after)
        assert pause_length() == pytest.approx(expected, abs=2)
        assert 'daily limit' not in gbquota.pause_message()

    def test_other_refusal_waits_an_hour(self):
        gbquota.handle_refusal(403, refusal('Cannot determine user location', 'unknownLocation'))
        assert pause_length() == pytest.approx(gbquota.FORBIDDEN_PAUSE, abs=2)

    @pytest.mark.parametrize('body', ['<html>sorry</html>', '[]', '{"error": "text"}', '{"error": {"errors": []}}', ''])
    def test_unexpected_body_still_pauses(self, body):
        gbquota.handle_refusal(429, body)
        assert pause_length() == pytest.approx(gbquota.SHORT_PAUSE, abs=2)

    def test_second_refusal_replaces_the_first(self):
        gbquota.handle_refusal(429, PER_MINUTE)
        gbquota.handle_refusal(429, DAILY)
        assert len(bookbagofholding.PROVIDER_BLOCKLIST) == 1


class TestPause:
    def test_not_paused(self):
        assert gbquota.paused_until() == 0
        assert gbquota.pause_message() == ''

    def test_survives_restart(self):
        gbquota.handle_refusal(429, DAILY)
        until, message = gbquota.paused_until(), gbquota.pause_message()
        restart()
        assert gbquota.paused_until() == until
        assert gbquota.pause_message() == message

    def test_expired_pause_is_removed(self):
        other = {'name': 'other', 'resume': int(time.time()) + 100, 'reason': 'x'}
        bookbagofholding.PROVIDER_BLOCKLIST.append(other)
        gbquota.pause(-1, 'over')
        assert gbquota.paused_until() == 0
        assert bookbagofholding.PROVIDER_BLOCKLIST == [other]

    def test_clear_survives_restart(self):
        gbquota.handle_refusal(429, DAILY)
        gbquota.clear()
        restart()
        assert gbquota.paused_until() == 0

    def test_unreadable_file_is_ignored(self):
        with open(gbquota._state_path(), 'w') as f:
            f.write('not json')
        assert gbquota.paused_until() == 0
        gbquota.record_call()
        assert gbquota.calls_today() == 1


class TestCallCount:
    def test_counts_and_survives_restart(self):
        gbquota.record_call()
        gbquota.record_call()
        restart()
        assert gbquota.calls_today() == 2

    def test_starts_again_each_day(self, monkeypatch):
        gbquota.record_call()
        monkeypatch.setattr(gbquota, '_today', lambda: '2099-01-01')
        assert gbquota.calls_today() == 0
        gbquota.record_call()
        assert gbquota.calls_today() == 1


class TestKeyProblem:
    @pytest.fixture(autouse=True)
    def key(self):
        saved = dict(bookbagofholding.CONFIG)
        bookbagofholding.CONFIG['GB_API'] = 'bad'
        yield
        bookbagofholding.CONFIG.clear()
        bookbagofholding.CONFIG.update(saved)

    def test_no_key(self):
        bookbagofholding.CONFIG['GB_API'] = ''
        assert 'no Google Books API key' in gbquota.key_problem()

    def test_rejection_lasts_until_the_key_changes(self):
        assert gbquota.key_problem() == ''
        gbquota.reject_key()
        assert 'rejected' in gbquota.key_problem()
        bookbagofholding.CONFIG['GB_API'] = 'good'
        assert gbquota.key_problem() == ''

    def test_rejected_key_is_tried_again_later(self, monkeypatch):
        gbquota.reject_key()
        later = time.time() + gbquota.KEY_RECHECK + 1
        monkeypatch.setattr(gbquota.time, 'time', lambda: later)
        assert gbquota.key_problem() == ''

    def test_quota_errors_are_not_key_errors(self):
        assert not gbquota.is_key_error(DAILY)
        assert not gbquota.is_key_error(PER_MINUTE)


class TestOutage:
    def test_pauses_after_repeated_failures_and_waits_longer_each_time(self):
        with patch.object(gbquota, 'pause') as pause:
            for _ in range(9):
                gbquota.request_failed()
        assert [c.args[0] for c in pause.call_args_list] == [60, 120, 240, 480, 900, 900, 900]

    def test_an_answer_starts_the_count_again(self):
        gbquota.request_failed()
        gbquota.request_failed()
        gbquota.request_worked()
        gbquota.request_failed()
        assert not gbquota.paused_until()

    def test_message_and_kind(self):
        for _ in range(3):
            gbquota.request_failed()
        assert gbquota.is_outage()
        assert 'not answering' in gbquota.pause_message()
        gbquota.clear()
        assert not gbquota.is_outage()
        gbquota.pause(3600, 'Queries per day')
        assert not gbquota.is_outage()
