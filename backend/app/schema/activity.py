"""Activity database (data/activity.xlsx): users, organizations and what they do.

Passwords are never stored here. Auth secrets live in the app's auth store
(Amazon Cognito after Phase 6). IP addresses are stored only as salted hashes.
"""

from __future__ import annotations

from datetime import datetime

from .base import SheetModel, col


class Organization(SheetModel):
    SHEET = "Organizations"
    WORKBOOK = "activity"
    DESCRIPTION = "Member organizations."
    ID_FIELD = "org_id"
    ID_PREFIX = "ORG-"

    org_id: str = col("Stable ID.", required=True)
    name: str = col("Organization name.", required=True)
    facility_type_id: str | None = col("Facility type (see content FacilityTypes).")
    bed_size_band: str | None = col("Bed-size band.", lookup="bed_size_band")
    ownership: str | None = col("Ownership.", lookup="ownership")
    state: str | None = col("State.", lookup="jurisdiction")
    city: str | None = col("City.")
    system_affiliation: str | None = col("Parent health system.")
    ccn: str | None = col("CMS Certification Number of the hospital; links its peer benchmarks.",
                          example="450358")
    membership_status: str | None = col("Membership.", lookup="membership_status")
    joined_at: datetime | None = col("Joined.")


class User(SheetModel):
    SHEET = "Users"
    WORKBOOK = "activity"
    DESCRIPTION = "One row per person. user_id is a UUID and is never reused."
    ID_FIELD = "user_id"
    ID_UUID = True

    user_id: str = col("UUID.", required=True)
    org_id: str | None = col("Organization.")
    first_name: str | None = col("First name.")
    last_name: str | None = col("Last name.")
    email: str | None = col("Sign-in email.")
    job_title: str | None = col("Job title.")
    role_id: str | None = col("Role (see content Roles).")
    seniority: str | None = col("Seniority.", lookup="seniority")
    state: str | None = col("State.", lookup="jurisdiction")
    preferred_topics: str | None = col("Topic IDs followed, semicolon separated.")
    preferred_types: str | None = col("Resource type IDs preferred.")
    followed_states: str | None = col("Extra states followed, semicolon separated.")
    email_digest: str | None = col("Digest frequency.", lookup="email_digest")
    alert_channels: str | None = col("in_app; email.")
    timezone: str | None = col("IANA time zone.", example="America/Chicago")
    onboarding_state: str | None = col("First-steps progress.", lookup="onboarding_state")
    consent_tracking: bool | None = col("Agreed to activity tracking.")
    consent_at: datetime | None = col("When consent was given or changed.")
    is_admin: bool | None = col("Can use the admin console.")
    last_login_at: datetime | None = col("Previous sign-in (drives 'New since your last visit').")
    status: str | None = col("Account state.", lookup="user_status")


class Login(SheetModel):
    SHEET = "Logins"
    WORKBOOK = "activity"
    DESCRIPTION = "Every sign-in attempt. No passwords, ever."
    ID_FIELD = "login_id"
    ID_PREFIX = "LGN-"

    login_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User (blank if unknown email).")
    timestamp: datetime | None = col("When.")
    method: str | None = col("Sign-in method.", lookup="login_method")
    success: bool | None = col("Succeeded.")
    failure_reason: str | None = col("Why it failed.", lookup="login_failure_reason")
    ip_hash: str | None = col("Salted hash of the IP address.")
    user_agent_family: str | None = col("Browser family.", example="Edge")
    device_type: str | None = col("Device.", lookup="device_type")
    region: str | None = col("Country/region from IP.")


class Session(SheetModel):
    SHEET = "Sessions"
    WORKBOOK = "activity"
    DESCRIPTION = "One row per visit."
    ID_FIELD = "session_id"
    ID_PREFIX = "SES-"

    session_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    login_id: str | None = col("Sign-in that started it.")
    started_at: datetime | None = col("Start.")
    ended_at: datetime | None = col("End.")
    duration_sec: int | None = col("Length in seconds.")
    pages_viewed: int | None = col("Pages viewed.")
    entry_page: str | None = col("First page.")
    device_type: str | None = col("Device.", lookup="device_type")


class ActivityEvent(SheetModel):
    SHEET = "ActivityEvents"
    WORKBOOK = "activity"
    DESCRIPTION = "Clickstream: one row per user action."
    ID_FIELD = "event_id"
    ID_PREFIX = "ACT-"

    event_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    session_id: str | None = col("Session.")
    timestamp: datetime | None = col("When.")
    event_type: str = col("What happened.", required=True, lookup="activity_event_type")
    object_type: str | None = col("What it happened to.", lookup="object_type")
    object_id: str | None = col("ID of that object.")
    page: str | None = col("Page path.")
    referrer_component: str | None = col("Where the click came from.", lookup="referrer_component")
    position_in_list: int | None = col("Rank position clicked.")
    dwell_sec: int | None = col("Seconds on the item.")
    scroll_depth_pct: int | None = col("How far they scrolled.")
    metadata_json: str | None = col("Extra details as JSON.")


class Query(SheetModel):
    SHEET = "Queries"
    WORKBOOK = "activity"
    DESCRIPTION = "Every library search."
    ID_FIELD = "query_id"
    ID_PREFIX = "QRY-"

    query_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    session_id: str | None = col("Session.")
    timestamp: datetime | None = col("When.")
    query_text: str | None = col("What they typed.")
    filters_json: str | None = col("Filters as JSON.")
    result_count: int | None = col("Results returned.")
    top_result_ids: str | None = col("First 10 result IDs.")
    clicked_result_ids: str | None = col("Results clicked.")
    zero_results: bool | None = col("Nothing found (content gap).")
    escalated_to_llm: bool | None = col("Sent to the research assistant.")


