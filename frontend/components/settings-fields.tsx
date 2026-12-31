"use client";

import type { ReactNode } from "react";
import { Button, Card, FIELD, Heading } from "@/components/ui";
import type { Draft, Setting, SettingGroup } from "@/lib/settings";

export type Editing = { draft: Draft; set: (setting: { key: string; value: string }, value: string | null) => void };

/** An input for a password or a key. The page only knows whether there is one */
export function Secret({ saved, value, onChange, label }: { saved: boolean; value: string | null; onChange: (value: string | null) => void; label: string }) {
  if (value === null)
    return <span className="flex min-h-10 items-center justify-between gap-2 text-sm">It goes away when you save.<Button kind="quiet" onClick={() => onChange("")}>Keep it</Button></span>;
  return (
    <span className="flex gap-1">
      <input type="password" autoComplete="new-password" value={value} aria-label={label} placeholder={saved ? "Saved. Type to replace it" : ""} onChange={(e) => onChange(e.target.value)} className={FIELD} />
      {saved && !value && <Button kind="quiet" aria-label={`Remove: ${label}`} onClick={() => onChange(null)}>Remove</Button>}
    </span>
  );
}

export function Switch({ id, label, hint, on, onChange }: { id?: string; label: string; hint?: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <label id={id} className="flex min-h-11 scroll-mt-24 items-start gap-3 rounded-lg py-2 target:bg-warn target:text-warn-ink">
      <input type="checkbox" role="switch" checked={on} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-5 flex-none accent-primary" />
      <span><span className="font-semibold">{label}</span>{hint && <span className="block text-sm text-muted">{hint}</span>}</span>
    </label>
  );
}

/** Any setting. below shows something about it, such as whether a folder exists */
export function SettingField({ setting, editing, below }: { setting: Setting; editing: Editing; below?: ReactNode }) {
  const { key, label, hint, kind, unit } = setting;
  const value = key in editing.draft ? editing.draft[key] : setting.value;
  const set = (next: string | null) => editing.set(setting, next);
  if (kind === "switch")
    return <div className="-my-1.5 sm:col-span-2"><Switch id={key} label={label} hint={hint} on={value === "1"} onChange={(on) => set(on ? "1" : "")} /></div>;
  const wide = kind === "list" || kind === "folders" || kind === "folder";
  // a label around two controls would name both of them
  const Around = kind === "secret" ? "div" : "label";
  return (
    <Around id={key} className={`flex min-w-0 scroll-mt-24 flex-col gap-1.5 rounded-lg target:bg-warn target:text-warn-ink target:ring-4 target:ring-warn ${wide ? "sm:col-span-2" : ""}`}>
      <span className="text-sm font-semibold">{label}{unit && <span className="font-normal text-muted">, in {unit}</span>}</span>
      {kind === "select" ? (
        <select value={value ?? ""} onChange={(e) => set(e.target.value)} className={FIELD}>
          {setting.options?.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
      ) : kind === "secret" ? <Secret label={label} saved={!!setting.saved} value={value} onChange={set} />
        : <input type="text" inputMode={kind === "number" ? "numeric" : undefined} autoComplete="off" spellCheck={false} value={value ?? ""} onChange={(e) => set(e.target.value)} className={`${FIELD} ${kind === "number" ? "sm:max-w-40" : ""}`} />}
      {below}
      {hint && <span className="text-[13px] text-muted">{hint}</span>}
    </Around>
  );
}

export const FieldGrid = ({ children }: { children: ReactNode }) => <div className="grid gap-x-4 gap-y-4 sm:grid-cols-2">{children}</div>;

/** A card with settings that belong together. children are shown below them */
export function GroupCard({ group, editing, below, children }: {
  group: SettingGroup; editing: Editing; below?: (setting: Setting) => ReactNode; children?: ReactNode;
}) {
  const fields = (
    <>
      {group.text && <p className="text-sm text-muted">{group.text}</p>}
      <FieldGrid>{group.fields.map((field) => <SettingField key={field.key} setting={field} editing={editing} below={below?.(field)} />)}</FieldGrid>
      {children}
    </>
  );
  if (group.advanced)
    return (
      <Card>
        <details><summary className="min-h-8 cursor-pointer font-display text-lg font-bold">{group.title}</summary><div className="mt-3 flex flex-col gap-4">{fields}</div></details>
      </Card>
    );
  return <Card className="flex flex-col gap-4"><Heading>{group.title}</Heading>{fields}</Card>;
}

/** Whether a test worked, in a few words */
export function TestResult({ result }: { result: { works: boolean; message: string } }) {
  return <p role="status" className={`rounded-lg px-3 py-2 text-sm [overflow-wrap:anywhere] ${result.works ? "bg-soft text-soft-ink" : "bg-bad text-bad-ink"}`}>{result.message}</p>;
}
