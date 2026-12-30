import type { ReactNode } from "react";

/** Looks like a button, and asks for a file */
export function FileButton({ accept, choose, children }: { accept: string; choose: (file: File) => void; children: ReactNode }) {
  return (
    <label className="flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-lg border border-line bg-surface px-3.5 text-sm font-semibold focus-within:outline-2 focus-within:outline-primary hover:bg-sunk">
      {children}
      <input type="file" accept={accept} className="sr-only"
        onChange={(e) => { const file = e.target.files?.[0]; if (file) choose(file); e.target.value = ""; }} />
    </label>
  );
}