class LLMSearchRequest(SheetModel):
    SHEET = "LLMSearchRequests"
    WORKBOOK = "activity"
    DESCRIPTION = "Questions sent to the research assistant (LLM web search)."
    ID_FIELD = "request_id"
    ID_PREFIX = "LLM-"

    request_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    query_id: str | None = col("Search it came from.")
    timestamp: datetime | None = col("When.")
    question: str | None = col("The question.")
    scope: str | None = col("Jurisdiction/topics/date range as JSON.")
    status: str | None = col("Progress.", lookup="llm_status")
    model: str | None = col("Model used.")
    sources_found: int | None = col("Citations returned.")
    sources_saved: int | None = col("Citations saved to the library.")
    answer_summary: str | None = col("Short answer.")
    tokens_in: int | None = col("Input tokens.")
    tokens_out: int | None = col("Output tokens.")
    cost_usd: float | None = col("Cost.")
    user_rating: str | None = col("Thumbs up/down.", lookup="feedback_rating")


class SavedItem(SheetModel):
    SHEET = "SavedItems"
    WORKBOOK = "activity"
    DESCRIPTION = "Items a user saved, optionally into a collection."

    user_id: str = col("User.", required=True)
    object_type: str = col("What was saved.", required=True, lookup="object_type")
    object_id: str = col("Its ID.", required=True)
    collection_id: str | None = col("Collection.")
    saved_at: datetime | None = col("When.")
    note: str | None = col("User's note.")


class Collection(SheetModel):
    SHEET = "Collections"
    WORKBOOK = "activity"
    DESCRIPTION = "Named reading lists."
    ID_FIELD = "collection_id"
    ID_PREFIX = "COL-"

    collection_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("Owner.")
    name: str | None = col("List name.")
    shared_with_org: bool | None = col("Visible to colleagues.")


class SavedSearch(SheetModel):
    SHEET = "SavedSearches"
    WORKBOOK = "activity"
    DESCRIPTION = "Saved searches and alerts."
    ID_FIELD = "saved_search_id"
    ID_PREFIX = "SS-"

    saved_search_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    name: str | None = col("Display name.")
    query_text: str | None = col("Search words.")
    filters_json: str | None = col("Filters as JSON.")
    alert_frequency: str | None = col("How often to alert.", lookup="alert_frequency")
    last_sent_at: datetime | None = col("Last alert sent.")


class Notification(SheetModel):
    SHEET = "Notifications"
    WORKBOOK = "activity"
    DESCRIPTION = "In-app and email notifications."
    ID_FIELD = "notification_id"
    ID_PREFIX = "NTF-"

    notification_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    type: str | None = col("Kind.", lookup="notification_type")
    object_type: str | None = col("Related object type.", lookup="object_type")
    object_id: str | None = col("Related object.")
    message: str | None = col("Text shown.")
    channel: str | None = col("In app or email.", lookup="channel")
    read_at: datetime | None = col("When read.")


class EventRegistration(SheetModel):
    SHEET = "EventRegistrations"
    WORKBOOK = "activity"
    DESCRIPTION = "Event sign-ups."
    ID_FIELD = "registration_id"
    ID_PREFIX = "REG-"

    registration_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    event_id: str | None = col("Event (see content Events).")
    registered_at: datetime | None = col("When.")
    status: str | None = col("Status.", lookup="registration_status")
    calendar_sent: bool | None = col("Calendar invite sent.")


class AnalysisRequest(SheetModel):
    SHEET = "AnalysisRequests"
    WORKBOOK = "activity"
    DESCRIPTION = "Custom analysis requests to analysts."
    ID_FIELD = "request_id"
    ID_PREFIX = "AR-"
    ID_WIDTH = 4

    request_id: str = col("Stable ID.", required=True, example="AR-0001")
    user_id: str | None = col("User.")
    org_id: str | None = col("Organization.")
    question: str | None = col("What they asked.")
    category: str | None = col("Category.", lookup="report_category")
    status: str | None = col("Progress.", lookup="analysis_status")
    assigned_to: str | None = col("Analyst.")
    delivered_at: datetime | None = col("When delivered.")
    deliverable_url: str | None = col("Link to the answer.")


class Feedback(SheetModel):
    SHEET = "Feedback"
    WORKBOOK = "activity"
    DESCRIPTION = "Thumbs up/down on items and answers."
    ID_FIELD = "feedback_id"
    ID_PREFIX = "FB-"

    feedback_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    object_type: str | None = col("What was rated.", lookup="object_type")
    object_id: str | None = col("Its ID.")
    rating: str | None = col("Up or down.", lookup="feedback_rating")
    reason: str | None = col("Why.", lookup="feedback_reason")
    comment: str | None = col("Free text.")
    timestamp: datetime | None = col("When.")


class QuoteRequest(SheetModel):
    SHEET = "QuoteRequests"
    WORKBOOK = "activity"
    DESCRIPTION = "Partner quote requests (feature flag partner_offers)."
    ID_FIELD = "quote_id"
    ID_PREFIX = "QR-"

    quote_id: str = col("Stable ID.", required=True)
    user_id: str | None = col("User.")
    offer_id: str | None = col("Offer (see content PartnerOffers).")
    message: str | None = col("User's message.")
    routed: bool | None = col("Sent to the partner.")
    routed_at: datetime | None = col("When sent.")


ACTIVITY_MODELS: list[type[SheetModel]] = [
    Organization, User, Login, Session, ActivityEvent, Query, LLMSearchRequest,
    SavedItem, Collection, SavedSearch, Notification, EventRegistration,
    AnalysisRequest, Feedback, QuoteRequest,
]
