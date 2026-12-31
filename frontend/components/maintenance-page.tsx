"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Dialog } from "@/components/dialog";
import { Icon, type IconName } from "@/components/icon";
import { kindsFor } from "@/components/add-page";
import { SettingsShell } from "@/components/settings-shell";
import { useToast } from "@/components/toast";
import { Button, Card, Choice, LinkButton, Loading, Problem } from "@/components/ui";
import { change, read, type KindName, type Maintenance, type Scan } from "@/lib/api";
import { ago, KINDS, number, plural } from "@/lib/books";
import { can } from "@/lib/menu";
import { useSession } from "@/lib/session";

/** How far something is that runs in the background */
export function Bar({ label, done, total, what }: { label: string; done: number; total: number; what: string }) {
  const percent = total ? Math.min(100, Math.round((100 * done) / total)) : 0;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <div role="progressbar" aria-label={label} aria-valuenow={percent} className="h-1.5 w-56 max-w-full overflow-hidden rounded-full bg-sunk">
        <div className="h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none" style={{ width: `${percent}%` }} />
      </div>
      <span className="text-sm">{total ? `${number(done)} of ${number(total)} ${what}` : "Starting"}</span>
    </div>
  );
}

function Job({ icon, title, text, children, buttons }: { icon: IconName; title: string; text: ReactNode; children?: ReactNode; buttons: ReactNode }) {
  return (
    <Card className="flex flex-wrap items-start gap-x-4 gap-y-3">
      <span className="pt-0.5 text-soft-ink"><Icon name={icon} size={24} /></span>
      <div className="min-w-0 flex-[1_1_16rem]">
        <h2 className="font-semibold">{title}</h2>
        <p className="mt-0.5 text-sm text-muted">{text}</p>
        {children}
      </div>
      <div className="flex flex-wrap gap-2 max-sm:w-full">{buttons}</div>
    </Card>
  );
}

/** What happened in the last scan, in one sentence */
export function lastScan(scan: Scan, now = Date.now() / 1000) {
  if (!scan.finished) return "";
  const what = { finished: "Finished", stopped: "Stopped", failed: "Failed", "": "Ended" }[scan.result];
  const found = scan.result === "failed" ? "The log says more." : `It found ${plural(scan.new, "new file")}.`;
  return `${what} ${ago(scan.finished, now)}. ${found}`;
}

