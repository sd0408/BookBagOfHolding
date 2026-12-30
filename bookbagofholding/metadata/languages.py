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
Languages and isbns. Sources use different codes for the same language, and give one record
for a book with all its editions, so we have to choose the edition we want.
"""

import re

import bookbagofholding
from bookbagofholding.formatter import getList

# codes that mean the same language
SAME = [codes.split() for codes in (
    'en eng', 'fr fre fra', 'de ger deu', 'es spa', 'it ita', 'pt por bra', 'nl dut nld', 'ru rus', 'pl pol',
    'sv swe', 'da dan', 'no nor', 'fi fin', 'ja jpn jap', 'zh chi zho', 'ko kor', 'cs cze ces', 'tr tur',
    'ar ara', 'he heb', 'el gre ell', 'hu hun', 'ro rum ron', 'uk ukr', 'ca cat', 'hr hrv', 'sr srp',
    'sk slo slk', 'sl slv', 'bg bul', 'vi vie', 'th tha', 'fa per fas', 'hi hin', 'id ind')]


def any_language():
    return 'All' in getList(bookbagofholding.CONFIG['IMP_PREFLANG'])


def same_language(code):
    """ All the codes for the same language, without any region """
    code = code.strip().lower().split('-')[0]
    for codes in SAME:
        if code in codes:
            return codes
    return [code]


def wanted_codes():
    """ Every code for the languages we want """
    codes = []
    for language in getList(bookbagofholding.CONFIG['IMP_PREFLANG']):
        codes.extend(code for code in same_language(language) if code not in codes)
    return codes


def choose(codes):
    """ The first of our preferred languages that is in codes, spelled as in our settings so that
        later checks recognise it. Empty string if there isn't one """
    if any_language():
        return codes[0] if codes else ''
    for language in getList(bookbagofholding.CONFIG['IMP_PREFLANG']):
        if any(code in same_language(language) for code in codes):
            return language
    return ''


def isbn13(isbn):
    """ Digits only, and 13 of them, so we can compare isbns. Empty string if it isn't valid """
    isbn = re.sub(r'[\s-]', '', isbn or '').upper()
    if re.fullmatch(r'97[89]\d{10}', isbn):
        return isbn
    if not re.fullmatch(r'\d{9}[\dX]', isbn):
        return ''
    isbn = '978' + isbn[:9]
    return isbn + str(-sum(int(digit) * (3 if pos % 2 else 1) for pos, digit in enumerate(isbn)) % 10)


def isbn_language(isbn):
    """ Where a book was published says what language it's probably in. Empty string if we can't tell """
    isbn = isbn13(isbn)
    prefixes = {'978': bookbagofholding.isbn_978_dict, '979': bookbagofholding.isbn_979_dict}.get(isbn[:3], {})
    matches = [prefix for prefix in prefixes if isbn[3:].startswith(prefix)]
    return prefixes[max(matches, key=len)] if matches else ''


def choose_isbn(isbns):
    """ Pick an isbn for an edition in a language we want from all the editions of a book, a 13 digit
        one if possible. Returns (isbn, language), or empty strings if there isn't one """
    isbns = [isbn for isbn in (re.sub(r'[\s-]', '', isbn) for isbn in isbns) if isbn13(isbn)]
    isbns.sort(key=len, reverse=True)
    for isbn in isbns:
        language = isbn_language(isbn)
        if language and choose([language]):
            return isbn, choose([language])
    return '', ''
