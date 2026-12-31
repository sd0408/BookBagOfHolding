"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Dialog } from "@/components/dialog";
import { Empty, Grid } from "@/components/list";
import { Secret, Switch, TestResult } from "@/components/settings-fields";
import { useRoomy } from "@/components/settings-shell";
import { useToast } from "@/components/toast";
import { Button, Field, FIELD, Loading, Problem } from "@/components/ui";
import { change, read, type KindName } from "@/lib/api";
import { KIND_NAMES, KINDS, number } from "@/lib/books";
import type { Provider, Providers, ProviderType } from "@/lib/settings";

const TYPES: Record<ProviderType, { label: string; text: string }> = {
  newznab: { label: "Newznab", text: "An indexer for Usenet" },
  torznab: { label: "Torznab", text: "An indexer for torrents, such as one from Jackett or Prowlarr" },
  rss: { label: "RSS or wish list", text: "A feed with releases, or a list with books that you want" },
  torrent: { label: "Torrent site", text: "" },
  direct: { label: "Direct download", text: "" },
};
const EMPTY: Provider = {
  id: "", type: "newznab", name: "", host: "", enabled: true, kinds: ["audiobook", "ebook"], order: 0, pause: null, saved: false, limit: 0,
  used: 0, path: "", manual: false, advanced: {},
};
const ADVANCED = [
  ["generalSearch", "Name of the general search"], ["bookSearch", "Name of the search for eBooks"], ["audioSearch", "Name of the search for audiobooks"],
  ["bookCategories", "Categories for eBooks"], ["audioCategories", "Categories for audiobooks"], ["extended", "Extended results"],
];

const clock = (seconds: number) => new Date(seconds * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });

function State({ provider }: { provider: Provider }) {
  if (!provider.enabled) return <span className="text-muted">Off</span>;
  if (provider.pause) return <span className="rounded-md bg-warn px-2 py-0.5 text-warn-ink">Paused until {clock(provider.pause.until)}</span>;
  return <span className="rounded-md bg-soft px-2 py-0.5 text-soft-ink">On</span>;
}

export function Choose({ sites, onChoose, onClose }: { sites: Provider[]; onChoose: (provider: Provider) => void; onClose: () => void }) {
  const row = "flex min-h-13 w-full flex-col justify-center rounded-xl border border-line px-4 py-2 text-left hover:bg-sunk";
  return (
    <Dialog title="What do you want to add?" onClose={onClose} buttons={<Button onClick={onClose}>Cancel</Button>}>
      <ul className="flex flex-col gap-2">
        {(["newznab", "torznab", "rss"] as const).map((type) => (
          <li key={type}><button type="button" className={row} onClick={() => onChoose({ ...EMPTY, type })}><span className="font-semibold">{TYPES[type].label}</span><span className="text-sm text-muted">{TYPES[type].text}</span></button></li>
        ))}
        {sites.map((site) => (
          <li key={site.id}><button type="button" className={row} onClick={() => onChoose({ ...site, enabled: true })}><span className="font-semibold">{site.name}</span><span className="text-sm text-muted">{TYPES[site.type].label}</span></button></li>
        ))}
      </ul>
    </Dialog>
  );
}

