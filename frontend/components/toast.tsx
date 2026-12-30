"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { Icon } from "@/components/icon";

type Toast = { text: string; bad?: boolean; link?: { href: string; label: string } };

const Show = createContext<(toast: Toast) => void>(() => {});

/** Tells someone what happened after a click, without stopping them */
export const useToast = () => useContext(Show);

export function Toasts({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<Toast | null>(null);
  const show = useCallback((next: Toast) => setToast({ ...next }), []);
  useEffect(() => {
    if (!toast || toast.bad) return; // a problem stays until someone has read it
    const timer = setTimeout(() => setToast(null), 7000);
    return () => clearTimeout(timer);
  }, [toast]);
  return (
    <Show value={show}>
      {children}
      <div role="status" className="pointer-events-none fixed inset-x-3 bottom-20 z-30 flex justify-center sm:right-6 sm:left-auto lg:bottom-6">
        {toast && (
          <div className="pointer-events-auto flex max-w-lg items-center gap-3 rounded-xl bg-rail py-2 pr-2 pl-4 text-white shadow-lg ring-1 ring-white/15">
            {toast.bad && <Icon name="warn" />}
            <span className="py-1.5">{toast.text}</span>
            {toast.link && (
              <a href={toast.link.href} className="font-semibold whitespace-nowrap text-[#f2c46b] underline underline-offset-2">
                {toast.link.label}
              </a>
            )}
            <button type="button" aria-label="Close this message" onClick={() => setToast(null)} className="flex size-9 flex-none items-center justify-center">
              <Icon name="close" size={16} />
            </button>
          </div>
        )}
      </div>
    </Show>
  );
}
