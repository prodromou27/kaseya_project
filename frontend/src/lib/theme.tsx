import { useMutation, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { api } from "./api";
import { ME_QUERY_KEY, useMe } from "./auth";
import type { Me } from "./types";

export type Theme = "light" | "dark";
const STORAGE_KEY = "okp.theme";
const PENDING_KEY = "okp.themePending"; // a choice whose save failed; retried on the next load

const valid = (t: unknown): t is Theme => t === "light" || t === "dark";

function stored(key = STORAGE_KEY): Theme | null {
  try {
    const t = window.localStorage.getItem(key);
    return valid(t) ? t : null;
  } catch {
    return null;
  }
}

type ThemeValue = { theme: Theme; setTheme: (t: Theme) => void };
const ThemeContext = createContext<ThemeValue>({ theme: "light", setTheme: () => undefined });

/** FRM-01: light/dark theme per user. The server preference wins; localStorage covers the moment before it loads
 *  and a save that failed. The theme is applied as ``data-theme`` on <html>. */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const me = useMe();
  const qc = useQueryClient();
  const [theme, setThemeState] = useState<Theme>(() => {
    const pending = stored(PENDING_KEY);
    if (pending) return pending; // the last choice never reached the server
    const saved = me.preferences?.theme;
    return valid(saved) ? saved : stored() ?? "light";
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  // Signed out (provider unmounted): the login page and the next person use the default theme.
  useEffect(() => () => { delete document.documentElement.dataset.theme; }, []);
  const save = useMutation({
    mutationFn: (t: Theme) => api.patch<Me>("/auth/me/preferences/", { theme: t }),
    onSuccess: (updated) => {
      try { window.localStorage.removeItem(PENDING_KEY); } catch { /* per-browser fallback only */ }
      qc.setQueryData(ME_QUERY_KEY, updated);
    },
    onError: (_e, t) => {
      try { window.localStorage.setItem(PENDING_KEY, t); } catch { /* per-browser fallback only */ }
    },
  });
  const { mutate } = save;
  useEffect(() => {
    const pending = stored(PENDING_KEY);
    if (pending) mutate(pending);
  }, [mutate]);
  const setTheme = (t: Theme) => {
    setThemeState(t);
    try { window.localStorage.setItem(STORAGE_KEY, t); } catch { /* per-browser fallback only */ }
    save.mutate(t); // a failed save keeps the local choice; nothing blocks the page
  };
  return <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeValue {
  return useContext(ThemeContext);
}

export function ThemeToggle({ className = "" }: { className?: string }) {
  const { theme, setTheme } = useTheme();
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <button type="button" className={`btn-secondary h-9 w-9 px-0 ${className}`} aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`}
      onClick={() => setTheme(next)}>
      {theme === "dark" ? (
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" className="h-4 w-4"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
      ) : (
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></svg>
      )}
    </button>
  );
}
