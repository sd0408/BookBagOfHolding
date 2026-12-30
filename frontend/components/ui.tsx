import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Icon, type IconName } from "@/components/icon";

const BUTTON =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border px-3.5 text-sm font-semibold whitespace-nowrap sm:min-h-10 disabled:opacity-60";
const KINDS = {
  primary: "border-primary bg-primary text-on-primary hover:brightness-110",
  plain: "border-line bg-surface text-ink hover:bg-sunk",
  quiet: "border-transparent text-soft-ink hover:bg-sunk",
  danger: "border-line bg-surface text-bad-ink hover:bg-bad",
};
type Look = { kind?: keyof typeof KINDS; icon?: IconName; children?: ReactNode };

/** A link that looks like a button. Links are always plain, see the comment about view transitions in globals.css */
export function LinkButton({ href, kind = "plain", icon, children, label }: Look & { href: string; label?: string }) {
  return (
    <a href={href} aria-label={label} className={`${BUTTON} ${KINDS[kind]}`}>
      {icon && <Icon name={icon} />}
      {children}
    </a>
  );
}

export function Button({ kind = "plain", icon, children, className = "", ...rest }: Look & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" {...rest} className={`${BUTTON} ${KINDS[kind]} ${className}`}>
      {icon && <Icon name={icon} />}
      {children}
    </button>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-xl border border-line bg-surface p-4 sm:p-5 ${className}`}>{children}</section>;
}

export function Heading({ children }: { children: ReactNode }) {
  return <h2 className="font-display text-lg font-bold">{children}</h2>;
}

export function TextLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} className="text-soft-ink underline underline-offset-2">
      {children}
    </a>
  );
}

/** For a part of a page that could not be loaded */
export function Problem({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-bad p-4 text-bad-ink">
      <span>{error.message}</span>
      <Button onClick={retry} icon="refresh">
        Try again
      </Button>
    </div>
  );
}

export function Loading({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-xl bg-sunk motion-reduce:animate-none ${className}`} />;
}

export const FIELD = "min-h-11 w-full rounded-lg border border-line bg-surface px-3 text-ink sm:min-h-10";

/** A label above its input */
export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5">
      <span className="text-sm font-semibold">{label}</span>
      {children}
      {hint && <span className="text-[13px] text-muted">{hint}</span>}
    </label>
  );
}

/** One of a few options, with a line about what it does */
export function Choice({ name, title, text, checked, onChange }: {
  name: string;
  title: string;
  text: string;
  checked: boolean;
  onChange: () => void;
}) {
  return (
    <label className={`flex gap-3 rounded-xl border p-3.5 ${checked ? "border-primary bg-soft/40" : "border-line hover:bg-sunk"}`}>
      <input type="radio" name={name} checked={checked} onChange={onChange} className="mt-0.5 size-4.5 flex-none" />
      <span>
        <span className="block font-semibold">{title}</span>
        <span className="block text-sm break-words text-muted">{text}</span>
      </span>
    </label>
  );
}

/** For something that takes long, and can't say how far it is */
export function LoadingBar({ text }: { text: string }) {
  return (
    <div role="status" className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-5">
      <span className="font-semibold">{text}</span>
      <span aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-sunk">
        <span className="block h-full w-1/3 animate-pulse rounded-full bg-primary" />
      </span>
    </div>
  );
}
