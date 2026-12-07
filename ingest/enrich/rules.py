"""Rule-based enrichment: works with no API key, costs nothing, and is the safety net
when the model is unavailable or declines. Results are marked for editor review."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

from .schema import Enrichment, Taxonomy

# Extra trigger words per level-1 topic (topic and sub-topic names are added automatically).
TOPIC_WORDS: dict[str, list[str]] = {
    "T01": ["cms", "medicare", "medicaid", "proposed rule", "final rule", "rulemaking", "340b",
            "price transparency", "site-neutral", "legislation", "congress", "bill", "regulation"],
    "T02": ["hipaa", "oig", "false claims", "settlement", "fraud", "kickback", "stark", "emtala",
            "compliance", "enforcement", "indictment", "plea", "conditions of participation"],
    "T03": ["margin", "revenue", "reimbursement", "denial", "prior authorization", "cost report",
            "payment rate", "bond", "credit rating", "financial", "billing", "coding", "budget"],
    "T04": ["patient safety", "quality", "star rating", "readmission", "hcahps", "sentinel",
            "infection", "leapfrog", "medication error", "accreditation"],
    "T05": ["ransomware", "cyber", "vulnerab", "cve-", "breach", "hack", "phishing", "ehr", "epic",
            "interoperab", "tefca", "exploit", "malware"],
    "T06": ["artificial intelligence", " ai ", "ai-", "machine learning", "generative", "llm",
            "ambient", "automation", "algorithm", "digital health", "telehealth"],
    "T07": ["nurse", "nursing", "staffing", "workforce", "labor", "union", "burnout", "physician shortage",
            "residency", "layoff", "hiring", "wage", "workplace violence", "strike"],
    "T08": ["merger", "acquire", "acquisition", "affiliat", "closure", "close ", "ceo", "board",
            "strategy", "rural hospital", "partnership", "joint venture", "deal"],
    "T09": ["shortage", "recall", "supply chain", "supplies", "capacity", "throughput", "facility",
            "emergency preparedness", "construction"],
    "T10": ["medicare advantage", "aco", "value-based", "payer", "insurer", "health plan",
            "cmmi", "innovation center", "bundled", "shared savings"],
    "T11": ["outbreak", "measles", "influenza", "flu", "covid", "vaccine", "cdc", "public health",
            "disaster", "hurricane", "wildfire", "pandemic", "mmwr"],
    "T12": ["marketing", "patient experience", "brand", "reputation", "advertising", "consumer",
            "community health needs", "pixel", "tracking technolog", "awareness month", "survey"],
    "T13": ["leadership", "leader", "executive", "ceo", "cfo", "governance", "culture", "career",
            "fache", "podcast", "conference"],
}

STOP = {"and", "the", "for", "with", "from", "rules", "updates", "other", "your", "data", "care"}

TYPE_BY_HINT = {"Advisory / alert", "Regulation - final rule", "Regulation - proposed rule",
                "Legislation / bill", "Data set / benchmark"}

HIGH_WORDS = re.compile(r"ransomware|class i\b|final rule|finaliz|effective january 1|data breach", re.I)
PROVIDER_WORDS = re.compile(r"medicare|medicaid|hospital|health care provider|healthcare provider|"
                            r"physician|hipaa|340b|nursing facilit|health system|clinic", re.I)
ROUTINE_NOTICE = re.compile(
    r"information collection|paperwork reduction|privacy act of 1974|system of records|"
    r"meeting of the|advisory committee; notice of meeting|notice of closed meeting|"
    r"submission for omb review|request for nominations|delegation of authority|"
    r"statement of organization, functions", re.I)


def _keyword_index(tax: Taxonomy) -> dict[str, list[re.Pattern]]:
    """Words from topic names match as whole words; the curated TOPIC_WORDS may be stems."""
    index: dict[str, list[re.Pattern]] = {}
    for tid, name in tax.topics.items():
        words = list(tax.topic_synonyms.get(tid, []))
        for group in re.findall(r"\(([^)]+)\)", name):                       # acronyms in ( )
            words += [w.strip() for w in group.split(",")]
        words += [w for w in re.split(r"[^a-z0-9&-]+", name.lower()) if len(w) > 4 and w not in STOP]
        index[tid] = [re.compile(rf"\b{re.escape(w.lower())}\b") for w in words
                      if len(w.strip()) >= 3 and not w.strip().isdigit()]
    for tid, words in TOPIC_WORDS.items():
        index.setdefault(tid, []).extend(re.compile(re.escape(w)) for w in words)
    return index


def _date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


class RuleEnricher:
    name = "rules-v1"

    def __init__(self, taxonomy: Taxonomy):
        self.tax = taxonomy
        self.index = _keyword_index(taxonomy)

    def enrich(self, item: dict[str, Any], source: Any) -> Enrichment:
        title = item.get("title") or ""
        summary = item.get("summary") or ""
        text = f" {title} {summary} ".lower()
        extra = item.get("extra") or {}

        # topics: keyword hits, else the source's usual topics
        scores = {tid: sum(1 for w in words if w.search(text)) for tid, words in self.index.items()}
        hits = [t for t, s in sorted(scores.items(), key=lambda kv: -kv[1]) if s > 0][:4]
        if not hits and source is not None and source.topics_hint:
            hits = [t.strip() for t in source.topics_hint.split(";") if t.strip()][:2]

        doc_type = extra.get("document_type")
        type_hint = item.get("type_hint")
        rtype = type_hint if type_hint in self.tax.resource_types else None
        if rtype is None:
            ptype = getattr(source, "publisher_type", None)
            rtype = "News release" if ptype in ("gov", "accreditor", "association") else "Article"
            if extra.get("file") == "pdf":
                rtype = "Report / white paper"

        comment = _date(extra.get("comment_deadline"))
        effective = _date(extra.get("effective_date"))
        today = datetime.now(timezone.utc).date()
        status = None
        if rtype == "Regulation - proposed rule" or doc_type == "Proposed Rule":
            status = "Comment period open" if comment and comment >= today else "Proposed"
        elif rtype == "Regulation - final rule" or doc_type == "Rule":
            status = "Effective" if effective and effective <= today else "Final"

        impact, reason = self._impact(title, summary, rtype, status, extra, source)
        relevant = not ROUTINE_NOTICE.search(title)

        synopsis_src = summary or title
        basis = "abstract_only" if summary else "title_only"
        return self.tax.clean(Enrichment(
            is_relevant=relevant,
            synopsis=synopsis_src,
            key_points=[],
            what_to_do=self._what_to_do(rtype, status, comment, effective, extra),
            resource_type=rtype,
            topic_ids=hits,
            jurisdiction="US-Federal" if getattr(source, "publisher_type", None) == "gov" else None,
            impact=impact, impact_reason=reason, status=status,
            comment_deadline=comment, effective_date=effective,
            reading_time_min=max(1, round(len((summary or title).split()) / 200)) if summary else None,
            confidence=0.3, model=self.name, basis=basis))

    @staticmethod
    def _impact(title, summary, rtype, status, extra, source) -> tuple[str, str]:
        text = f"{title} {summary}"
        if ROUTINE_NOTICE.search(title):
            return "Low", "Routine administrative notice."
        provider = bool(PROVIDER_WORDS.search(text))
        if status == "Comment period open":
            return (("High", "Proposed rule affecting providers, open for comment.") if provider
                    else ("Medium", "Proposed rule open for comment; provider impact unclear."))
        if rtype == "Regulation - final rule" and provider:
            return "High", "Final rule affecting payment or providers."
        if extra.get("ransomware_use") == "Known" or extra.get("classification") == "Class I":
            return "High", "Serious safety or security risk."
        if extra.get("cve"):
            return "Medium", "Actively exploited software flaw; check whether you run this product."
        if HIGH_WORDS.search(text):
            return "High", "Wording signals a significant or urgent change."
        if rtype in ("Regulation - proposed rule", "Regulation - final rule", "Guidance / FAQ",
                     "Advisory / alert", "Legislation / bill"):
            return "Medium", "Regulatory or safety item."
        if getattr(source, "authority_score", 0) and source.authority_score >= 5:
            return "Medium", "From an authoritative government or standards source."
        return "Low", "General news or analysis."

    @staticmethod
    def _what_to_do(rtype, status, comment, effective, extra) -> str | None:
        docket = (extra.get("docket_ids") or [extra.get("docket_id")] or [None])[0]
        if docket:
            docket = re.sub(r"^docket\s*(no\.?|number)?\s*", "", docket, flags=re.I).strip()
        if status == "Comment period open" and comment:
            return f"Review and submit comments by {comment:%b %d, %Y}" + (f" (docket {docket})." if docket else ".")
        if status in ("Final", "Effective") and effective:
            return f"Confirm your organization is ready for the {effective:%b %d, %Y} effective date."
        if extra.get("cve"):
            return (f"Ask IT to check for {extra.get('vendor')} {extra.get('product')} and patch"
                    + (f" (federal deadline {extra['federal_due_date']})." if extra.get("federal_due_date") else "."))
        if rtype == "Advisory / alert" and (extra.get("recall_number") or extra.get("res_event_number")):
            return "Have pharmacy or supply chain check inventory for the recalled product."
        return None
