"""Starter reference data written into new workbooks (taxonomy from PLAN.md Section 3).
Editors can change these rows in Excel afterwards; IDs must stay stable.
"""

from __future__ import annotations

# (level-1 name, description, [level-2 names])
_TOPIC_TREE: list[tuple[str, str, list[str]]] = [
    ("Policy & Regulation", "Federal and state rules and payment policy.", [
        "CMS payment rules (IPPS, OPPS, PFS, post-acute)", "Price transparency",
        "Site-neutral payment", "340B", "Medicaid (DSH, directed payments, eligibility)",
        "No Surprises Act / IDR", "Interoperability & information blocking",
        "State legislation", "Certificate of need"]),
    ("Compliance & Legal", "Staying within the law and accreditation rules.", [
        "HIPAA privacy & security", "OIG work plan & advisory opinions",
        "Stark & Anti-Kickback", "False Claims Act settlements", "EMTALA",
        "Conditions of Participation", "Community benefit & Form 990",
        "Antitrust & mergers review"]),
    ("Finance & Revenue Cycle", "Margins, reimbursement and cost.", [
        "Margins & financial benchmarks", "Denials & prior authorization",
        "Coding updates (ICD-10, CPT, HCPCS)", "Cost reports", "Bond ratings & capital",
        "Supply-chain cost", "Payer contracting", "Medicare Advantage"]),
    ("Quality & Patient Safety", "Ratings, safety events and value programmes.", [
        "Star ratings & HCAHPS", "Readmissions & HAC penalties", "Value-based purchasing",
        "Sentinel events & safety alerts", "Leapfrog & public ratings"]),
    ("Cybersecurity & IT", "Threats, EHR and interoperability.", [
        "Ransomware & threat advisories", "HHS 405(d) practices", "EHR market",
        "TEFCA & data exchange", "Medical device security", "Vendor risk"]),
    ("AI & Innovation", "AI rules, tools and digital care.", [
        "AI governance & regulation", "FDA AI-enabled devices", "Ambient documentation",
        "Revenue-cycle automation", "Telehealth rules"]),
    ("Workforce", "Staffing, safety and pay.", [
        "Staffing ratios & shortages", "Workplace violence", "Burnout & retention",
        "Labour law & unions", "Visas & immigration", "Compensation data"]),
    ("Strategy, M&A & Governance", "Direction, deals and boards.", [
        "Mergers & affiliations", "Closures & service cuts", "Rural health strategy",
        "Board governance", "Leadership changes", "Strategic planning"]),
    ("Operations & Supply Chain", "Running the facility day to day.", [
        "Drug shortages", "Recalls", "Throughput & capacity", "Facilities & energy",
        "Emergency preparedness"]),
    ("Payers & Value-Based Care", "Payment models and payer policy.", [
        "ACOs (MSSP)", "CMMI models", "Medicare Advantage audits",
        "Commercial payer policy changes"]),
    ("Public Health & Emergency Preparedness", "Outbreaks, alerts and waivers.", [
        "Outbreaks & CDC guidance", "Hospital preparedness programme",
        "Disaster declarations & waivers"]),
    ("Marketing, Patient Experience & Community",
     "Growth, brand, reputation and community: what is working in healthcare marketing.", [
        "Patient acquisition", "Reputation & reviews", "Digital front door", "Brand",
        "Community health needs assessments", "Tracking technology & ad rules",
        "Health observance calendar",
        # added for the Marketing page (keep the order: IDs T12-08... must stay stable)
        "Trends & new approaches", "Success stories & case studies",
        "Marketing ROI & profitable growth", "AI & marketing technology",
        "Content, social media & video", "Service-line & physician referral marketing",
        "Ideas & inspiration", "Marketing conferences & awards",
        "Search, SEO & AI search visibility", "Recruitment & employer branding",
        "Consumer insights & research"]),
    ("Leadership & Professional Development", "Growing as a leader.", [
        "Leadership articles", "Certifications (FACHE, CHFP)", "Conferences",
        "Podcasts & books"]),
]


def topics() -> list[dict]:
    rows: list[dict] = []
    for i, (name, desc, children) in enumerate(_TOPIC_TREE, start=1):
        tid = f"T{i:02d}"
        rows.append(dict(topic_id=tid, name=name, parent_topic_id=None, level=1,
                         description=desc, display_order=i, active=True))
        for j, child in enumerate(children, start=1):
            rows.append(dict(topic_id=f"{tid}-{j:02d}", name=child, parent_topic_id=tid,
                             level=2, display_order=j, active=True))
    return rows


_RESOURCE_TYPES = [
    ("Article", "News"), ("News release", "News"),
    ("Regulation - proposed rule", "Regulation"), ("Regulation - final rule", "Regulation"),
    ("Guidance / FAQ", "Guidance"), ("Enforcement action / settlement", "Regulation"),
    ("Advisory / alert", "Guidance"), ("Report / white paper", "Report"),
    ("Data set / benchmark", "Report"), ("Template / toolkit", "Tool"),
    ("Checklist", "Tool"), ("Webinar / event", "Event"), ("Podcast / video", "Media"),
    ("Court decision", "Regulation"), ("Legislation / bill", "Regulation"),
    ("Survey results", "Report"), ("Case study", "Report"), ("Glossary entry", "Tool"),
]


