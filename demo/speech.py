"""Turn caption text (digits, $, %, abbreviations) into words the voice reads correctly.

Captions keep the written form ("$633k", "88%", "ARR"); only the voice gets the spoken form. Add a word to
LEXICON when the voice says it wrong.
"""
import re

from num2words import num2words

LEXICON = {          # whole words, case-sensitive
    'ACH': 'A-C-H', 'ARR': 'A-R-R', 'CRM': 'C-R-M', 'AI': 'A-I', 'VP': 'V-P', 'AR': 'A-R', 'NPS': 'N-P-S',
    'Top-50': 'Top fifty', 'top-50': 'top fifty', 'Lindqvist': 'Lindkvist',
}
MONTHS = ('January February March April May June July August September October November December').split()


def _n(s):
    return float(s.replace(',', '')) if '.' in s else int(s.replace(',', ''))


def _words(x):
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return num2words(x)


def speak(text):
    t = text
    for word, said in LEXICON.items():
        t = re.sub(rf'(?<![\w-]){re.escape(word)}(?![\w-])', said, t)
    t = re.sub(r'\bday[- ](\d+)', lambda m: 'day ' + _words(int(m.group(1))), t)
    t = re.sub(r'\$(\d[\d,]*(?:\.\d+)?)k\b', lambda m: _words(_n(m.group(1))) + ' thousand dollars', t)
    t = re.sub(r'\$(\d[\d,]*(?:\.\d+)?)', lambda m: _words(_n(m.group(1))) + ' dollars', t)
    t = re.sub(r'(\d[\d,]*(?:\.\d+)?)%', lambda m: _words(_n(m.group(1))) + ' percent', t)
    t = re.sub(rf'\b(\d{{1,2}}) ({"|".join(MONTHS)})\b',
               lambda m: f'the {num2words(int(m.group(1)), to="ordinal")} of {m.group(2)}', t)
    t = re.sub(r'\b(19|20)\d{2}\b', lambda m: num2words(int(m.group(0)), to='year'), t)
    t = re.sub(r'\d[\d,]*(?:\.\d+)?', lambda m: _words(_n(m.group(0))), t)
    t = t.replace(' & ', ' and ').replace('·', ',').replace('→', 'to').replace('“', '"').replace('”', '"')
    t = re.sub(r'\s+', ' ', t).strip()
    return t


if __name__ == '__main__':
    for s in ['$633k is overdue at Ledgerline, across 54 invoices.', 'Jessop & Orwell owe $62,688.',
              'an ACH payment arrived on 17 October', '88% found the right invoice.', 'since 2022',
              'a review on day 120', 'Anything over $2,000', '14 overdue invoices, $309k, almost half',
              'Thirty use less than half their seats: $766k of ARR.', 'Tested on 14,573 past leads',
              'Top-50, Hold, Flag and Check', 'the VP Finance', 'running on the data as of 31 October.']:
        print(f'{s!r:60} -> {speak(s)}')
