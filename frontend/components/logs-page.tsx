"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { SELECT } from "@/components/activity";
import { Dialog } from "@/components/dialog";
import { Empty, FilterBox } from "@/components/list";
import { SettingsShell } from "@/components/settings-shell";
import { useToast } from "@/components/toast";
import { Button, LinkButton, Loading, Problem } from "@/components/ui";
import { change, read } from "@/lib/api";
import { number } from "@/lib/books";
import { toQuery, useAddress } from "@/lib/hooks";
import type { LogList, LogMessage } from "@/lib/settings";

const LEVELS: Record<string, { label: string; look: string }> = {
  DEBUG: { label: "Detail", look: "text-muted" },
  INFO: { label: "Info", look: "text-muted" },
  WARNING: { label: "Warning", look: "rounded-md bg-warn px-1.5 font-semibold text-warn-ink" },
  ERROR: { label: "Error", look: "rounded-md bg-bad px-1.5 font-semibold text-bad-ink" },
};

function Message({ row }: { row: LogMessage }) {
  const level = LEVELS[row.level] ?? LEVELS.ERROR;
  return (
    <li className="border-t border-line first:border-0">
      <details>
        <summary className="grid cursor-pointer list-none grid-cols-[auto_auto_1fr] gap-x-2.5 gap-y-0.5 px-4 py-2 text-sm hover:bg-sunk md:grid-cols-[10rem_4.5rem_5.5rem_1fr] [&::-webkit-details-marker]:hidden">
          <span className="whitespace-nowrap text-muted tabular-nums">{row.time}</span>
          <span><span className={level.look}>{level.label}</span></span>
          <span className="text-muted">{row.place}</span>
          <span className="col-span-3 [overflow-wrap:anywhere] whitespace-pre-line md:col-span-1">{row.message}</span>
        </summary>
        <p className="px-4 pb-2.5 text-[13px] text-muted">From {row.where}, in the thread {row.thread}.</p>
      </details>
    </li>
  );
}

export function LogsPage() {
  const [query, setQuery] = useAddress();
  const client = useQueryClient();
  const toast = useToast();
  const [paused, setPaused] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [limit, setLimit] = useState(0);
  const text = query ? toQuery({ q: query.q ?? "", level: query.level ?? "", place: query.from ?? "", limit: limit ? String(limit) : "" }) : "";
  const { data, error, refetch } = useQuery({
    queryKey: ["logs", text], queryFn: () => read<LogList>(`dataLogs?${text}`), enabled: !!query, placeholderData: keepPreviousData,
    refetchInterval: paused ? false : 3000,
  });
  const act = useMutation({
    mutationFn: ({ name, values }: { name: string; values: Record<string, string> }) => change(name, values),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { setClearing(false); client.invalidateQueries({ queryKey: ["logs"] }); },
  });
  const filtered = !!(query?.q || query?.from || query?.level);
  return (
    <SettingsShell section="Logs" page="logs" text={data && `The last ${number(data.kept)} messages. Older ones are in ${data.folder}.`} actions={
      <>
        <LinkButton href="downloadLog">Save a copy</LinkButton>
        <Button kind="danger" onClick={() => setClearing(true)}>Clear</Button>
      </>
    }>
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Find a message" text={query?.q ?? ""} onChange={(q) => setQuery({ q })} />
        <select aria-label="Level" className={SELECT} value={query?.level ?? "INFO"} onChange={(e) => setQuery({ level: e.target.value === "INFO" ? "" : e.target.value })}>
          <option value="INFO">Info and above</option><option value="WARNING">Warnings and errors</option><option value="ERROR">Errors</option><option value="DEBUG">Everything</option>
        </select>
        <select aria-label="From" className={SELECT} value={query?.from ?? ""} onChange={(e) => setQuery({ from: e.target.value })}>
          <option value="">From everywhere</option>{data?.places.map((place) => <option key={place}>{place}</option>)}
        </select>
        <Button icon={paused ? "refresh" : "pause"} onClick={() => setPaused(!paused)}>{paused ? "Continue" : "Pause"}</Button>
        <label className="flex min-h-11 items-center gap-2 text-sm font-semibold">
          <input type="checkbox" role="switch" className="size-5 accent-primary" disabled={!data || act.isPending} checked={!!data?.details}
            onChange={(e) => act.mutate({ name: "dataLogLevel", values: e.target.checked ? { details: "1" } : {} })} />
          Log every detail
        </label>
      </div>
      {!data && (error ? <Problem error={error} retry={refetch} /> : <Loading className="h-96" />)}
      {data && !data.messages.length && <Empty text={filtered ? "No message matches this." : "The log is empty."} />}
      {data && data.messages.length > 0 && (
        <>
          <ul aria-label="Messages" className="-mx-4 border-y border-line bg-surface sm:mx-0 sm:rounded-xl sm:border">{data.messages.map((row) => <Message key={row.id} row={row} />)}</ul>
          {data.total > data.messages.length && <Button onClick={() => setLimit(data.messages.length + 300)}>Show older messages</Button>}
        </>
      )}
      {clearing && (
        <Dialog title="Clear the log?" onClose={() => setClearing(false)} buttons={
          <><Button onClick={() => setClearing(false)}>Cancel</Button><Button kind="primary" disabled={act.isPending} onClick={() => act.mutate({ name: "dataClearLogs", values: {} })}>Clear the log</Button></>
        }>
          <p>This deletes the log files too. Save a copy first if you want to report a bug.</p>
        </Dialog>
      )}
    </SettingsShell>
  );
}
