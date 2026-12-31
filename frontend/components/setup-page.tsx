"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Dialog } from "@/components/dialog";
import { NameField, PasswordField, useEntry, Wrong } from "@/components/entry-pages";
import { Icon, type IconName } from "@/components/icon";
import { partOf, useTest } from "@/components/settings-apps";
import { FieldGrid, Secret, SettingField, TestResult } from "@/components/settings-fields";
import { Choose, EditProvider } from "@/components/settings-providers";
import { useSettings } from "@/components/settings-shell";
import { OldVersion } from "@/components/shell";
import { Button, Field, FIELD, LinkButton, Loading, Problem, TextLink } from "@/components/ui";
import { change, read } from "@/lib/api";
import { foundText, passwordProblem } from "@/lib/entry";
import { useAddress } from "@/lib/hooks";
import { edit, inUse, type Draft, type Provider, type Providers, type SettingGroup, type Settings, type SettingSection } from "@/lib/settings";

const STEPS = 5;

function Step({ number, title, children }: { number: number; title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col items-center gap-6 px-4 py-6 sm:py-12">
      <p className="flex items-center gap-2.5 font-display text-lg font-bold"><img src="images/ll128.png" alt="" width={36} height={36} />Bookbag of Holding</p>
      <main className="flex w-full max-w-[560px] flex-col gap-4.5 rounded-2xl border border-line bg-surface p-5 sm:p-8">
        <div className="flex flex-col gap-2">
          <p className="text-sm font-semibold text-muted">Step {number} of {STEPS}</p>
          <span aria-hidden="true" className="flex gap-1.5">{Array.from({ length: STEPS }, (_, i) => <span key={i} className={`h-1.5 flex-1 rounded-full ${i < number ? "bg-primary" : "bg-sunk"}`} />)}</span>
        </div>
        <h1 className="font-display text-[26px] leading-tight font-bold tracking-tight">{title}</h1>
        {children}
      </main>
    </div>
  );
}

function Buttons({ onBack, onLater, busy, onNext }: { onBack?: () => void; onLater?: () => void; busy?: boolean; onNext: () => void }) {
  return (
    <div className="mt-1.5 flex flex-wrap justify-between gap-2">
      {onBack && <Button onClick={onBack}>Back</Button>}
      <span className="ml-auto flex flex-wrap justify-end gap-2">
        {onLater && <Button kind="quiet" onClick={onLater}>Do this later</Button>}
        <Button kind="primary" disabled={busy} onClick={onNext}>{busy ? "One moment" : "Continue"}</Button>
      </span>
    </div>
  );
}

