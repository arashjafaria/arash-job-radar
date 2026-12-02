"""Bounded local screening from saved text; no I/O except one config read.

Specific exclusions precede title signals. Signals never create CV evidence or
approve a job. Ambiguous neighbouring careers remain reviewable.
"""
from internship_policy import internship_reason
import json
import re
import unicodedata
from pathlib import Path

RULES = json.loads((Path(__file__).parent / 'data/arash_screening.json').read_text(encoding='utf-8'))
VERSION = RULES['_version']


def normalized(text):
    return unicodedata.normalize('NFKC', text or '').casefold().translate(
        str.maketrans({'‐': '-', '‑': '-', '‒': '-', '–': '-', '—': '-'}))


def term_pattern(term, prefix=False):
    term = normalized(term).strip()
    # Short acronyms must be whole tokens; German word stems can be prefixes.
    stem = prefix and term not in {'hil', 'sil', 'ros', 'ecu', 'adas', 'v&v'}
    return re.compile(r'(?<!\w)' + re.escape(term) + ('' if stem else r'(?!\w)'))


SIGNALS = [(term, term_pattern(term, True)) for term in RULES['positive_title_signals']]
FLAGS = {name: [(term, term_pattern(term)) for term in group['terms']]
         for name, group in RULES['flags'].items()}
BROAD = {name: [(term, term_pattern(term, len(term) > 4)) for term in terms]
         for name, terms in RULES['review_title_groups'].items() if not name.startswith('_')}

# Formal conditions are checked within a sentence/clause, with alternatives
# and negation resolved before looking for a mandatory requirement.
OPTIONAL = re.compile(r'\b(?:preferred|preferably|ideally|optional|desirable|advantage|bonus|'
                      r'nice[- ]to[- ]have|a plus|wünschenswert|idealerweise|von vorteil)\b')
NEGATED = re.compile(r'\b(?:not (?:required|mandatory|necessary)|no .{0,45}(?:required|requirement)|'
                     r'without .{0,45}(?:citizenship|clearance|phd)|nicht erforderlich|'
                     r'keine? .{0,45}(?:erforderlich|voraussetzung)|kein muss)\b')
MANDATORY = re.compile(r'\b(?:required|mandatory|must|essential|necessary|requirement|requires?|'
                       r'hold|holder|eligible|only|zwingend|erforderlich|voraussetzung|'
                       r'notwendig|abgeschlossen\w*|besitz\w*|vorausgesetzt)\b')
CITIZENSHIP = re.compile(r'\b(?:(?:german|eu|european|nato)(?:[ -]member[ -]state)?[ -]+citizenship|'
                         r'(?:german|eu|european|nato)[ -]+(?:nationality|citizens?)|'
                         r'citizen of (?:a |an )?(?:nato|eu|european)|'
                         r'(?:deutsch\w*|eu|nato)[ -]+staats(?:angehörigkeit|bürgerschaft))\b')
PHD = re.compile(r'\b(?:ph\.?d\.?|doctorate|promotion)\b')
ALTERNATIVE_DEGREE = re.compile(r'\b(?:or|oder|alternatively|alternativ)\b.{0,60}\b(?:master|bachelor|equivalent|vergleichbar)\b|'
                               r'\b(?:master|bachelor)\b.{0,60}\b(?:or|oder)\b')
CITIZENSHIP_ALTERNATIVE = re.compile(r'\b(?:or|oder)\b.{0,70}\b(?:work permit|right to work|work authori[sz]ation|arbeitserlaubnis|aufenthaltstitel)\b')
CLEARANCE = re.compile(r'\b(?:sicherheitsüberprüfung|security clearance|geheimschutz|nato secret|[sü]*ü[ -]?[123])\b')

# The following titles identify unrelated work, even if they contain Test.
TITLE_DOMAINS = {
    'chip/HDL design': r'\b(?:asic|fpga|systemverilog|verilog|uvm|chip design|halbleiterdesign|digital verification)\b',
    'pharmaceutical/process qualification': r'\b(?:gmp|pharma\w*|life sciences?|reinmedien\w*|computer system validation|qualifizierungsingenieur\w*|verfahrenstechnik)\b',
    'ERP/business applications': r'\b(?:erp|sap|salesforce)\b',
    'vehicle inspection/trades': r'\b(?:hauptuntersuchung|kfz[ -]sachverständig\w*|kfz[ -]mechaniker\w*)\b',
    'production/operator work': r'\b(?:testing operator|production operator|final assembly|montage|monteur)\b',
    'mechanical/CAD design': r'\b(?:konstrukteur\w*|konstruktion|mechanical design|optomechan\w*|glasfaser\w*|fib(?:er|re) optic\w*)\b',
}
TITLE_DOMAINS = {name: re.compile(pattern) for name, pattern in TITLE_DOMAINS.items()}
# Only core tasks/requirements, not the full company profile, can establish
# a domain mismatch for a vague title such as Entwicklungsingenieur.
CORE_DOMAINS = {
    'pharmaceutical/process qualification': r'\b(?:gmp|reinmedien\w*|raummonitoring|plasmaphysik|abgasreinigungsanlagen|verfahrenstechnik)\b',
    'chip/HDL design': r'\b(?:asic|verilog|systemverilog|uvm|chip design)\b',
    'mechanical/CAD design': r'\b(?:konstruktion|konstrukteur\w*|mechanical design|optomechan\w*|glasfaser\w*|fib(?:er|re) optic\w*)\b',
}
CORE_DOMAINS = {name: re.compile(pattern) for name, pattern in CORE_DOMAINS.items()}
DUTIES_START = re.compile(r'\b(?:ihre aufgaben|deine aufgaben|aufgaben(?:gebiet)?|das erwartet dich|'
                          r'das ist zukünftig dein job|your (?:tasks|responsibilities)|what you.ll (?:do|be doing)|in scope)\b\s*:?')
