// Who is signed in, the brand and feature flags, and the light/dark theme, for the whole app.
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, setCsrf, type Me, type Meta } from "./api";

type Theme = "light" | "dark" | "system";

interface Session {
  me: Me | null;
  meta: Meta | null;
  loading: boolean;
  refresh: () => Promise<Me | null>;
  signOut: () => Promise<void>;
  theme: Theme;
  setTheme: (t: Theme) => void;
}

const Ctx = createContext<Session | null>(null);

function applyTheme(t: Theme) {
  const dark = t === "dark" || (t === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

function applyBrand(meta: Meta) {
  const c = meta.brand.colors || {};
  const root = document.documentElement.style;
  // Brand colours are for the light theme; dark keeps its own readable accent.
  const map: Record<string, string> = {
    text: "--ink",
    accent: "--accent",
    accent_text: "--accent-ink",
    panel: "--panel",
    onboarding: "--onboarding",
    impact_high: "--high",
    impact_medium: "--medium",
    impact_low: "--low",
  };
  if (document.documentElement.dataset.theme !== "dark") {
    for (const [k, v] of Object.entries(map)) if (c[k]) root.setProperty(v, c[k]);
  } else {
    for (const v of Object.values(map)) root.removeProperty(v);
  }
  if (meta.brand.product_name) document.title = meta.brand.product_name;
}

function readTheme(): Theme {
  try {
    const t = localStorage.getItem("llh_theme");
    return t === "light" || t === "dark" ? t : "system";
  } catch {
    return "system";
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [loading, setLoading] = useState(true);
  const [theme, setThemeState] = useState<Theme>(readTheme);

  const refresh = useCallback(async () => {
    try {
      const m = await api.get<Me>("/api/auth/me");
      setCsrf(m.csrf_token);
      setMe(m);
      return m;
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 401) console.warn(e);
      setCsrf(null);
      setMe(null);
      return null;
    }
  }, []);

  useEffect(() => {
    applyTheme(theme);
    Promise.all([api.get<Meta>("/api/meta").then(setMeta).catch(() => undefined), refresh()]).finally(() =>
      setLoading(false),
    );
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => applyTheme(readTheme());
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    applyTheme(theme);
    if (meta) applyBrand(meta);
  }, [theme, meta]);

  const setTheme = (t: Theme) => {
    try {
      if (t === "system") localStorage.removeItem("llh_theme");
      else localStorage.setItem("llh_theme", t);
    } catch {
      /* storage blocked: theme still applies for this visit */
    }
    setThemeState(t);
  };

  const signOut = async () => {
    try {
      await api.post("/api/auth/logout");
    } finally {
      setCsrf(null);
      setMe(null);
    }
  };

  return (
    <Ctx.Provider value={{ me, meta, loading, refresh, signOut, theme, setTheme }}>{children}</Ctx.Provider>
  );
}

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}

export function brandName(meta: Meta | null): string {
  return meta?.brand.product_name || "MyWellLink";
}
