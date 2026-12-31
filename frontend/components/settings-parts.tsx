"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Dialog } from "@/components/dialog";
import { partOf, useTest } from "@/components/settings-apps";
import { FieldGrid, GroupCard, SettingField, TestResult, type Editing } from "@/components/settings-fields";
import { useToast } from "@/components/toast";
import { Button, Card, Heading, Loading, Problem } from "@/components/ui";
import { change, read } from "@/lib/api";
import { ago, ahead } from "@/lib/books";
import { copy } from "@/lib/copy";
import type { Setting, SettingGroup, SettingSection, SourceState, Task } from "@/lib/settings";

// BOOK SOURCES #####################################################

const STATES = { ready: "Ready", paused: "Paused", unset: "Not set up", wrong: "Has a problem" };

function SourceCard({ group, editing, state }: { group: SettingGroup; editing: Editing; state?: SourceState }) {
  const test = useTest("dataTestSource", { source: group.app }, partOf(group, editing.draft));
  return (
    <Card>
      <section aria-label={group.title} className="flex flex-col gap-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <Heading>{group.title}</Heading>
          {state && <span className={`rounded-md px-2 py-0.5 text-sm font-semibold ${state.state === "ready" ? "bg-soft text-soft-ink" : "bg-warn text-warn-ink"}`}>{STATES[state.state]}</span>}
        </div>
        {state?.message && <p className="text-sm">{state.message}</p>}
        <FieldGrid>{group.fields.map((field) => <SettingField key={field.key} setting={field} editing={editing} />)}</FieldGrid>
        {test.result && <TestResult result={test.result} />}
        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={test.busy} aria-label={`Test ${group.title}`} onClick={test.start}>{test.busy ? "Testing" : "Test"}</Button>
          {group.app === "hardcover" && <a href="https://hardcover.app/account/api" target="_blank" rel="noreferrer" className="text-sm text-soft-ink underline underline-offset-2">Get a token</a>}
        </div>
      </section>
    </Card>
  );
}

