"""Second-stage decisions, followed by at most one lifetime job notification."""
import os
import time

import requests

from profile import MATCHER_REVISION
from decisions import evaluate_details, record_decision
from notifications import notify_job_once
from supabase_store import _check_config, _request, update_job, get_job_record
from review_priority import prioritize
from title_policy import excluded_title_reason
from screening_policy import screen_job
from delivery_policy import delivery_block_reason
from description_policy import keyword_block_reason

MAX_PER_RUN = 25
NEW_JOB_SLOTS = 20
WAITING_JOB_SLOTS = 2
CANDIDATE_POOL = 100
QUEUE_FIELDS = ("source,job_id,title,company,location,url,posted_at,first_seen_at,"
                "status,sent_to_telegram,notification_status,"
                "review_priority:decision_evidence->review_priority")
REVIEW_BUDGET_SECONDS = 300
DETAIL_DELAY_SECONDS = 2.5
TELEGRAM_SAFE_LENGTH = 3900


def pending_reviews():
    _check_config()
    def fetch(filters, order, limit=MAX_PER_RUN):
        response = _request("GET", params={
            "select": QUEUE_FIELDS, **filters, "order": order,
            "limit": str(limit),
        })
        if response.status_code != 200:
            raise RuntimeError("Review queue request failed")
        return response.json()

    # Fresh opportunities must not sit behind already-delivered legacy digests.
    new_filters = {
        "status": "like.review_required*",
        "sent_to_telegram": "eq.false",
        "or": "(notification_status.is.null,notification_status.not.in.(claimed,delivered,uncertain,suppressed))",
    }
    ranked = fetch(new_filters,
                   "decision_evidence->review_priority->base.desc.nullslast,first_seen_at.desc,id.desc",
                   CANDIDATE_POOL)
    waiting = fetch(new_filters, "first_seen_at.asc,id.asc")
    # Two dedicated waiting slots prevent unknown/low-priority jobs starving.
    ranked_keys = {(row["source"], row["job_id"]) for row in ranked}
    ranked = prioritize(ranked + [row for row in waiting
                                  if (row["source"], row["job_id"]) not in ranked_keys])
    head = ranked[:NEW_JOB_SLOTS - WAITING_JOB_SLOTS]
    head_keys = {(row["source"], row["job_id"]) for row in head}
    oldest = [row for row in waiting if (row["source"], row["job_id"]) not in head_keys][:WAITING_JOB_SLOTS]
    selected_keys = head_keys | {(row["source"], row["job_id"]) for row in oldest}
    new_jobs = head + oldest + [row for row in ranked
                               if (row["source"], row["job_id"]) not in selected_keys]
    historical_jobs = fetch({
        "and": "(or(status.like.review_required*,status.like.review_digest_sent*),or(sent_to_telegram.eq.true,status.like.review_digest_sent*,notification_status.in.(claimed,delivered,uncertain,suppressed)))",
    }, "id.asc")
    historical_slots = MAX_PER_RUN - NEW_JOB_SLOTS
    candidates = (new_jobs[:NEW_JOB_SLOTS] + historical_jobs[:historical_slots]
                  + new_jobs[NEW_JOB_SLOTS:] + historical_jobs[historical_slots:])
    rows, seen = [], set()
    for row in candidates:
        key = (row["source"], str(row["job_id"]))
        if key not in seen:
            rows.append(row)
            seen.add(key)
        if len(rows) == MAX_PER_RUN:
            break
    return rows


def fresh_details(row):
    if row["source"] == "alten":
        from alten_monitor import fetch_details
        with requests.Session() as session:
            details = fetch_details(session, row)
        details["date_posted"] = details["posted_at"]
        return details
    if row["source"] == "linkedin":
        from linkedin_monitor import get_job_details
        from public_sources_monitor import extract_sections
        details = get_job_details(row["job_id"])
        if details and details.get("description_html"):
            # Independent paragraph-aware extraction for the second pass.
            sections = extract_sections(details["description_html"])
            for key in ("requirements", "tasks"):
                if not details.get(key) and sections.get(key):
                    details[key] = sections[key]
        return details
    if row["source"] == "bmw":
        from bmw_monitor import get_job_details
        return get_job_details(row["url"])
    if row["source"] in {"stepstone", "indeed"}:
        from public_sources_monitor import get_details
        return get_details(row)
    return None


