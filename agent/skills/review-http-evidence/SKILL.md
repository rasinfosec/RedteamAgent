---
name: review-http-evidence
description: Review human-supplied sanitized HTTP history and response evidence.
---

# Review human-supplied sanitized HTTP history and response evidence.

Read only the supplied evidence. Match records to the explicit authorized URL; ignore unrelated traffic. Summarize observations about response headers, cookie attributes, caching, error disclosure and access-control evidence when available. Distinguish observations from hypotheses; absent evidence is not proof of a vulnerability. Do not send, replay or modify requests, retrieve remote resources, follow links, or ask for secrets. Omit cookies, credentials and private response bodies from reports.