REQUIREMENTS_START = re.compile(r'\b(?:dein profil|ihr profil|profil|requirements|qualifications|what you.ll (?:bring|need)|du bringst mit|before you apply)\b\s*:?')
REQUIREMENTS_END = re.compile(r'\b(?:wir bieten|what we offer|benefits|unser angebot|what .+ covers)\b')
DUTIES_END = re.compile(r'\b(?:dein profil|ihr profil|profil|requirements|qualifications|what you.ll (?:bring|need)|'
                        r'what we offer|wir bieten|benefits|du bringst mit|before you apply)\b')


def clauses(text):
    return [part.strip() for part in re.split(r'[\n;!?]+|(?<=[.])\s+(?=[A-ZÄÖÜ])', text or '') if part.strip()]


def is_binding(text):
    low = normalized(text)
    if NEGATED.search(low):
        return False
    return not OPTIONAL.search(low) or bool(MANDATORY.search(low))


def core_duties(description, tasks):
    if tasks:
        return list(tasks)
    low = normalized(description)
    start = DUTIES_START.search(low)
    if not start:
        return []
    section = low[start.end():]
    end = DUTIES_END.search(section)
    return clauses(section[:end.start()] if end else section[:1800])


def screen_job(title='', description='', requirements=(), tasks=()):
    title_low = normalized(title)
    text = '\n'.join([title or '', description or '', *(requirements or ()), *(tasks or ())])
    low = normalized(text)
    flags = {name: [term for term, pattern in patterns if pattern.search(low)]
             for name, patterns in FLAGS.items()}
    flags = {name: hits for name, hits in flags.items() if hits}
    signals = [term for term, pattern in SIGNALS if pattern.search(title_low)]
    concerns = [name for name, patterns in BROAD.items() if any(p.search(title_low) for _, p in patterns)]
    rejected = internship_reason(title, description)
    evidence = title if rejected else None
    formal = [part for clause in clauses(description) + list(requirements or ())
              for part in re.split(r"\s+(?:and|und|but|aber)\s+", clause, flags=re.I)]
    for clause in formal:
        if rejected:
            break
        sentence = normalized(clause)
        if not is_binding(clause):
            continue
        # A naked company/country mention is insufficient: require an explicit
        # eligibility condition, or an extracted requirement about citizenship.
        if CITIZENSHIP.search(sentence) and CITIZENSHIP_ALTERNATIVE.search(sentence):
            flags['CITIZENSHIP_CHECK'] = ['Alternative work-authorisation route needs verification']
            continue
        if CITIZENSHIP.search(sentence) and (MANDATORY.search(sentence) or any(clause in r for r in (requirements or ()))):
            rejected, evidence = 'Explicit incompatible citizenship requirement', clause
            break
        if PHD.search(sentence) and MANDATORY.search(sentence) and not ALTERNATIVE_DEGREE.search(sentence):
            rejected, evidence = 'Mandatory PhD qualification', clause
            break
        if re.search(r'\baged 18 to 28\b', sentence):
            rejected, evidence = 'Age-limited programme (18–28)', clause
            break
    # V.I.E is a specific programme, not the substring "vie" in other words.
    if re.search(r'\bv[.]i[.]e[.]?(?!\w)', title_low):
        rejected, evidence = 'V.I.E programme excluded', title
    if any(CLEARANCE.search(normalized(line)) and is_binding(line)
           for line in clauses(description) + list(requirements or ())):
        flags['CLEARANCE_CHECK'] = ['Eligibility requires verification; not assumed impossible']
    if not rejected:
        for domain, pattern in TITLE_DOMAINS.items():
            if pattern.search(title_low):
                rejected, evidence = 'Core field outside target: ' + domain, title
                break
    if not rejected:
        duties = core_duties(description, tasks)
        required = list(requirements or ())
        if not required:
            start = REQUIREMENTS_START.search(normalized(description))
            if start:
                section = normalized(description)[start.end():]
                end = REQUIREMENTS_END.search(section)
                required = clauses(section[:end.start()] if end else section[:1800])
        core = [line for line in [*duties, *required] if is_binding(line)]
        for domain, pattern in CORE_DOMAINS.items():
            hits = [line for line in core if pattern.search(normalized(line))]
            # Do not let one peripheral component or preferred skill erase an
            # automotive/ECU testing opportunity. Require consistent core work.
            positive = any(re.search(r'\b(?:uds|canoe|capl|adas|ecu|hil|steuergerät\w*)\b', normalized(line)) for line in duties)
            if len(hits) >= 2 and not positive:
                rejected, evidence = 'Core duties outside target: ' + domain, hits[:3]
                break
    # Adjacent careers are review flags, not blanket hard exclusions. Keep
    # established matcher gates responsible for actual evidence and fit.
    review = bool(concerns or flags.get('CLEARANCE_CHECK') or flags.get('CITIZENSHIP_CHECK')) and not rejected
    return {'version': VERSION, 'reject_reason': rejected, 'evidence': evidence,
            'title_signals': signals, 'flags': flags, 'title_concerns': concerns,
            'review_required': review}
