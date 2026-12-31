"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Dialog } from "@/components/dialog";
import { FieldGrid, SettingField, TestResult, type Editing } from "@/components/settings-fields";
import { Button, Card, Heading } from "@/components/ui";
import { change } from "@/lib/api";
import { inUse, type Draft, type SettingGroup, type SettingSection } from "@/lib/settings";

/** What someone changed about one app or book source */
export const partOf = (group: SettingGroup, draft: Draft) =>
  JSON.stringify(Object.fromEntries(group.fields.filter(({ key }) => key in draft).map(({ key }) => [key, draft[key]])));

export type Tested = { works: boolean; message: string };

/** The result of a test, until someone changes what was tested */
export function useTest(name: "dataTestApp" | "dataTestSource" | "dataTestCalibre", about: Record<string, string>, values: string) {
  const test = useMutation({ mutationFn: (values: string) => change<Tested>(name, { ...about, values }) });
  const same = test.variables === values;
  const result = !same || test.isPending ? null : test.error ? { works: false, message: test.error.message } : (test.data ?? null);
  return { result, busy: test.isPending, start: () => test.mutate(values) };
}

function App({ group, editing, remove }: { group: SettingGroup; editing: Editing; remove: () => void }) {
  const test = useTest("dataTestApp", { app: group.app }, partOf(group, editing.draft));
  const more = group.fields.filter((field) => field.more);
  return (
    <Card>
      <section id={group.app} aria-label={group.title} className="flex scroll-mt-24 flex-col gap-4">
        <div><Heading>{group.title}</Heading><p className="text-sm text-muted">{group.text}</p></div>
        <FieldGrid>{group.fields.filter((field) => !field.more).map((field) => <SettingField key={field.key} setting={field} editing={editing} />)}</FieldGrid>
        {more.length > 0 && (
          <details><summary className="min-h-8 cursor-pointer text-sm font-semibold text-soft-ink">Advanced</summary>
            <div className="mt-2"><FieldGrid>{more.map((field) => <SettingField key={field.key} setting={field} editing={editing} />)}</FieldGrid></div>
          </details>
        )}
        {test.result && <TestResult result={test.result} />}
        <div className="flex flex-wrap gap-2">
          <Button disabled={test.busy} aria-label={`Test ${group.title}`} onClick={test.start}>{test.busy ? "Testing" : "Test connection"}</Button>
          <Button kind="danger" aria-label={`Remove ${group.title}`} onClick={remove}>Remove</Button>
        </div>
      </section>
    </Card>
  );
}

export function AddApp({ section, editing, onClose }: { section: SettingSection; editing: Editing; onClose: () => void }) {
  return (
    <Dialog title="Which app do you use?" onClose={onClose} buttons={<Button onClick={onClose}>Cancel</Button>}>
      <ul className="flex flex-col gap-2">
        {section.groups.filter((group) => group.switches.length && !inUse(group, editing.draft)).map((group) => (
          <li key={group.app}>
            <button type="button" className="flex min-h-13 w-full flex-col justify-center rounded-xl border border-line px-4 py-2 text-left hover:bg-sunk" onClick={() => {
              for (const one of group.switches) editing.set(one, "1");
              // an app for both kinds of downloads has a switch for each
              for (const field of group.fields) if (/^(NZB|TOR)_DOWNLOADER_/.test(field.key)) editing.set(field, "1");
              onClose();
              setTimeout(() => document.getElementById(group.app)?.scrollIntoView({ block: "center" }));
            }}>
              <span className="font-semibold">{group.title}</span><span className="text-sm text-muted">{group.text}</span>
            </button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

export function Apps({ section, editing, onAdd }: { section: SettingSection; editing: Editing; onAdd: () => void }) {
  const [removed, setRemoved] = useState("");
  const used = section.groups.filter((group) => inUse(group, editing.draft));
  return (
    <>
      {!used.length && (
        <Card className="flex flex-wrap items-center justify-between gap-3">
          <p>{removed ? `Save to stop using ${removed}. ` : ""}Bookbag has no app to send downloads to.</p>
          <Button kind="primary" icon="plus" onClick={onAdd}>Add an app</Button>
        </Card>
      )}
      {used.map((group) => (
        <App key={group.app} group={group} editing={editing} remove={() => {
          for (const one of group.switches) editing.set(one, "");
          setRemoved(group.title);
        }} />
      ))}
    </>
  );
}
