"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

export type Query = Record<string, string>;

export const toQuery = (values: Query) =>
  new URLSearchParams(Object.entries(values).filter(([, value]) => value)).toString();

/**
 * What a page shows is in its address, so that a reload, a bookmark and the Back button keep it. It is null until the
 * page runs in the browser, because the same file is sent for every address.
 */
export function useAddress() {
  const [query, setQuery] = useState<Query | null>(null);
  useEffect(() => {
    const load = () => setQuery(Object.fromEntries(new URLSearchParams(window.location.search)));
    load();
    window.addEventListener("popstate", load);
    return () => window.removeEventListener("popstate", load);
  }, []);
  const change = useCallback((values: Query, how: "replace" | "push" = "replace") => {
    const next = Object.fromEntries(
      Object.entries({ ...Object.fromEntries(new URLSearchParams(window.location.search)), ...values }).filter(([, v]) => v),
    );
    const text = toQuery(next);
    window.history[how === "push" ? "pushState" : "replaceState"](null, "", window.location.pathname + (text && `?${text}`));
    setQuery(next);
  }, []);
  return [query, change] as const;
}

/** True on a screen that is at least this wide. The server doesn't know, so it starts as false */
export function useWide(pixels: number) {
  const query = `(min-width: ${pixels}px)`;
  return useSyncExternalStore(
    useCallback(
      (changed) => {
        const media = window.matchMedia(query);
        media.addEventListener("change", changed);
        return () => media.removeEventListener("change", changed);
      },
      [query],
    ),
    () => window.matchMedia(query).matches,
    () => false,
  );
}

/** Calls more() when the element with this ref comes near the screen */
export function useNear(more: () => void, active: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  const latest = useRef(more);
  useEffect(() => {
    latest.current = more;
  });
  useEffect(() => {
    if (!active || !ref.current || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && latest.current(), { rootMargin: "800px" });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [active]);
  return ref;
}

/** A text that follows the typing after a short pause */
export function useSlowly(text: string, save: (text: string) => void) {
  const [value, setValue] = useState(text);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const saved = useRef(text);
  useEffect(() => {
    // it changed somewhere else, such as with the Back button
    if (text !== saved.current) setValue(text);
    saved.current = text;
  }, [text]);
  const type = (next: string) => {
    setValue(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      saved.current = next;
      save(next);
    }, 300);
  };
  return [value, type] as const;
}
