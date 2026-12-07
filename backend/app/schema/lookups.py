"""Closed lists of allowed values. Each becomes a column on the _Lookups sheet,
a named range (lk_<name>) and a dropdown on every column that uses it.

Add a value here, rebuild the workbooks, and the dropdowns update everywhere.
"""

US_STATES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL",
    "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE",
    "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "PR", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
]

LOOKUPS: dict[str, list[str]] = {
    "yes_no": ["Y", "N"],
    # --- sources -------------------------------------------------------------
    "source_collection_method": ["rss", "api", "sitemap", "page", "newsletter", "manual"],
    "frequency": ["hourly", "every_2_hours", "daily", "weekly", "monthly", "manual"],
    "publisher_type": [
        "gov", "accreditor", "association", "research", "trade", "vendor", "other",
    ],
    "access": ["free", "registration", "paywall"],
    "candidate_status": ["pending", "approved", "rejected"],
    "check_status": [
        "ok",            # a feed, API or sitemap works and robots.txt allows it
        "page_only",     # site reachable but no feed/API/sitemap; needs a page collector
        "blocked",       # site refuses automated requests (403/401/429) - collect manually
        "robots_disallow",
        "not_found",
        "error",
        "manual",        # newsletter or paywalled; never fetched automatically
    ],
    # --- resources -----------------------------------------------------------
    "item_collection_method": [
        "rss", "api", "sitemap", "page", "llm_discovery", "llm_user_search", "manual",
    ],
    "impact": ["High", "Medium", "Low"],
    "jurisdiction": ["US-Federal", "International", *[f"US-{s}" for s in US_STATES]],
    "review_status": ["pending", "approved", "edited", "rejected"],
    "synopsis_basis": ["full_text", "abstract_only", "title_only"],
    "relevance": ["primary", "secondary"],
    "assigned_by": ["rule", "llm", "editor", "llm_search"],
    "resource_group": ["News", "Regulation", "Guidance", "Report", "Tool", "Event", "Media"],
    # --- policy, deadlines, events --------------------------------------------
    "policy_status": [
        "Proposed", "Comment period open", "Final", "Effective", "Withdrawn", "Litigation",
    ],
    "rule_stage": ["proposed", "interim_final", "final", "guidance", "notice"],
    "deadline_type": ["comment", "effective", "compliance", "reporting", "registration", "other"],
    "event_kind": ["webinar", "workshop", "conference", "forum", "podcast", "other"],
    "event_format": ["online", "in_person", "hybrid"],
    "cost": ["free", "paid", "members_only"],
    "report_category": ["financial", "quality", "technology", "workforce", "operations"],
    # --- ingest runs -----------------------------------------------------------
    "run_type": ["daily", "priority", "backfill", "manual"],
    "run_status": ["running", "success", "partial", "failed"],
    "catalogue_dimension": ["resource_type", "topic", "source", "role", "facility_type"],
    # --- organizations and users -------------------------------------------------
    "bed_size_band": ["<25", "25-99", "100-199", "200-399", "400+", "n/a"],
    "ownership": ["nonprofit", "for_profit", "public", "government", "other"],
    "membership_status": ["prospect", "trial", "active", "lapsed", "cancelled"],
    "seniority": ["c_suite", "vp", "director", "manager", "board", "other"],
    "email_digest": ["daily", "weekly", "off"],
    "user_status": ["active", "suspended", "deleted"],
    "onboarding_state": ["new", "emails_chosen", "event_registered", "community_joined", "done", "dismissed"],
    "login_method": ["password", "magic_link", "sso"],
    "login_failure_reason": ["", "bad_password", "unknown_user", "locked", "expired_link", "sso_error"],
    "device_type": ["desktop", "tablet", "mobile", "other"],
    # --- activity ---------------------------------------------------------------
    "activity_event_type": [
        "login", "logout", "page_view", "briefing_view", "resource_open",
        "resource_outbound_click", "resource_read_complete", "search",
        "search_result_click", "filter_change", "llm_search_request", "llm_result_open",
        "save_item", "unsave_item", "share_item", "export_brief", "feedback",
        "event_register", "calendar_download", "alert_create", "notification_open",
        "onboarding_step_complete", "preference_change", "quote_request",
        "analysis_request",
    ],
    "object_type": [
        "resource", "policy", "event", "deadline", "report", "query", "offer",
        "collection", "page", "notification",
    ],
    "referrer_component": [
        "briefing", "search", "alert", "email", "related", "library", "policy_watch",
        "events", "calendar", "collection", "direct",
    ],
    "llm_status": ["queued", "running", "done", "failed"],
    "alert_frequency": ["instant", "daily", "weekly", "off"],
    "notification_type": [
        "policy_alert", "deadline", "event_confirmation", "research_done", "reply",
        "item_changed", "saved_search",
    ],
    "channel": ["in_app", "email"],
    "registration_status": ["registered", "cancelled", "attended", "no_show"],
    "analysis_status": ["Received", "In review", "In progress", "Delivered", "Closed"],
    "feedback_rating": ["up", "down"],
    "feedback_reason": ["", "great", "not_relevant", "outdated", "wrong", "too_long"],
}