function Scans({ scans }: { scans: Scan[] }) {
  const client = useQueryClient();
  const toast = useToast();
  const act = useMutation({
    mutationFn: ({ kind, action }: { kind: KindName; action: "start" | "stop" }) => change("dataScan", { kind, action }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { for (const key of ["maintenance", "session"]) client.invalidateQueries({ queryKey: [key] }); },
  });
  return scans.map((scan) => {
    const { label } = KINDS[scan.kind];
    return (
      <Job key={scan.kind} icon={KINDS[scan.kind].icon} title={`Scan the ${label} folder`}
        text={<>Looks for new and missing files{scan.folder && <> in <span className="[overflow-wrap:anywhere]">{scan.folder}</span></>}.</>}
        buttons={scan.running
          ? <Button icon="close" disabled={act.isPending || scan.stopping} onClick={() => act.mutate({ kind: scan.kind, action: "stop" })}>{scan.stopping ? "Stopping" : "Stop"}</Button>
          : <Button icon="refresh" aria-label={`Scan the ${label} folder`} disabled={act.isPending || !!scan.problem} onClick={() => act.mutate({ kind: scan.kind, action: "start" })}>Scan now</Button>}
      >
        <div className="mt-3 empty:hidden">
          {scan.running
            ? scan.total > 0 && scan.done >= scan.total
              ? <p className="text-sm">All folders are done. Bookbag is getting covers now.</p>
              : <Bar label={`Scanning the ${label} folder`} done={scan.done} total={scan.total} what="folders" />
            : scan.problem ? <p className="rounded-lg bg-warn px-3 py-2 text-sm text-warn-ink">{scan.problem}</p>
              : scan.finished ? <p className="text-sm">{lastScan(scan)}</p> : null}
        </div>
      </Job>
    );
  });
}

function ExportDialog({ kinds, onClose }: { kinds: KindName[]; onClose: () => void }) {
  const [kind, setKind] = useState(kinds[0]);
  const [state, setState] = useState("have");
  return (
    <Dialog title="Export a list of books" onClose={onClose} buttons={
      <>
        <Button onClick={onClose}>Close</Button>
        <LinkButton kind="primary" href={`exportBooks?kind=${kind}&state=${state}`}>Download the list</LinkButton>
      </>
    }>
      <p className="text-muted">You get a CSV file that a spreadsheet can open, and that Bookbag can import again.</p>
      {kinds.length > 1 && (
        <fieldset className="flex flex-wrap gap-x-5">
          <legend className="text-sm font-semibold">Format</legend>
          {kinds.map((name) => (
            <label key={name} className="flex min-h-11 items-center gap-2"><input type="radio" name="kind" className="size-4.5" checked={kind === name} onChange={() => setKind(name)} />{KINDS[name].label}s</label>
          ))}
        </fieldset>
      )}
      <div className="flex flex-col gap-2">
        <Choice name="state" title="In your library" text="The books that you have a file of, or marked as yours." checked={state === "have"} onChange={() => setState("have")} />
        <Choice name="state" title="Wanted" text="The books that Bookbag looks for." checked={state === "wanted"} onChange={() => setState("wanted")} />
      </div>
    </Dialog>
  );
}

type Stopping = { action: "restart" | "shutdown"; started: number };

function RestartDialog({ supervised, scanning, first, onStop, onClose }: {
  supervised: boolean; scanning: boolean; first: Stopping["action"]; onStop: (stopping: Stopping) => void; onClose: () => void;
}) {
  const [action, setAction] = useState(supervised ? "restart" : first);
  const stop = useMutation({
    mutationFn: () => change<{ started: number }>("dataRestart", { action }),
    onSuccess: ({ started }) => onStop({ action, started }),
  });
  return (
    <Dialog title={supervised ? "Restart Bookbag?" : "Restart or shut down Bookbag?"} onClose={onClose} buttons={
      <>
        <Button onClick={onClose}>Cancel</Button>
        <Button kind="primary" disabled={stop.isPending} onClick={() => stop.mutate()}>{action === "restart" ? "Restart" : "Shut down"}</Button>
      </>
    }>
      <p className="text-muted">
        Downloads continue in their own apps, and lookups go on afterwards.{scanning && " A scan is running. It stops, and you can start it again later."}
      </p>
      {supervised ? <p className="text-sm text-muted">Bookbag runs in Docker, which always starts it again. To shut it down, stop its container.</p> : (
        <div className="flex flex-col gap-2">
          <Choice name="stop" title="Restart" text="Bookbag is back in about half a minute." checked={action === "restart"} onChange={() => setAction("restart")} />
          <Choice name="stop" title="Shut down" text="Nobody can open Bookbag until you start it again on its computer." checked={action === "shutdown"} onChange={() => setAction("shutdown")} />
        </div>
      )}
      {stop.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{stop.error.message}</p>}
    </Dialog>
  );
}

const PATIENCE = 90; // seconds, after which a restart looks like it went wrong

/** Covers the page until Bookbag is back, because nothing works in the meantime */
function Stopped({ stopping }: { stopping: Stopping }) {
  const [slow, setSlow] = useState(false);
  const restart = stopping.action === "restart";
  useEffect(() => {
    if (!restart) return;
    const start = Date.now();
    const timer = setInterval(async () => {
      if (Date.now() - start > PATIENCE * 1000) setSlow(true);
      const now = await read<Maintenance>("dataMaintenance").catch(() => null);
      if (now && now.started !== stopping.started) window.location.assign("maintenance");
    }, 2000);
    return () => clearInterval(timer);
  }, [restart, stopping.started]);
  return (
    <Dialog title={restart ? "Bookbag is restarting" : "Bookbag is shutting down"} onClose={() => {}}>
      <p role="status">
        {!restart ? "You can close this page. Start Bookbag again on the computer that it runs on."
          : slow ? "This takes longer than usual. Look at the computer that Bookbag runs on, or keep waiting." : "This page continues by itself when Bookbag is back."}
      </p>
      {restart && <span aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-sunk"><span className="block h-full w-1/3 animate-pulse rounded-full bg-primary" /></span>}
    </Dialog>
  );
}

/** What the card of Library Update says about it */
export function updateText(update: NonNullable<Maintenance["update"]>) {
  const { step, paused, done, total } = update;
  if (step === "check" || step === "update")
    return `${step === "check" ? "The check" : "The update"} is ${paused ? "paused" : "running"}, and ${number(done)} of ${number(total)} authors are done.`;
  if (step === "checked") return "The check is finished, and its report waits for you.";
  if (step === "updated") return "Your library has been updated.";
  return "";
}

export function MaintenancePage() {
  const { data: session } = useSession();
  const client = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState<"export" | "restart" | "shutdown" | null>(null);
  const [stopping, setStopping] = useState<Stopping | null>(null);
  const { data, error, refetch } = useQuery({
    queryKey: ["maintenance"],
    queryFn: () => read<Maintenance>("dataMaintenance"),
    refetchInterval: ({ state }) => (state.data?.processing || state.data?.pictures || state.data?.scans.some((scan) => scan.running) ? 2000 : 15_000),
    enabled: !stopping,
  });
  useEffect(() => {
    // the addresses "shutdown" and "restart" lead here to confirm it
    const ask = new URLSearchParams(window.location.search).get("ask");
    if (ask === "restart" || ask === "shutdown") setOpen(ask);
  }, []);
  const start = useMutation({
    mutationFn: (name: "dataProcessDownloads" | "dataFindPictures") => change(name, {}),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => client.invalidateQueries({ queryKey: ["maintenance"] }),
  });
  const kinds = kindsFor(session);
  const mayRestart = !!session && can(session, "config");
  return (
    <SettingsShell section="Maintenance">
      {error && !data && !stopping && <Problem error={error} retry={refetch} />}
      {!data && !error && <Loading className="h-96" />}
      {data && session && (
        <div className="flex flex-col gap-4">
          <Scans scans={data.scans} />
          <Job icon="activity" title="Finished downloads" text="Moves downloads that are ready into your library. Bookbag also does this by itself."
            buttons={<Button icon="refresh" disabled={data.processing || start.isPending} onClick={() => start.mutate("dataProcessDownloads")}>{data.processing ? "Working on it" : "Do it now"}</Button>} />
          <Job icon="grid" title="Missing covers and portraits" text="Looks for the covers of books and the portraits of authors that have none."
            buttons={<Button icon="search" disabled={data.pictures || start.isPending} onClick={() => start.mutate("dataFindPictures")}>{data.pictures ? "Looking for them" : "Look for them"}</Button>} />
          {data.update && (
            <Job icon="refresh" title="Library update" text="Gets better details for the books that you already have. You can undo it."
              buttons={<LinkButton href="libraryUpdate" label="Open the library update">Open</LinkButton>}>
              {data.update.step && <p className="mt-2 text-sm">{updateText(data.update)}</p>}
            </Job>
          )}
          {data.update && (
            <Job icon="review" title="Library cleanup" text="Deletes books that no source knows and that you have no file of. You see the list first."
              buttons={<LinkButton href="libraryCleanup">See the list</LinkButton>} />
          )}
          {(can(session, "manage_books") || can(session, "search")) && (
            <Job icon="rows" title="Import and export" text="Moves a list of your books in or out as a CSV file."
              buttons={
                <>
                  {can(session, "search") && <LinkButton href="bulkAddAuthors?tab=csv" label="Import a CSV file">Import</LinkButton>}
                  {can(session, "manage_books") && kinds.length > 0 && <Button aria-label="Export a CSV file" onClick={() => setOpen("export")}>Export</Button>}
                </>
              } />
          )}
          {mayRestart && (
            <Job icon="gear" title={data.supervised ? "Restart" : "Restart or shut down"} text="Running downloads continue in their own apps."
              buttons={<Button kind="danger" onClick={() => setOpen("restart")}>{data.supervised ? "Restart" : "Restart or shut down"}</Button>} />
          )}
        </div>
      )}
      {open === "export" && <ExportDialog kinds={kinds} onClose={() => setOpen(null)} />}
      {data && mayRestart && (open === "restart" || open === "shutdown") && (
        <RestartDialog supervised={data.supervised} scanning={data.scans.some((scan) => scan.running)} first={open}
          onStop={(next) => { setOpen(null); setStopping(next); }} onClose={() => setOpen(null)} />
      )}
      {stopping && <Stopped stopping={stopping} />}
    </SettingsShell>
  );
}