function Account({ onNext }: { onNext: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const send = useMutation({
    mutationFn: async () => {
      if (username.trim().length < 3) throw new Error("The user name needs at least 3 characters.");
      const problem = passwordProblem(password, again);
      if (problem) throw new Error(problem);
      return change("dataMakeAdmin", { username, password });
    },
    onSuccess: onNext,
  });
  return (
    <Step number={1} title="Make your admin account">
      <form className="flex flex-col gap-4.5" onSubmit={(event) => { event.preventDefault(); send.mutate(); }}>
        <NameField hint="At least 3 characters" value={username} onChange={setUsername} />
        <PasswordField label="Password" hint="At least 8 characters, without spaces" value={password} onChange={setPassword} />
        <PasswordField label="Password again" value={again} onChange={setAgain} />
        {send.error && <Wrong>{send.error.message}</Wrong>}
        <Button type="submit" kind="primary" className="ml-auto" disabled={send.isPending}>Continue</Button>
      </form>
      <p className="text-sm"><OldVersion page="setup" /></p>
    </Step>
  );
}

const setting = (settings: Settings, key: string) => settings.sections.flatMap((s) => s.groups).flatMap((g) => g.fields).find((f) => f.key === key);

/** Saves some settings, and keeps what the server says about all of them */
function useSave(section: string) {
  const client = useQueryClient();
  return async (values: Draft) => {
    if (Object.keys(values).length)
      client.setQueryData(["settings"], await change<Settings>("dataSaveSettings", { section, values: JSON.stringify(values) }));
  };
}

function Hardcover({ settings, onNext }: { settings: Settings; onNext: () => void }) {
  const saved = !!setting(settings, "HC_TOKEN")?.saved;
  const [token, setToken] = useState<string | null>("");
  const save = useSave("sources");
  const test = () => change<{ works: boolean; unsure: boolean; message: string }>("dataTestSource", { source: "hardcover", values: JSON.stringify({ HC_TOKEN: token }) });
  const check = useMutation({ mutationFn: test });
  const next = useMutation({
    mutationFn: async () => {
      if (!token) {
        if (saved && token !== null) return;
        throw new Error("Paste your token first. It is free.");
      }
      const answer = await test();
      // when Hardcover does not answer, Bookbag finds out later whether it works
      if (!answer.works && !answer.unsure) throw new Error(answer.message);
      await save({ HC_TOKEN: token });
    },
    onSuccess: onNext,
  });
  return (
    <Step number={2} title="Connect Hardcover">
      <p>Bookbag gets titles, covers and series from Hardcover. The token is free. <TextLink href="https://hardcover.app/account/api">Get a token</TextLink></p>
      <div className="flex flex-col gap-1.5">
        <span className="text-sm font-semibold">Token</span>
        <Secret label="Token" saved={saved} value={token} onChange={(value) => { setToken(value); check.reset(); next.reset(); }} />
        <span className="text-[13px] text-muted">It gives access to your Hardcover account, so Bookbag never shows it again.</span>
      </div>
      {token && <div><Button disabled={check.isPending} onClick={() => check.mutate()}>{check.isPending ? "Testing" : "Test"}</Button></div>}
      {check.data && !next.error && (check.data.unsure
        ? <p role="status" className="rounded-lg bg-warn px-3 py-2 text-sm text-warn-ink">{check.data.message} You can continue, and Bookbag tests it later.</p>
        : <TestResult result={check.data} />)}
      {(next.error ?? check.error) && <Wrong>{(next.error ?? check.error)!.message}</Wrong>}
      <Buttons busy={next.isPending} onNext={() => next.mutate()} />
    </Step>
  );
}

type Found = { problem: string; found: number; more: boolean };
const FOLDERS = [["EBOOK_DIR", "eBooks", "ebook"], ["AUDIO_DIR", "Audiobooks", "audiobook"], ["DOWNLOAD_DIR", "Finished downloads", "downloads"]] as const;

function Folder({ label, kind, value, onChange }: { label: string; kind: (typeof FOLDERS)[number][2]; value: string; onChange: (value: string) => void }) {
  const [path, setPath] = useState(value.trim());
  useEffect(() => {
    const timer = setTimeout(() => setPath(value.trim()), 500);
    return () => clearTimeout(timer);
  }, [value]);
  const { data, error, isFetching } = useQuery({ queryKey: ["folder", kind, path], queryFn: () => change<Found>("dataLookIn", { kind, path }), enabled: !!path });
  const problem = error?.message ?? data?.problem;
  return (
    <div className="flex flex-col gap-1.5">
      <Field label={label}><input autoComplete="off" autoCapitalize="none" spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} className={FIELD} /></Field>
      <p role="status" className={`min-h-5 text-[13px] ${problem ? "text-bad-ink" : "text-soft-ink"}`}>{!path ? "" : isFetching ? "Looking in this folder" : (problem || (data && foundText(kind, data)))}</p>
    </div>
  );
}