/** Which sources to ask, and which one first */
function SourceOrder({ setting, editing, sources }: { setting: Setting; editing: Editing; sources: SourceState[] }) {
  const used = (editing.draft[setting.key] ?? setting.value).split(",").map((name) => name.trim()).filter((name) => sources.some((s) => s.name === name));
  const rows = [...used, ...sources.map((s) => s.name).filter((name) => !used.includes(name))];
  const save = (names: string[]) => editing.set(setting, names.join(", "));
  const move = (from: number, to: number) => {
    const next = [...used];
    next.splice(to, 0, ...next.splice(from, 1));
    save(next);
  };
  return (
    <Card className="flex flex-col gap-2">
      <Heading>Order</Heading>
      <ol id={setting.key} className="scroll-mt-24">
        {rows.map((name, i) => {
          const label = sources.find((s) => s.name === name)?.label ?? name;
          const on = i < used.length;
          return (
            <li key={name} className="flex min-h-12 items-center gap-3 border-t border-line first:border-0">
              <label className="flex min-h-11 flex-1 items-center gap-3">
                <input type="checkbox" checked={on} disabled={on && used.length === 1} onChange={() => save(on ? used.filter((n) => n !== name) : [...used, name])} className="size-5 accent-primary" />
                <span className="font-semibold">{on && `${i + 1}. `}{label}</span>
              </label>
              {on && used.length > 1 && (
                <span className="flex gap-1">
                  <button type="button" aria-label={`Ask ${label} earlier`} disabled={i === 0} onClick={() => move(i, i - 1)} className="size-11 rounded-lg hover:bg-sunk disabled:opacity-30">↑</button>
                  <button type="button" aria-label={`Ask ${label} later`} disabled={i === used.length - 1} onClick={() => move(i, i + 1)} className="size-11 rounded-lg hover:bg-sunk disabled:opacity-30">↓</button>
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </Card>
  );
}

export function SourceParts({ section, editing, sources }: { section: SettingSection; editing: Editing; sources: SourceState[] }) {
  return section.groups.map((group) =>
    group.fields[0]?.kind === "sources" ? <SourceOrder key={group.title} setting={group.fields[0]} editing={editing} sources={sources} />
      : group.app ? <SourceCard key={group.title} group={group} editing={editing} state={sources.find((s) => s.name === group.app)} />
        : <GroupCard key={group.title} group={group} editing={editing} />);
}

// FOLDERS ##########################################################

export function FolderParts({ section, editing }: { section: SettingSection; editing: Editing }) {
  const folders = section.groups.flatMap((group) => group.fields).filter((field) => field.kind === "folder" || field.kind === "folders");
  const split = (field: Setting) => {
    const value = editing.draft[field.key] ?? field.value;
    return (field.kind === "folders" ? value.split(",") : [value]).map((path) => path.trim()).filter(Boolean);
  };
  const check = useMutation({
    mutationFn: () => change<{ problems: Record<string, string> }>("dataCheckFolders", { values: JSON.stringify({ paths: folders.flatMap(split) }) }),
  });
  const { mutate } = check;
  useEffect(() => mutate(), [mutate]);
  const problems = check.data?.problems ?? {};
  const below = (field: Setting) => folders.includes(field) && split(field).filter((path) => path in problems).map((path) => (
    <span key={path} className={`text-[13px] [overflow-wrap:anywhere] ${problems[path] ? "text-bad-ink" : "text-soft-ink"}`}>
      {split(field).length > 1 && `${path}: `}{problems[path] || "Bookbag can read and write in this folder."}
    </span>
  ));
  return section.groups.map((group, i) => (
    <GroupCard key={group.title} group={group} editing={editing} below={below}>
      {i === 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <Button icon="refresh" disabled={check.isPending} onClick={() => mutate()}>{check.isPending ? "Checking" : "Check the folders"}</Button>
          {check.error && <span role="alert" className="text-sm text-bad-ink">{check.error.message}</span>}
        </div>
      )}
    </GroupCard>
  ));
}

// FILE NAMES #######################################################

const WORDS = [["Author", "$Author"], ["Title", "$Title"], ["Year", "$PubYear"], ["Unabridged", "$Abridged"], ["Part", "$Part"], ["Number of parts", "$Total"]];

export function NameParts({ section, editing }: { section: SettingSection; editing: Editing }) {
  const [names, ...others] = section.groups;
  const [active, setActive] = useState(names.fields[0].key);
  const box = useRef<HTMLDivElement>(null);
  const now = JSON.stringify(Object.fromEntries(names.fields.map((field) => [field.key, editing.draft[field.key] ?? field.value])));
  const [values, setValues] = useState(now);
  useEffect(() => {
    const timer = setTimeout(() => setValues(now), 400);
    return () => clearTimeout(timer);
  }, [now]);
  const { data } = useQuery({
    queryKey: ["names", values], queryFn: () => change<Record<string, string>>("dataNames", { values }), placeholderData: (before) => before,
  });
  const insert = (word: string) => {
    const field = names.fields.find(({ key }) => key === active)!;
    const input = box.current?.querySelector<HTMLInputElement>(`[id="${active}"] input`);
    const value = editing.draft[active] ?? field.value;
    const at = input?.selectionStart ?? value.length;
    editing.set(field, value.slice(0, at) + word + value.slice(input?.selectionEnd ?? at));
    setTimeout(() => {
      input?.focus();
      input?.setSelectionRange(at + word.length, at + word.length);
    });
  };
  return (
    <>
      <Card className="flex flex-col gap-4">
        <Heading>{names.title}</Heading>
        <div ref={box} className="flex flex-col gap-4">
          {names.fields.map((field) => (
            <div key={field.key} onFocus={() => setActive(field.key)}>
              <SettingField setting={field} editing={editing} below={data?.[field.key] && (
                <span className="text-sm text-muted [overflow-wrap:anywhere]">Example: <span className="text-ink">{data[field.key]}</span></span>
              )} />
            </div>
          ))}
        </div>
        <div className="flex flex-col gap-2">
          <p className="text-sm text-muted">Press a name to insert it in the field for the {names.fields.find(({ key }) => key === active)?.label.replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase())}.</p>
          <div className="flex flex-wrap gap-2">
            {WORDS.filter(([, word]) => active === "AUDIOBOOK_DEST_FILE" || !["$Part", "$Total"].includes(word)).map(([label, word]) => (
              <Button key={word} onMouseDown={(e) => e.preventDefault()} onClick={() => insert(word)}>{label}</Button>
            ))}
          </div>
        </div>
      </Card>
      {others.map((group) => <GroupCard key={group.title} group={group} editing={editing} />)}
    </>
  );
}

// CALIBRE ##########################################################

export function CalibreParts({ section, editing }: { section: SettingSection; editing: Editing }) {
  const all = { ...section.groups[0], fields: section.groups.flatMap((group) => group.fields) };
  const test = useTest("dataTestCalibre", {}, partOf(all, editing.draft));
  return section.groups.map((group, i) => (
    <GroupCard key={group.title} group={group} editing={editing}>
      {i === 0 && (
        <div className="flex flex-col items-start gap-3">
          {test.result && <TestResult result={test.result} />}
          <Button disabled={test.busy} onClick={test.start}>{test.busy ? "Testing" : "Test Calibre"}</Button>
          <p className="text-[13px] text-muted">The test adds an empty book to Calibre and removes it again.</p>
        </div>
      )}
    </GroupCard>
  ));
}

// API KEY ##########################################################

export function ApiKey({ setting }: { setting: Setting }) {
  const toast = useToast();
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const act = useMutation({
    mutationFn: (action: "show" | "new") => change<{ key: string }>("dataApiKey", { action }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSuccess: (_, action) => {
      setAsking(false);
      if (action === "new") client.invalidateQueries({ queryKey: ["settings"] });
    },
  });
  const key = act.data?.key;
  return (
    <div id={setting.key} className="flex scroll-mt-24 flex-col gap-2 rounded-lg target:bg-warn target:text-warn-ink">
      <span className="text-sm font-semibold">{setting.label}</span>
      <code className="font-mono text-sm [overflow-wrap:anywhere]">{key || (setting.saved ? "••••••••••••••••" : "There is no key yet.")}</code>
      <div className="flex flex-wrap gap-2">
        {setting.saved && !key && <Button disabled={act.isPending} onClick={() => act.mutate("show")}>Show the key</Button>}
        {key && <Button onClick={() => copy(key).then((done) => toast({ text: done ? "Copied the key." : "Your browser did not allow this. Select the key and copy it.", bad: !done }))}>Copy the key</Button>}
        <Button disabled={act.isPending} onClick={() => (setting.saved ? setAsking(true) : act.mutate("new"))}>Make a new key</Button>
      </div>
      {asking && (
        <Dialog title="Make a new API key?" onClose={() => setAsking(false)} buttons={
          <><Button onClick={() => setAsking(false)}>Cancel</Button><Button kind="primary" disabled={act.isPending} onClick={() => act.mutate("new")}>Make a new key</Button></>
        }>
          <p>Programs that use the old key stop working until you give them the new one.</p>
        </Dialog>
      )}
    </div>
  );
}

// SCHEDULES ########################################################

const INTERVALS: Record<string, string> = {
  search_book: "SEARCH_BOOKINTERVAL", search_rss_book: "SEARCHRSS_INTERVAL", search_wishlist: "WISHLIST_INTERVAL", PostProcessor: "SCAN_INTERVAL",
};

function TaskRow({ task, setting, editing, run, busy }: { task: Task; setting?: Setting; editing: Editing; run: () => void; busy: boolean }) {
  const now = Date.now() / 1000;
  return (
    <li className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line px-4 py-3.5 first:border-0 sm:px-5">
      <div className="min-w-0 flex-[1_1_15rem]">
        <h3 className="font-semibold">{task.title}</h3>
        <p className="text-sm text-muted">
          {task.running ? "Running now" : task.next ? `Next ${ahead(task.next - now)}` : task.idle}
          {task.last > 0 && `, last ${ago(task.last, now)}`}
        </p>
      </div>
      {setting ? (
        <label id={setting.key} className="flex scroll-mt-24 items-center gap-2 text-sm">
          Every
          <input type="text" inputMode="numeric" aria-label={`${setting.label}, in ${setting.unit}`} value={editing.draft[setting.key] ?? setting.value}
            onChange={(e) => editing.set(setting, e.target.value)} className="min-h-11 w-20 rounded-lg border border-line bg-surface px-3 text-ink sm:min-h-10" />
          <span className="w-14">{setting.unit}</span>
        </label>
      ) : <span className="text-sm text-muted">A few at a time</span>}
      <Button aria-label={`Run now: ${task.title}`} disabled={busy || task.running} onClick={run}>{task.running ? "Running" : "Run now"}</Button>
    </li>
  );
}

export function ScheduleParts({ section, editing }: { section: SettingSection; editing: Editing }) {
  const client = useQueryClient();
  const toast = useToast();
  const { data, error, refetch } = useQuery({
    queryKey: ["schedules"], queryFn: () => read<{ tasks: Task[] }>("dataSchedules"),
    refetchInterval: ({ state }) => (state.data?.tasks.some((task) => task.running) ? 3000 : 20_000),
  });
  const act = useMutation({
    mutationFn: ({ name, values }: { name: string; values: Record<string, string>; done: string }) => change(name, values),
    onSuccess: (_, { done }) => toast({ text: done }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => client.invalidateQueries({ queryKey: ["schedules"] }),
  });
  const group = section.groups[0];
  if (!data) return error ? <Problem error={error} retry={refetch} /> : <Loading className="h-80" />;
  return (
    <>
      <ul className="rounded-xl border border-line bg-surface">
        {data.tasks.map((task) => (
          <TaskRow key={task.id} task={task} setting={group.fields.find(({ key }) => key === INTERVALS[task.id])} editing={editing} busy={act.isPending}
            run={() => act.mutate({ name: "dataRunTask", values: { task: task.id }, done: `Started: ${task.title}.` })} />
        ))}
      </ul>
      <p className="text-sm text-muted">{group.text}</p>
      <div className="flex flex-wrap gap-2">
        <Button icon="pause" disabled={act.isPending} onClick={() => act.mutate({ name: "dataPauseTasks", values: { pause: "1" }, done: "Every task is paused until you restart them, or Bookbag restarts." })}>Pause every task</Button>
        <Button icon="refresh" disabled={act.isPending} onClick={() => act.mutate({ name: "dataPauseTasks", values: {}, done: "Every task that has something to do is scheduled again." })}>Restart every task</Button>
      </div>
    </>
  );
}