export function EditProvider({ provider, isNew, onClose }: { provider: Provider; isNew: boolean; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const [values, setValues] = useState({ ...provider, order: String(provider.order), limit: String(provider.limit), key: "" as string | null });
  const set = (next: Partial<typeof values>) => { setValues((now) => ({ ...now, ...next })); test.reset(); };
  const indexer = provider.type === "newznab" || provider.type === "torznab";
  const site = provider.type === "torrent" || provider.type === "direct";
  const about = { id: provider.id, was: provider.host };
  const sent = () => ({ ...about, values: JSON.stringify(values) });
  const test = useMutation({ mutationFn: () => change<{ works: boolean; seconds: number }>("dataTestProvider", sent()) });
  const act = useMutation({
    mutationFn: (action: "save" | "remove") => change<Providers>(action === "save" ? "dataSaveProvider" : "dataRemoveProvider", action === "save" ? sent() : about),
    onSuccess: (answer, action) => {
      client.setQueryData(["providers"], answer);
      toast({ text: `${action === "save" ? "Saved" : "Removed"} ${values.name || "the provider"}.` });
      onClose();
    },
  });
  const title = isNew ? `Add ${site ? provider.name : provider.type === "rss" ? "an RSS feed or wish list" : `a ${TYPES[provider.type].label} provider`}` : provider.name;
  const result = test.error ? { works: false, message: test.error.message }
    : test.data && { works: test.data.works, message: test.data.works ? `It works. The answer took ${test.data.seconds} seconds.` : "It did not work. Check the address and the key. The log says more." };
  return (
    <Dialog title={title} onClose={onClose} buttons={
      <>
        {!isNew && <Button kind="danger" className="mr-auto" disabled={act.isPending} onClick={() => act.mutate("remove")}>Remove</Button>}
        <Button disabled={test.isPending || act.isPending} onClick={() => test.mutate()}>{test.isPending ? "Testing" : "Test"}</Button>
        <Button kind="primary" disabled={act.isPending} onClick={() => act.mutate("save")}>Save</Button>
      </>
    }>
      {!site && <Field label="Name"><input className={FIELD} value={values.name} onChange={(e) => set({ name: e.target.value })} /></Field>}
      <Field label="Address"><input className={FIELD} autoComplete="off" spellCheck={false} value={values.host} onChange={(e) => set({ host: e.target.value })} /></Field>
      {provider.type === "direct" && <Field label="Path of the search" hint="Such as search.php."><input className={FIELD} value={values.path} onChange={(e) => set({ path: e.target.value })} /></Field>}
      {indexer && <div className="flex flex-col gap-1.5"><span className="text-sm font-semibold">API key</span><Secret label="API key" saved={provider.saved} value={values.key} onChange={(key) => set({ key })} /></div>}
      <fieldset className="flex flex-wrap gap-x-5">
        <legend className="text-sm font-semibold">Used for</legend>
        {KIND_NAMES.map((kind: KindName) => (
          <label key={kind} className="flex min-h-11 items-center gap-2">
            <input type="checkbox" className="size-4.5 accent-primary" checked={values.kinds.includes(kind)} onChange={(e) => set({ kinds: e.target.checked ? [...values.kinds, kind] : values.kinds.filter((k) => k !== kind) })} />{KINDS[kind].label}s
          </label>
        ))}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Priority" hint="Between equally good releases, Bookbag takes the one with the higher number."><input className={FIELD} inputMode="numeric" value={values.order} onChange={(e) => set({ order: e.target.value })} /></Field>
        {indexer && <Field label="Searches a day" hint="0 if you don't know it. Then Bookbag uses what the indexer says, or a careful guess."><input className={FIELD} inputMode="numeric" value={values.limit} onChange={(e) => set({ limit: e.target.value })} /></Field>}
      </div>
      {!site && !isNew && <Switch label="Use this provider" on={values.enabled} onChange={(enabled) => set({ enabled })} />}
      {indexer && !isNew && (
        <details>
          <summary className="min-h-8 cursor-pointer text-sm font-semibold text-soft-ink">Advanced: search types and categories</summary>
          <Switch label="Set these by hand" hint="Otherwise Bookbag asks the provider what it can do." on={values.manual} onChange={(manual) => set({ manual })} />
          <div className="mt-2 grid gap-4 sm:grid-cols-2">
            {ADVANCED.map(([name, label]) => (
              <Field key={name} label={label}><input className={`${FIELD} disabled:opacity-60`} disabled={!values.manual} value={values.advanced[name] ?? ""} onChange={(e) => set({ advanced: { ...values.advanced, [name]: e.target.value } })} /></Field>
            ))}
          </div>
        </details>
      )}
      {result && <TestResult result={result} />}
      {act.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{act.error.message}</p>}
    </Dialog>
  );
}

export function ProviderList() {
  const client = useQueryClient();
  const toast = useToast();
  const wide = useRoomy();
  const { data, error, refetch } = useQuery({ queryKey: ["providers"], queryFn: () => read<Providers>("dataProviders") });
  const [open, setOpen] = useState<{ provider: Provider; isNew: boolean } | "choose" | null>(null);
  const again = useMutation({
    mutationFn: (id: string) => change<Providers>("dataUnpauseProviders", { id }),
    onSuccess: (answer) => client.setQueryData(["providers"], answer),
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  if (!data) return error ? <Problem error={error} retry={refetch} /> : <Loading className="h-60" />;
  const add = <Button kind="primary" icon="plus" onClick={() => setOpen("choose")}>Add a provider</Button>;
  return (
    <>
      {data.providers.filter((provider) => provider.enabled && provider.pause).map((provider) => (
        <div key={provider.id} role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-warn p-4 text-warn-ink">
          <span className="min-w-0 [overflow-wrap:anywhere]">Bookbag stopped asking {provider.name} for now: {provider.pause?.reason}</span>
          <Button disabled={again.isPending} onClick={() => again.mutate(provider.id)}>Ask it again</Button>
        </div>
      ))}
      {data.providers.length ? (
        <>
          <Grid wide={wide} rows={data.providers} columns={[
            { title: "Name", cell: (p) => <span className="font-semibold [overflow-wrap:anywhere]">{p.name}</span> },
            { title: "Type", cell: (p) => TYPES[p.type].label },
            { title: "State", cell: (p) => <State provider={p} />, className: "whitespace-nowrap" },
            { title: "Used for", cell: (p) => p.kinds.map((kind) => `${KINDS[kind].label}s`).join(", ") },
            { title: "Today", cell: (p) => p.limit > 0 && `${number(p.used)} of ${number(p.limit)}` },
          ]} actions={(p) => <Button aria-label={`Edit ${p.name}`} onClick={() => setOpen({ provider: p, isNew: false })}>Edit</Button>} />
          <div>{add}</div>
        </>
      ) : <Empty text="Bookbag has nowhere to look for books yet.">{add}</Empty>}
      {open === "choose" && <Choose sites={data.sites} onClose={() => setOpen(null)} onChoose={(provider) => setOpen({ provider, isNew: true })} />}
      {open && open !== "choose" && <EditProvider {...open} onClose={() => setOpen(null)} />}
    </>
  );
}
