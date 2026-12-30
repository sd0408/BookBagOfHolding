"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { Icon } from "@/components/icon";

const PLACES = {
  middle: "m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg rounded-2xl",
  side: "mt-auto mr-0 mb-0 ml-auto max-h-[92dvh] w-full max-w-none rounded-t-2xl sm:h-dvh sm:max-h-none sm:w-96 sm:rounded-none",
};

type Props = {
  title: string;
  /** "side" is a panel at the side, or at the bottom of a phone */
  place?: keyof typeof PLACES;
  onClose: () => void;
  /** Buttons that stay visible at the bottom */
  buttons?: ReactNode;
  children: ReactNode;
};

/** Only render it while it is open. The browser keeps the focus inside, and closes it with Escape */
export function Dialog({ title, place = "middle", onClose, buttons, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => event.target === ref.current && onClose()}
      className={`bg-surface p-0 text-ink shadow-2xl backdrop:bg-black/50 ${PLACES[place]}`}
    >
      <div className={`flex flex-col ${place === "side" ? "max-h-[92dvh] sm:h-dvh sm:max-h-none" : "max-h-[90dvh]"}`}>
        <div className="flex items-start justify-between gap-3 px-5 pt-4 pb-3">
          <h2 className="pt-1.5 font-display text-xl font-bold">{title}</h2>
          <button type="button" aria-label="Close" onClick={onClose} className="-mr-2 flex size-11 flex-none items-center justify-center rounded-lg hover:bg-sunk">
            <Icon name="close" />
          </button>
        </div>
        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 pt-1 pb-5">{children}</div>
        {buttons && (
          <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            {buttons}
          </div>
        )}
      </div>
    </dialog>
  );
}