function Folders({ settings, scan, setScan, onBack, onNext }: { settings: Settings; scan: boolean; setScan: (scan: boolean) => void; onBack: () => void; onNext: () => void }) {
  const [draft, setDraft] = useState<Draft>({});
  const save = useSave("folders");
  const value = (key: string) => draft[key] ?? setting(settings, key)?.value ?? "";
  const next = useMutation({
    mutationFn: async () => {
      const paths = FOLDERS.flatMap(([key]) => value(key).split(",")).map((path) => path.trim()).filter(Boolean);
      const { problems } = await change<{ problems: Record<string, string> }>("dataCheckFolders", { values: JSON.stringify({ paths }) });
      const wrong = paths.find((path) => problems[path]?.includes("can not find"));
      if (wrong) throw new Error(`Bookbag can not find ${wrong}. Correct it, or leave it empty for now.`);
      await save(draft);
    },
    onSuccess: onNext,
  });
  return (
    <Step number={3} title="Where are your books?">
      <p>Enter the folders as the computer with Bookbag knows them. In Docker, that is their name inside the container.</p>
      {FOLDERS.map(([key, label, kind]) => <Folder key={key} label={label} kind={kind} value={value(key)} onChange={(path) => { setDraft((now) => ({ ...now, [key]: path })); next.reset(); }} />)}
      <label className="flex min-h-11 items-center gap-2.5"><input type="checkbox" checked={scan} onChange={(e) => setScan(e.target.checked)} className="size-4.5 accent-primary" />Scan these folders when setup is finished</label>
      {next.error && <Wrong>{next.error.message}</Wrong>}
      <Buttons onBack={onBack} busy={next.isPending} onNext={() => next.mutate()} />
    </Step>
  );
}

/** Choose one download app, fill in its settings and test it */
function AppDialog({ section, onClose }: { section: SettingSection; onClose: () => void }) {
  const [group, setGroup] = useState<SettingGroup | null>(null);
  const [draft, setDraft] = useState<Draft>({});
  const test = useTest("dataTestApp", { app: group?.app ?? "" }, group ? partOf(group, draft) : "{}");
  const saveNow = useSave("apps");
  const save = useMutation({ mutationFn: () => saveNow(draft), onSuccess: onClose });
  if (!group)
    return (
      <Dialog title="Which app do you use?" onClose={onClose} buttons={<Button onClick={onClose}>Cancel</Button>}>
        <ul className="flex flex-col gap-2">
          {section.groups.filter((one) => one.switches.length).map((one) => (
            <li key={one.app}>
              <button type="button" className="flex min-h-13 w-full flex-col justify-center rounded-xl border border-line px-4 py-2 text-left hover:bg-sunk" onClick={() => {
                // an app for both kinds of downloads has a switch for each
                const switches = [...one.switches, ...one.fields.filter((field) => /^(NZB|TOR)_DOWNLOADER_/.test(field.key))];
                setDraft(inUse(one, {}) ? {} : Object.fromEntries(switches.map(({ key }) => [key, "1"])));
                setGroup(one);
              }}>
                <span className="font-semibold">{one.title}{inUse(one, {}) && <span className="font-normal text-muted">, in use</span>}</span><span className="text-sm text-muted">{one.text}</span>
              </button>
            </li>
          ))}
        </ul>
      </Dialog>
    );
  const editing = { draft, set: (field: { key: string; value: string }, value: string | null) => setDraft((now) => edit(now, field, value)) };
  return (
    <Dialog title={group.title} onClose={onClose} buttons={
      <>
        <Button disabled={test.busy} onClick={test.start}>{test.busy ? "Testing" : "Test connection"}</Button>
        <Button kind="primary" disabled={save.isPending} onClick={() => save.mutate()}>Save</Button>
      </>
    }>
      <FieldGrid>{group.fields.map((field) => <SettingField key={field.key} setting={field} editing={editing} />)}</FieldGrid>
      {test.result && <TestResult result={test.result} />}
      {save.error && <Wrong>{save.error.message}</Wrong>}
    </Dialog>
  );
}

function Row({ icon, title, text, action }: { icon: IconName; title: string; text: string; action: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line p-4">
      <Icon name={icon} size={22} />
      <div className="min-w-0 flex-1 basis-40 [overflow-wrap:anywhere]"><p className="font-semibold">{title}</p><p className="text-sm text-muted">{text}</p></div>
      {action}
    </div>
  );
}

