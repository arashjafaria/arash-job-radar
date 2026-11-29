"""Small private text files for new job alerts. No source fetches or AI calls."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode, urlsplit

import requests

from config import SUPABASE_URL, SUPABASE_SECRET_KEY
from supabase_store import get_job_record

BUCKET = 'arash-job-descriptions'
MAX_BYTES = 256 * 1024
URL_TTL = 7 * 86400
RETENTION_DAYS = 8


class StorageError(RuntimeError):
    pass


class JobAlert(str):
    """Preserve the text sender interface while carrying an inline keyboard."""
    def __new__(cls, text, url):
        obj = super().__new__(cls, text)
        obj.reply_markup = json.dumps({'inline_keyboard': [[{
            'text': '📄 Full job description', 'url': url,
        }]]}, ensure_ascii=False)
        return obj


def _api(method, path, *, allowed=(200, 201, 204), **kwargs):
    if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
        raise StorageError('Storage configuration unavailable')
    headers = {'apikey': SUPABASE_SECRET_KEY}
    if not SUPABASE_SECRET_KEY.startswith('sb_secret_'):
        headers['Authorization'] = 'Bearer ' + SUPABASE_SECRET_KEY
    headers.update(kwargs.pop('headers', {}))
    response = requests.request(method, SUPABASE_URL.rstrip('/') + '/storage/v1' + path,
                                headers=headers, timeout=5, **kwargs)
    if response.status_code not in allowed:
        raise StorageError('Storage HTTP ' + str(response.status_code))
    return response


def setup_bucket():
    # Storage versions can report a missing bucket as HTTP 400 rather than
    # 404. Create idempotently, then always verify the resulting private bucket.
    _api('POST', '/bucket', allowed=(200, 201, 400, 409), json={'id': BUCKET, 'name': BUCKET,
        'public': False, 'file_size_limit': MAX_BYTES, 'allowed_mime_types': ['text/plain']})
    response = _api('GET', '/bucket/' + BUCKET)
    if response.json().get('public') is not False:
        raise StorageError('Description bucket must be private')


def job_document(job):
    description = (job.get('description') or job.get('description_text')
                   or (job.get('decision_evidence') or {}).get('description'))
    saved = job
    if not description:
        saved = get_job_record(job['source'], str(job['job_id'])) or job
        description = (saved.get('decision_evidence') or {}).get('description')
    metadata = {**saved, **{key: value for key, value in job.items() if value}}
    lines = ['ARASH JOB RADAR — SAVED JOB DESCRIPTION',
             'Title: ' + str(metadata.get('title') or 'Not saved'),
             'Company: ' + str(metadata.get('company') or 'Not stated'),
             'Location: ' + str(metadata.get('location') or 'Not stated'),
             'Source / ID: ' + str(job['source']) + ' / ' + str(job['job_id']),
             'Published: ' + str(metadata.get('posted_at') or metadata.get('posted') or 'Not available'),
             'Apply / original advertisement: ' + str(metadata.get('url') or 'Not available'), '',
             'Saved source text; website completeness and subsequent changes have not been verified.', '']
    lines.append(str(description).strip() if description else
                 'DESCRIPTION MISSING — open the original advertisement before assessing the job.')
    data = ('\n'.join(lines) + '\n').encode('utf-8')
    if len(data) > MAX_BYTES:
        raise StorageError('Description exceeds the file-size guard; no truncation performed')
    return data


def create_description_url(job, now=None):
    now = now or datetime.now(timezone.utc)
    data = job_document(job)
    identity = str(job['source']) + ':' + str(job['job_id'])
    name = hashlib.sha256(identity.encode()).hexdigest() + '.txt'
    path = now.astimezone(timezone.utc).strftime('%Y-%m-%d') + '/' + name
    escaped = quote(BUCKET + '/' + path, safe='/')
    _api('POST', '/object/' + escaped,
         headers={'Content-Type': 'text/plain', 'x-upsert': 'true'}, data=data)
    response = _api('POST', '/object/sign/' + escaped, json={'expiresIn': URL_TTL})
    signed = response.json().get('signedURL') or response.json().get('signedUrl')
    if not signed:
        raise StorageError('Signed download URL absent')
    if signed.startswith('/storage/v1/'):
        signed = SUPABASE_URL.rstrip('/') + signed
    elif signed.startswith('/'):
        signed = SUPABASE_URL.rstrip('/') + '/storage/v1' + signed
    if urlsplit(signed).scheme != 'https' or urlsplit(signed).netloc != urlsplit(SUPABASE_URL).netloc:
        raise StorageError('Unexpected download host')
    filename = 'Arash_job_' + re.sub(r'[^A-Za-z0-9_-]', '_', str(job['job_id']))[:60] + '.txt'
    return signed + ('&' if '?' in signed else '?') + urlencode({'download': filename})


def with_description_button(text, job):
    if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
        return text
    return JobAlert(text, create_description_url(job))


def prune_expired(now=None):
    """Only remove this feature's own expired date folders and SHA256 files."""
    cutoff = ((now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
              - timedelta(days=RETENTION_DAYS))
    folders = _api('POST', '/object/list/' + BUCKET,
                   json={'prefix': '', 'limit': 1000, 'sortBy': {'column': 'name', 'order': 'asc'}}).json()
    removed = 0
    for folder in folders:
        day = folder.get('name', '')
        try:
            date = datetime.strptime(day, '%Y-%m-%d').date()
        except ValueError:
            continue
        if date >= cutoff:
            continue
        offset, names = 0, []
        while True:
            files = _api('POST', '/object/list/' + BUCKET,
                         json={'prefix': day + '/', 'limit': 500, 'offset': offset}).json()
            for file in files:
                name = file.get('name', '')
                if len(name) == 68 and name.endswith('.txt') and all(c in '0123456789abcdef' for c in name[:-4]):
                    names.append(day + '/' + name)
            if len(files) < 500:
                break
            offset += len(files)
        for start in range(0, len(names), 100):
            batch = names[start:start+100]
            _api('DELETE', '/object/' + BUCKET, json={'prefixes': batch})
            removed += len(batch)
    return removed
