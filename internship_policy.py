"""Reject advertised internships, not incidental mentions of past internships."""
import re

REASON = 'Internship position excluded by user'
ROLE = r'(?:interns?|internships?|praktikant(?:in|en)?|praktikumsstelle|pflichtpraktikum|praktikum)'
TITLE = re.compile(r'\b' + ROLE + r'\b', re.I)
OFFER = re.compile(
    r'\b(?:looking for|seeking|hiring|recruiting|we (?:are )?seek|wir suchen|gesucht)\b[^.!?\n]{0,100}\b' + ROLE + r'\b'
    r'|\b(?:this|the|our)\s+(?:(?:six|6)[ -]month\s+)?internship\b'
    r'|\b(?:position|role|job|opportunity)\s*(?:is|as|:|-)\s+(?:an?\s+)?(?:[\w-]+\s+){0,4}internship\b'
    r'|\b(?:join us|you (?:will|would) (?:join|work))\s+as\s+(?:an?\s+)?(?:[\w-]+\s+){0,5}intern\b'
    r'|\b(?:wir bieten|wir suchen|angeboten wird)\b[^.!?\n]{0,80}\b(?:praktikum|praktikumsstelle)\b', re.I)
NEGATED = re.compile(r'\b(?:not an? internship|no internship|kein praktikum|keine praktikumsstelle)\b', re.I)


def internship_reason(title='', description='', employment_type=''):
    if TITLE.search(title or '') or TITLE.search(employment_type or ''):
        return REASON
    for sentence in re.split(r'[.!?\n]+', description or ''):
        if OFFER.search(sentence) and not NEGATED.search(sentence):
            return REASON
    return None