function Downloading({ settings, onBack, onNext, busy, error }: { settings: Settings; onBack: () => void; onNext: () => void; busy: boolean; error: Error | null }) {
  const { data } = useQuery({ queryKey: ["providers"], queryFn: () => read<Providers>("dataProviders") });
  const [open, setOpen] = useState<"app" | "provider" | Provider | null>(null);
  const section = settings.sections.find((one) => one.name === "apps");
  const apps = section?.groups.filter((group) => inUse(group, {})).map((group) => group.title) ?? [];
  const providers = data?.providers.filter((one) => one.enabled).map((one) => one.name) ?? [];
  const add = (what: "app" | "provider", label: string, some: boolean) => <Button icon={some ? undefined : "plus"} aria-label={label} onClick={() => setOpen(what)}>{some && what === "app" ? "Change" : "Add"}</Button>;
  return (
    <Step number={4} title="How do you download?">
      <p>You need one app that downloads, and one provider to search.</p>
      <Row icon="folder" title="Download app" text={apps.join(", ") || "None yet"} action={add("app", "Choose a download app", apps.length > 0)} />
      <Row icon="search" title="Search provider" text={providers.join(", ") || "None yet"} action={add("provider", "Add a search provider", providers.length > 0)} />
      {error && <Wrong>{error.message}</Wrong>}
      {apps.length && providers.length ? <Buttons onBack={onBack} busy={busy} onNext={onNext} /> : <Buttons onBack={onBack} onLater={onNext} busy={busy} onNext={onNext} />}
      {open === "app" && section && <AppDialog section={section} onClose={() => setOpen(null)} />}
      {open === "provider" && <Choose sites={data?.sites ?? []} onClose={() => setOpen(null)} onChoose={setOpen} />}
      {open && typeof open === "object" && <EditProvider provider={open} isNew onClose={() => setOpen(null)} />}
    </Step>
  );
}

export function SetupPage() {
  const client = useQueryClient();
  const [query, setQuery] = useAddress();
  const { data: entry, error, refetch } = useEntry();
  const inside = !!entry?.admin && entry.users;
  const outside = !!entry?.users && !entry.admin;
  const settings = useSettings(inside);
  const [scan, setScan] = useState(true);
  const go = (step: number) => setQuery({ step: String(step) }, "push");
  const finish = useMutation({
    mutationFn: async () => {
      if (!scan) return false;
      let started = false;
      for (const [key, , kind] of FOLDERS) {
        if (kind === "downloads" || !setting(settings.data!, key)?.value) continue;
        // it can run already, or the folder has a problem that Maintenance explains
        await change("dataScan", { kind, action: "start" }).then(() => (started = true), () => null);
      }
      return started;
    },
    onSuccess: () => go(5),
  });
  useEffect(() => {
    if (outside) window.location.replace("home");
  }, [outside]);
  if (!query || !entry || outside || (inside && !settings.data)) {
    const problem = error ?? settings.error;
    return <div className="mx-auto flex max-w-[560px] flex-col gap-4 px-4 py-12">{problem ? <Problem error={problem} retry={() => (error ? refetch() : settings.refetch())} /> : <Loading className="h-96" />}</div>;
  }
  if (!inside) return <Account onNext={() => { go(2); client.invalidateQueries({ queryKey: ["entry"] }); }} />;
  switch (query.step) {
    case "3": return <Folders settings={settings.data!} scan={scan} setScan={setScan} onBack={() => go(2)} onNext={() => go(4)} />;
    case "4": return <Downloading settings={settings.data!} onBack={() => go(3)} onNext={() => finish.mutate()} busy={finish.isPending} error={finish.error} />;
    case "5": return (
      <Step number={5} title="Bookbag is ready">
        <p>{finish.data ? "Your folders are being scanned. Add authors now, or wait until the scan is finished." : "Add the authors whose books you want."}</p>
        <div className="flex flex-wrap gap-2">
          <LinkButton href="searchForAuthor" kind="primary" icon="plus">Add authors</LinkButton>
          <LinkButton href="bulkAddAuthors">Paste a list of authors</LinkButton>
          <LinkButton href="home" kind="quiet">Go to Home</LinkButton>
        </div>
      </Step>
    );
    default: return <Hardcover settings={settings.data!} onNext={() => go(3)} />;
  }
}
