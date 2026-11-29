"""Set up private downloads and verify one saved description, without reposting."""
import argparse
import json
from datetime import datetime, timedelta, timezone

import requests

from description_files import setup_bucket, create_description_url, job_document, URL_TTL, StorageError
from supabase_store import get_job_record, _request, HEADERS


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--job-id',default='4494271681')
    args=parser.parse_args()
    try:
        setup_bucket()
        record=get_job_record('linkedin',args.job_id)
        if not record:
            raise RuntimeError('Probe job absent')
        url=create_description_url(record)
        response=requests.get(url,timeout=10)
        if response.status_code!=200 or response.content!=job_document(record):
            raise RuntimeError('Signed download verification failed')
        # Store the user-requested link privately, not in public Actions logs.
        evidence={**(record.get('decision_evidence') or {}),
                  'description_download_url':url,
                  'description_download_expires_at':(datetime.now(timezone.utc)+timedelta(seconds=URL_TTL)).isoformat()}
        params={'source':'eq.linkedin','job_id':'eq.'+args.job_id,'select':'job_id'}
        if record.get('evaluated_at'):
            params['evaluated_at']='eq.'+record['evaluated_at']
        saved=_request('PATCH',params=params,headers={**HEADERS,'Prefer':'return=representation'},json={'decision_evidence':evidence})
        if saved.status_code!=200 or not saved.json():
            raise RuntimeError('Probe record changed; private link not saved')
        print(json.dumps({'private_bucket':True,'download_verified':True,'bytes':len(response.content),
                          'telegram_messages_sent':0,'job_id':args.job_id}))
    except Exception as exc:
        print('Description button setup failed:',str(exc) if isinstance(exc,StorageError) else type(exc).__name__)
        raise SystemExit(1) from None


if __name__=='__main__':main()