def resource_types() -> list[dict]:
    return [dict(resource_type_id=f"RT-{i:02d}", name=n, group=g, display_order=i)
            for i, (n, g) in enumerate(_RESOURCE_TYPES, start=1)]


_ROLES = [
    ("R-CEO", "CEO", "Chief executive", "T01;T03;T08;T07"),
    ("R-CFO", "CFO", "Chief financial officer", "T03;T10;T01"),
    ("R-COO", "COO", "Chief operating officer", "T09;T07;T04"),
    ("R-CNO", "CNO", "Chief nursing officer", "T04;T07"),
    ("R-CMO", "CMO", "Chief medical officer", "T04;T06;T11"),
    ("R-CIO", "CIO / CISO", "Technology and security leaders", "T05;T06"),
    ("R-COMP", "Compliance", "Compliance and legal officers", "T02;T01"),
    ("R-HR", "HR", "Human resources leaders", "T07"),
    ("R-MKT", "Marketing", "Marketing and patient experience", "T12"),
    ("R-MGR", "Manager", "Administrators and department managers", "T09;T07"),
    ("R-BOARD", "Board", "Board members and trustees", "T08;T03"),
]


def roles() -> list[dict]:
    return [dict(role_id=r, name=n, description=d, default_topics=t) for r, n, d, t in _ROLES]


_FACILITY_TYPES = [
    ("F-ACUTE", "Acute care hospital"), ("F-CAH", "Critical access hospital"),
    ("F-SYSTEM", "Health system"), ("F-AMC", "Academic medical center"),
    ("F-PHYS", "Physician group"), ("F-ASC", "Ambulatory surgery center"),
    ("F-FQHC", "FQHC / community clinic"), ("F-POST", "Post-acute / SNF"),
    ("F-HOME", "Home health / hospice"), ("F-BH", "Behavioural health"),
    ("F-PAYPROV", "Payer-provider"),
]


def facility_types() -> list[dict]:
    return [dict(facility_type_id=i, name=n) for i, n in _FACILITY_TYPES]


_GLOSSARY = [
    ("CMS", "Centers for Medicare & Medicaid Services", "Federal agency that runs Medicare and oversees Medicaid.", "T01"),
    ("IPPS", "Inpatient Prospective Payment System", "How Medicare pays hospitals for inpatient stays; updated by an annual rule.", "T01"),
    ("OPPS", "Outpatient Prospective Payment System", "How Medicare pays hospital outpatient services; updated yearly.", "T01"),
    ("PFS", "Physician Fee Schedule", "Medicare payment rates for clinician services.", "T01"),
    ("340B", "340B Drug Pricing Program", "Federal programme giving eligible providers discounted outpatient drugs.", "T01"),
    ("OIG", "Office of Inspector General (HHS)", "Audits and investigates fraud, waste and abuse in HHS programmes.", "T02"),
    ("AKS", "Anti-Kickback Statute", "Federal law against paying for patient referrals.", "T02"),
    ("EMTALA", "Emergency Medical Treatment and Labor Act", "Requires emergency screening and stabilization regardless of ability to pay.", "T02"),
    ("CoP", "Conditions of Participation", "CMS standards providers must meet to bill Medicare and Medicaid.", "T02"),
    ("HCAHPS", "Hospital Consumer Assessment of Healthcare Providers and Systems", "Standard patient-experience survey used in ratings and payment.", "T04"),
    ("HRRP", "Hospital Readmissions Reduction Program", "Medicare payment penalty for excess readmissions.", "T04"),
    ("TEFCA", "Trusted Exchange Framework and Common Agreement", "National framework for health information exchange.", "T05"),
    ("CMMI", "Center for Medicare and Medicaid Innovation", "CMS centre that tests new payment models.", "T10"),
    ("MSSP", "Medicare Shared Savings Program", "Medicare's main accountable care organization programme.", "T10"),
    ("CHNA", "Community Health Needs Assessment", "Assessment nonprofit hospitals must do every three years.", "T12"),
    ("IDR", "Independent Dispute Resolution", "No Surprises Act process for settling out-of-network payment disputes.", "T01"),
]


def glossary() -> list[dict]:
    return [dict(term_id=f"G-{i:03d}", acronym=a, term=t, definition=d, related_topic_id=tp)
            for i, (a, t, d, tp) in enumerate(_GLOSSARY, start=1)]


SEEDS: dict[str, callable] = {
    "Topics": topics,
    "ResourceTypes": resource_types,
    "Roles": roles,
    "FacilityTypes": facility_types,
    "Glossary": glossary,
}
