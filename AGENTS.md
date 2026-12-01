# Arash Job Radar maintenance

- The user requires no additional spending. Use existing accounts and their included/free allowances only.
- Do not add billable AI APIs, purchased credits, paid scraping/proxy providers, larger runners, paid services, or subscription upgrades.
- Keep GitHub Actions on standard hosted runners for this public repository. On an access/quota failure, stop or report the limitation; never switch to a paid fallback.
- Preserve Arash's job criteria, existing Telegram bot and permanent notification history. A repeated source/job ID must not create a second alert.
- Text exports cover consecutive 12-hour windows ending at 11:30 and 23:30 Europe/Berlin and use saved descriptions. They must not fetch source websites or invoke an AI API.
- Never erase saved description evidence just because a later source fetch fails. Missing/stale text must be labelled, not invented.
- Test behavior before deploying and keep changes easy to revert without clearing history.