def review(row):
    excluded = excluded_title_reason(row.get("title"))
    if excluded:
        return "reject", {"decision": "reject", "stage": "second_review", "reason": excluded}, None
    if row["source"] == "alten":
        from alten_monitor import assess
        freshness = assess({**row, "posted_at": row.get("posted_at") or "", "description": ""})
        if freshness["reason"] in {"older_than_age_limit", "future_publication_date", "unknown_publication_date"}:
            return "reject", {"decision": "reject", "stage": "second_review", "reason": freshness["reason"]}, None
    try:
        details = fresh_details(row)
    except (requests.RequestException, ValueError):
        details = None
    if row["source"] == "alten" and details:
        from alten_monitor import assess
        freshness = assess({**details, "description": ""})
        if freshness["reason"] in {"older_than_age_limit", "future_publication_date", "unknown_publication_date"}:
            return "reject", {"decision": "reject", "stage": "second_review", "reason": freshness["reason"]}, None
    if not details or not (details.get("description") or details.get("description_text")):
        # The compact queue deliberately omits large descriptions. Load the
        # old evidence only on this failure path; a failed read must not erase
        # the last successful description or bypass saved keyword exclusions.
        if isinstance(row.get("decision_evidence"), dict):
            stored = row["decision_evidence"]
        else:
            stored = (get_job_record(row["source"], row["job_id"]) or {}).get("decision_evidence") or {}
        reason = keyword_block_reason(stored.get("description"), *(stored.get("requirements") or ()),
                                   *(stored.get("tasks") or ()))
        reason = reason or screen_job(row.get('title', '') or stored.get('title', ''),
            stored.get('description', ''), stored.get('requirements') or (),
            stored.get('tasks') or ())['reject_reason']
        if reason:
            return "reject", {**stored, "decision": "reject", "stage": "second_review",
                              "reason": reason}, None
        return "manual", {**stored, "decision": "manual", "stage": "second_review",
                          "fresh_description_available": False,
                          "reason": "fresh job description unavailable; cannot verify requirements"}, None
    result = evaluate_details(row, details)
    if row["source"] == "alten":
        result[1]["requisition_id"] = details.get("requisition_id", "")
    return result


def build_digest(rows):
    """Offline preview; delivery is reserved per individual job."""
    message, included = "Job Radar — reviewed opportunities\n", []
    for row in rows:
        chunk = "\n• " + str(row.get("title") or "Unknown role")[:100]
        chunk += "\n" + str(row.get("company") or "Unknown company")[:60]
        chunk += "\n" + str(row.get("url") or "")[:300] + "\n"
        if len(message + chunk) > TELEGRAM_SAFE_LENGTH:
            break
        message += chunk
        included.append(row)
    return message, included


def send_telegram(message):
    token, chat = os.getenv("BOT_TOKEN"), os.getenv("CHAT_ID")
    if not token or not chat:
        raise RuntimeError("Missing Telegram configuration for reviewed job")
    response = requests.post(
        "https://api.telegram.org/bot" + token + "/sendMessage",
        data={"chat_id": chat, "text": message, "reply_markup": getattr(message, "reply_markup", None), "disable_web_page_preview": True},
        timeout=20,
    )
    response.raise_for_status()
    return response.json().get("ok") is True


def main():
    rows = pending_reviews()
    if not rows:
        print("Review queue empty; no Telegram digest needed.")
        return
    started = time.monotonic()
    processed = 0
    for index, row in enumerate(rows):
        if time.monotonic() - started >= REVIEW_BUDGET_SECONDS:
            print("Review time budget reached; remaining jobs stay queued for the next run.")
            break
        if index:
            time.sleep(DETAIL_DELAY_SECONDS)
        decision, evidence, score = review(row)
        record_decision(row["source"], row["job_id"], decision, score, evidence)
        processed += 1
        print("Second review:", row["source"], row["job_id"], decision, evidence["reason"])
        if decision == "reject":
            update_job(row["source"], row["job_id"], match_score=score,
                       status="rejected_review@" + MATCHER_REVISION)
            continue
        notification_job = {**row, "title": evidence.get("title") or row.get("title", ""),
                            "location": evidence.get("location") or row.get("location", ""),
                            "description": evidence.get("description", ""), "_decision_evidence": evidence}
        blocked = delivery_block_reason(notification_job)
        if blocked:
            update_job(row["source"], row["job_id"], match_score=score,
                       status="location_review_hold@" + MATCHER_REVISION)
            print("Held for location verification; no Telegram:", row["source"], row["job_id"], blocked)
            continue
        label = "✅ APPLY" if decision == "apply" else "⚠️ MANUAL REVIEW"
        message = label + (f" — {score}%" if score is not None else "")
        message += "\n" + str(row.get("title", "")) + "\n" + str(row.get("company", ""))
        message += "\n" + evidence["reason"] + "\n" + str(row.get("url", ""))
        notify_job_once(notification_job, message, send_telegram)
        update_job(row["source"], row["job_id"], match_score=score,
                   status=("apply" if decision == "apply" else "manual_review") + "@" + MATCHER_REVISION)
    from scripts.trial_metrics import record_counts
    record_counts(queue_selected=len(rows), reviewed=processed)
    print(f"Review batch completed: {processed}/{len(rows)} jobs evaluated.")


if __name__ == "__main__":
    from scripts.trial_metrics import start
    start()
    main()
