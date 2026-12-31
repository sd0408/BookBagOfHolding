"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Empty } from "@/components/list";
import { AddApp, Apps } from "@/components/settings-apps";
import { GroupCard, type Editing } from "@/components/settings-fields";
import { ApiKey, CalibreParts, FolderParts, NameParts, ScheduleParts, SourceParts } from "@/components/settings-parts";
import { ProviderList } from "@/components/settings-providers";
import { SettingsShell, useRoomy, useSettings } from "@/components/settings-shell";
import { StatusPage } from "@/components/status-page";
import { useToast } from "@/components/toast";
import { Button, Loading, Problem } from "@/components/ui";
import { change } from "@/lib/api";
import { useAddress } from "@/lib/hooks";
import { edit, unsaved, type Draft, type Settings, type SettingSection } from "@/lib/settings";

/** Shows the setting that someone looked for */
function useTarget(ready: boolean) {
  useEffect(() => {
    if (!ready) return;
    const show = () => {
      const element = document.getElementById(window.location.hash.slice(1));
      if (!element) return;
      for (let box = element.closest("details"); box; box = box.parentElement?.closest("details") ?? null) box.open = true;
      element.scrollIntoView({ block: "center" });
      element.querySelector<HTMLElement>("input, select, button")?.focus({ preventScroll: true });
    };
    // :target only looks at what was there when the page loaded
    const { hash } = window.location;
    if (hash) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      window.location.replace(hash);
    }
    const timer = setTimeout(show, 50);
    window.addEventListener("hashchange", show);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("hashchange", show);
    };
  }, [ready]);
}

function Parts({ section, settings, editing, onAdd }: { section: SettingSection; settings: Settings; editing: Editing; onAdd: () => void }) {
  switch (section.name) {
    case "sources": return <SourceParts section={section} editing={editing} sources={settings.sources} />;
    case "folders": return <FolderParts section={section} editing={editing} />;
    case "names": return <NameParts section={section} editing={editing} />;
    case "calibre": return <CalibreParts section={section} editing={editing} />;
    case "schedules": return <ScheduleParts section={section} editing={editing} />;
    case "apps": {
      const others = section.groups.filter((group) => !group.switches.length);
      return <><Apps section={section} editing={editing} onAdd={onAdd} />{others.map((group) => <GroupCard key={group.title} group={group} editing={editing} />)}</>;
    }
  }
  return (
    <>
      {section.name === "providers" && <ProviderList />}
      {section.groups.map((group) => {
        const key = group.fields.find((field) => field.kind === "key");
        return (
          <GroupCard key={group.title} group={key ? { ...group, fields: group.fields.filter((field) => field !== key) } : group} editing={editing}>
            {key && <ApiKey setting={key} />}
          </GroupCard>
        );
      })}
    </>
  );
}

function Section({ name }: { name: string }) {
  const client = useQueryClient();
  const toast = useToast();
  const { data, error, refetch } = useSettings();
  const [draft, setDraft] = useState<Draft>({});
  const [adding, setAdding] = useState(false);
  const section = data?.sections.find((one) => one.name === name);
  const changed = Object.keys(draft).length > 0;
  const save = useMutation({
    mutationFn: () => change<Settings>("dataSaveSettings", { section: name, values: JSON.stringify(draft) }),
    onSuccess: (answer) => {
      client.setQueryData(["settings"], answer);
      setDraft({});
      toast({ text: "Saved your changes." });
      for (const key of ["session", "schedules", "status"]) client.invalidateQueries({ queryKey: [key] });
    },
  });
  useTarget(!!section);
  useEffect(() => {
    if (!changed) return;
    const warn = (event: Event) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changed]);
  const editing: Editing = {
    draft,
    set: (setting, value) => {
      setDraft((before) => edit(before, setting, value));
      if (save.error) save.reset();
    },
  };
  return (
    <SettingsShell section={section?.title ?? "Settings"} text={section?.text} page="config"
      actions={name === "apps" && section && <Button icon="plus" onClick={() => setAdding(true)}>Add an app</Button>}>
      {!data && (error ? <Problem error={error} retry={refetch} /> : <Loading className="h-96" />)}
      {data && !section && <Empty text="There is no such section in the settings." />}
      {data && section && <Parts section={section} settings={data} editing={editing} onAdd={() => setAdding(true)} />}
      {section && adding && <AddApp section={section} editing={editing} onClose={() => setAdding(false)} />}
      {section && changed && (
        <div role="region" aria-label="Changes that are not saved" className="sticky bottom-20 z-10 flex flex-col gap-2 rounded-xl bg-rail px-4 py-3 text-white shadow-lg ring-1 ring-white/15 lg:bottom-4">
          {save.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{save.error.message}</p>}
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
            <span role="status">{unsaved(section, draft)}</span>
            <span className="flex gap-2 max-sm:ml-auto">
              <button type="button" onClick={() => { setDraft({}); save.reset(); }} className="min-h-11 rounded-lg px-3.5 text-sm font-semibold hover:bg-rail-on sm:min-h-10">Undo</button>
              <button type="button" disabled={save.isPending} onClick={() => save.mutate()} className="min-h-11 rounded-lg bg-[#f2c46b] px-3.5 text-sm font-semibold text-[#3a2500] disabled:opacity-60 sm:min-h-10">{save.isPending ? "Saving" : "Save changes"}</button>
            </span>
          </div>
        </div>
      )}
    </SettingsShell>
  );
}

export function SettingsPage() {
  const [query] = useAddress();
  const roomy = useRoomy();
  if (!query) return <SettingsShell section="" page="config" />;
  const name = query.section ?? "";
  if (name === "status") return <StatusPage />;
  // a phone starts with the list of sections, and a wide screen shows that next to the first one
  if (!name && !roomy) return <SettingsShell section="" page="config" />;
  return <Section name={name || "general"} />;
}
