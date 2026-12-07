"""Collectors for public government APIs. Each one asks the API only for items
since the last successful run, follows its paging, and maps the reply to RawItems
with the useful structured facts (dockets, deadlines, recall class...) in `extra`."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from app.schema.content import Source

from ..source_check import dig, fill_keys
from ..text import clean_text, parse_any_date
from .base import CollectError, Collector, RawItem, RecordingClient


def with_params(url: str, params: list[tuple[str, Any]], replace: set[str] | None = None) -> str:
    """Add query parameters; keys in `replace` (or being added) drop old values first."""
    p = urlsplit(url)
    drop = set(replace or ()) | {k for k, _ in params}
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k not in drop]
    query += [(k, str(v)) for k, v in params]
    return urlunsplit((p.scheme, p.netloc, p.path,
                       urlencode(query, safe="[]:$',", quote_via=quote), ""))


def get_json(client: RecordingClient, url: str, what: str, ok_statuses: tuple[int, ...] = ()) -> Any:
    resp = client.get(url)
    Collector.require_ok(resp, what, ok_statuses)
    if not resp.ok:
        return None
    try:
        return json.loads(resp.content)
    except ValueError as e:
        raise CollectError(f"{what}: reply is not JSON") from e


def _iso_day(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%d")


class FederalRegisterCollector(Collector):
    method = "api"
    max_pages = 20
    FIELDS = ["title", "type", "abstract", "html_url", "publication_date", "comments_close_on",
              "effective_on", "docket_ids", "agencies", "document_number", "action",
              "regulation_id_numbers", "significant"]
    TYPES = {"Rule": "Regulation - final rule", "Proposed Rule": "Regulation - proposed rule"}

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        url = with_params(source.api_endpoint,
                          [("per_page", 100), ("order", "newest"),
                           ("conditions[publication_date][gte]", _iso_day(since))]
                          + [("fields[]", f) for f in self.FIELDS])
        items: list[RawItem] = []
        for _ in range(self.max_pages):
            data = get_json(client, url, "Federal Register API")
            for r in data.get("results", []):
                items.append(self.item(
                    source, title=clean_text(r.get("title"), 500) or r.get("document_number"),
                    url=r.get("html_url"), published_at=parse_any_date(r.get("publication_date")),
                    summary=clean_text(r.get("abstract"), 2000),
                    type_hint=self.TYPES.get(r.get("type")), fetched_url=url,
                    extra={
                        "document_type": r.get("type"),
                        "document_number": r.get("document_number"),
                        "agencies": [a.get("name") for a in r.get("agencies") or [] if a.get("name")],
                        "docket_ids": r.get("docket_ids") or [],
                        "rin": r.get("regulation_id_numbers") or [],
                        "action": r.get("action"),
                        "comment_deadline": r.get("comments_close_on"),
                        "effective_date": r.get("effective_on"),
                        "significant": r.get("significant"),
                    }))
            url = data.get("next_page_url")
            if not url:
                break
        return items


class RegulationsGovCollector(Collector):
    method = "api"
    max_pages = 5
    TYPES = {"Rule": "Regulation - final rule", "Proposed Rule": "Regulation - proposed rule"}

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        items: list[RawItem] = []
        for page in range(1, self.max_pages + 1):
            url = with_params(fill_keys(source.api_endpoint),
                              [("filter[postedDate][ge]", _iso_day(since)), ("sort", "-postedDate"),
                               ("page[size]", 100), ("page[number]", page)])
            data = get_json(client, url, "Regulations.gov API")
            for d in data.get("data", []):
                a = d.get("attributes", {})
                items.append(self.item(
                    source, title=clean_text(a.get("title"), 500) or d.get("id"),
                    url=f"https://www.regulations.gov/document/{d.get('id')}",
                    published_at=parse_any_date(a.get("postedDate")),
                    type_hint=self.TYPES.get(a.get("documentType")), fetched_url=url,
                    extra={"document_type": a.get("documentType"), "docket_id": a.get("docketId"),
                           "agency": a.get("agencyId"),
                           "comment_deadline": (a.get("commentEndDate") or "")[:10] or None,
                           "open_for_comment": a.get("openForComment")}))
            if not data.get("meta", {}).get("hasNextPage"):
                break
        return items


HEALTH_WORDS = re.compile(
    r"health|medicare|medicaid|hospital|physician|nurs|patient|drug|pharma|340b|clinic|"
    r"telehealth|insurance|affordable care|mental|opioid|veteran.*care|hipaa|medical|chip\b",
    re.I)
BILL_PATHS = {"HR": "house-bill", "S": "senate-bill", "HRES": "house-resolution",
              "SRES": "senate-resolution", "HJRES": "house-joint-resolution",
              "SJRES": "senate-joint-resolution", "HCONRES": "house-concurrent-resolution",
              "SCONRES": "senate-concurrent-resolution"}


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class CongressCollector(Collector):
    """Bills updated since the cut-off whose title mentions health topics."""

    method = "api"
    max_pages = 4

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        items: list[RawItem] = []
        url = with_params(fill_keys(source.api_endpoint),
                          [("fromDateTime", since.strftime("%Y-%m-%dT%H:%M:%SZ")), ("limit", 250)])
        for _ in range(self.max_pages):
            data = get_json(client, url, "Congress.gov API")
            for b in data.get("bills", []):
                title = clean_text(b.get("title"), 500)
                if not title or not HEALTH_WORDS.search(title):
                    continue
                congress, btype, number = b.get("congress"), (b.get("type") or "").upper(), b.get("number")
                path = BILL_PATHS.get(btype, "bill")
                action = b.get("latestAction") or {}
                items.append(self.item(
                    source, title=f"{btype} {number}: {title}",
                    url=f"https://www.congress.gov/bill/{ordinal(int(congress))}-congress/{path}/{number}",
                    published_at=parse_any_date(b.get("updateDate")),
                    summary=clean_text(f"Latest action ({action.get('actionDate')}): {action.get('text')}")
                    if action else None,
                    type_hint="Legislation / bill", fetched_url=url,
                    extra={"congress": congress, "bill_type": btype, "number": number,
                           "latest_action_date": action.get("actionDate")}))
            nxt = data.get("pagination", {}).get("next")
            if not nxt:
                break
            # the "next" link leaves out the key; add the same key again
            key = dict(parse_qsl(urlsplit(fill_keys(source.api_endpoint)).query)).get("api_key")
            url = with_params(nxt, [("api_key", key)]) if key else nxt
        return items


class OpenFdaCollector(Collector):
    """Drug recalls, device recalls and drug shortages from openFDA."""

    method = "api"
    page_size = 100
    max_records = 500

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        base = source.api_endpoint.split("?")[0]
        field = (source.api_date_path or "").rsplit(".", 1)[-1] or "report_date"
        now = datetime.now(timezone.utc)
        records: list[dict] = []
        search = f"{field}:[{since:%Y%m%d} TO {now:%Y%m%d}]"
        for skip in range(0, self.max_records, self.page_size):
            url = with_params(base, [("search", search), ("limit", self.page_size), ("skip", skip)])
            resp = client.get(url)
            if resp.status == 404:          # openFDA's "no matches"
                break
            if resp.status == 400 and skip == 0:
                # this endpoint does not support a date search on that field:
                # read the newest page and filter locally
                data = get_json(client, with_params(base, [("limit", self.page_size)]), "openFDA")
                records = [r for r in data.get("results", [])
                           if (parse_any_date(str(dig(r, field) or "")) or now) >= since]
                break
            self.require_ok(resp, "openFDA")
            page = json.loads(resp.content).get("results", [])
            records += page
            if len(page) < self.page_size:
                break
        return [self._map(source, base, r, field) for r in records]

    def _map(self, source: Source, base: str, r: dict, field: str) -> RawItem:
        published = parse_any_date(str(r.get(field) or ""))
        if "/device/recall" in base:
            title = f"Device recall: {clean_text(r.get('product_description'), 200)}"
            url = (f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id={r['cfres_id']}"
                   if r.get("cfres_id") else source.homepage_url)
            return self.item(source, title=title, url=url, published_at=published,
                             summary=clean_text(r.get("reason_for_recall"), 1500),
                             type_hint="Advisory / alert", fetched_url=base,
                             extra={"recalling_firm": r.get("recalling_firm"),
                                    "recall_status": r.get("recall_status"),
                                    "res_event_number": r.get("res_event_number")})
        if "/drug/shortages" in base:
            name = r.get("generic_name") or r.get("proprietary_name") or "drug"
            return self.item(source, title=f"Drug shortage: {name} ({r.get('status', 'status unknown')})",
                             url=f"{source.homepage_url}#{re.sub(r'[^a-z0-9]+', '-', name.lower())}",
                             published_at=published,
                             summary=clean_text(r.get("shortage_reason") or r.get("related_info"), 1500),
                             type_hint="Advisory / alert", fetched_url=base,
                             extra={"status": r.get("status"), "company": r.get("company_name")})
        number = r.get("recall_number") or r.get("event_id")
        return self.item(
            source, title=f"Drug recall (Class {r.get('classification', '?').replace('Class ', '')}): "
                          f"{clean_text(r.get('product_description'), 200)}",
            url=f"{base}?search=recall_number:%22{number}%22",
            published_at=published, summary=clean_text(r.get("reason_for_recall"), 1500),
            type_hint="Advisory / alert", fetched_url=base,
            extra={"recall_number": number, "classification": r.get("classification"),
                   "recalling_firm": r.get("recalling_firm"), "status": r.get("status")})


class CisaKevCollector(Collector):
    method = "api"

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        data = get_json(client, source.api_endpoint, "CISA KEV")
        items = []
        for v in data.get("vulnerabilities", []):
            added = parse_any_date(v.get("dateAdded"))
            if not added or added < since.replace(hour=0, minute=0, second=0):
                continue
            items.append(self.item(
                source, title=f"Actively exploited: {v.get('cveID')} in {v.get('vendorProject')} "
                              f"{v.get('product')}",
                url=f"https://nvd.nist.gov/vuln/detail/{v.get('cveID')}", published_at=added,
                summary=clean_text(f"{v.get('vulnerabilityName')}. {v.get('shortDescription')} "
                                   f"Required action: {v.get('requiredAction')}", 1500),
                type_hint="Advisory / alert", fetched_url=source.api_endpoint,
                extra={"cve": v.get("cveID"), "vendor": v.get("vendorProject"),
                       "product": v.get("product"), "federal_due_date": v.get("dueDate"),
                       "ransomware_use": v.get("knownRansomwareCampaignUse")}))
        return items


class FemaCollector(Collector):
    """Disaster declarations (one item per disaster, not per county)."""

    method = "api"

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        base = source.api_endpoint.split("?")[0]
        url = with_params(base, [("$filter", f"declarationDate ge '{since:%Y-%m-%dT00:00:00.000Z}'"),
                                 ("$orderby", "declarationDate desc"), ("$top", 1000)])
        data = get_json(client, url, "FEMA API")
        by_disaster: dict[Any, dict] = {}
        for r in data.get("DisasterDeclarationsSummaries", []):
            d = by_disaster.setdefault(r.get("disasterNumber"), {**r, "areas": []})
            if r.get("designatedArea"):
                d["areas"].append(r["designatedArea"])
        items = []
        for num, r in by_disaster.items():
            kind = {"DR": "Major disaster", "EM": "Emergency", "FM": "Fire management"}.get(
                r.get("declarationType"), "Declaration")
            areas = ", ".join(r["areas"][:8]) + (" and more" if len(r["areas"]) > 8 else "")
            items.append(self.item(
                source, title=f"{kind} declaration: {clean_text(r.get('declarationTitle'), 200)} "
                              f"({r.get('state')})",
                url=f"https://www.fema.gov/disaster/{num}",
                published_at=parse_any_date(r.get("declarationDate")),
                summary=clean_text(f"{r.get('incidentType')} in {r.get('state')}. Areas: {areas}.", 1000),
                type_hint="Advisory / alert", fetched_url=url,
                extra={"disaster_number": num, "state": r.get("state"),
                       "incident_type": r.get("incidentType"),
                       "declaration_type": r.get("declarationType")}))
        return items


class CmsProviderDataCollector(Collector):
    """Care Compare / Provider Data Catalog datasets updated since the cut-off."""

    method = "api"

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        data = get_json(client, source.api_endpoint, "CMS Provider Data API")
        items = []
        for d in data if isinstance(data, list) else []:
            modified = parse_any_date(d.get("modified"))
            if not modified or modified < since:
                continue
            items.append(self.item(
                source, title=f"Data update: {clean_text(d.get('title'), 300)}",
                url=f"https://data.cms.gov/provider-data/dataset/{d.get('identifier')}",
                published_at=modified, summary=clean_text(d.get("description"), 1500),
                type_hint="Data set / benchmark", fetched_url=source.api_endpoint,
                extra={"dataset_id": d.get("identifier"),
                       "theme": d.get("theme") if isinstance(d.get("theme"), list) else None}))
        return items
