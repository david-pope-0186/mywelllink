// Shared loaders: a small "fetch and remember" hook, plus the taxonomy and glossary,
// which every page needs and which change rarely (loaded once per visit).
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Ref } from "./api";

export function useApi<T>(path: string | null, params?: Record<string, unknown>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(!!path);
  const key = path ? path + JSON.stringify(params ?? {}) : null;
  const seq = useRef(0);

  const load = useCallback(() => {
    if (!path) return;
    const n = ++seq.current;
    setLoading(true);
    setError(null);
    api
      .get<T>(path, params as never)
      .then((d) => n === seq.current && setData(d))
      .catch((e) => n === seq.current && setError(e))
      .finally(() => n === seq.current && setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(load, [load]);
  return { data, error, loading, reload: load, setData };
}

export interface TopicNode extends Ref {
  description?: string | null;
  children: Ref[];
}
export interface Taxonomy {
  topics: TopicNode[];
  resource_types: (Ref & { group: string | null })[];
  roles: (Ref & { description: string | null })[];
  facility_types: Ref[];
  jurisdictions: string[];
  impact: string[];
  policy_status: string[];
  seniority: string[];
  email_digest: string[];
  alert_frequency: string[];
  report_category: string[];
  feedback_reason: string[];
}
export interface GlossaryTerm {
  term: string;
  acronym: string | null;
  definition: string | null;
}

/** Loads a value once per visit; components mounted later get it immediately. */
function onceLoader<T>(path: string) {
  let value: T | null = null;
  let pending: Promise<T> | null = null;
  const get = () =>
    (pending ??= api.get<T>(path).then(
      (v) => (value = v),
      (e) => {
        pending = null; // try again next time
        throw e;
      },
    ));
  return function useValue(): T | null {
    const [v, setV] = useState<T | null>(value);
    useEffect(() => {
      if (value) return;
      let live = true;
      get()
        .then((x) => live && setV(x))
        .catch(() => undefined);
      return () => {
        live = false;
      };
    }, []);
    return v;
  };
}

export const useTaxonomy = onceLoader<Taxonomy>("/api/taxonomy");
export const useGlossary = onceLoader<GlossaryTerm[]>("/api/glossary");

/** "T01" -> "Policy & Regulation", including sub-topics. */
export function topicNames(tax: Taxonomy | null): Record<string, string> {
  const out: Record<string, string> = {};
  for (const t of tax?.topics ?? []) {
    out[t.id] = t.name;
    for (const c of t.children) out[c.id] = c.name;
  }
  return out;
}

export function stateOptions(tax: Taxonomy | null): Ref[] {
  return (tax?.jurisdictions ?? [])
    .filter((j) => j.startsWith("US-") && j !== "US-Federal")
    .map((j) => ({ id: j, name: j.slice(3) }));
}
