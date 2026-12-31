"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Dialog } from "@/components/dialog";
import { SettingsShell } from "@/components/settings-shell";
import { useToast } from "@/components/toast";
import { Button, Card, Heading, Loading, Problem } from "@/components/ui";
import { change, read } from "@/lib/api";
import { ago, number, size } from "@/lib/books";
import { copy } from "@/lib/copy";
import type { Status } from "@/lib/settings";

const space = (bytes: number) => (bytes >= 1024 ** 4 ? `${(bytes / 1024 ** 4).toFixed(1)} TB` : size(bytes) || "0 MB");

/** What helps to find a bug, without anything private */
export const report = (status: Status) => [
  `Bookbag of Holding ${status.version}${status.docker ? ", in Docker" : ""}`,
  `Python ${status.python}, SQLite ${status.sqlite}`,
  `Database version ${status.database.version}, ${space(status.database.size)}`,
  status.system,
].join("\n");

export function StatusPage() {
  const client = useQueryClient();
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const { data, error, refetch } = useQuery({ queryKey: ["status"], queryFn: () => read<Status>("dataStatus"), refetchInterval: 60_000 });
  const reset = useMutation({
    mutationFn: () => change<Status>("dataResetCounters", {}),
    onSuccess: (answer) => client.setQueryData(["status"], answer),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => setAsking(false),
  });
  const rows: [string, string][] = data ? [
    ["Version", data.version],
    ["Python", data.python],
    ["Database", `${space(data.database.size)}, version ${data.database.version}`],
    ["Started", ago(data.started)],
    ...data.disks.map((disk): [string, string] => [`Disk of ${disk.names.join(", ")}`, `${space(disk.free)} free of ${space(disk.total)}`]),
    ...(data.hardcoverLeft === null ? [] : [["Hardcover requests left today", number(data.hardcoverLeft)] as [string, string]]),
    ["Google Books requests today", data.google.limit ? `${number(data.google.used)} of ${number(data.google.limit)}` : number(data.google.used)],
  ] : [];
  return (
    <SettingsShell section="System status" page="config" actions={data && (
      <Button onClick={() => copy(report(data)).then((done) => toast({ text: done ? "Copied. You can paste it in a bug report now." : "Your browser did not allow this.", bad: !done }))}>Copy for a bug report</Button>
    )}>
      {!data && (error ? <Problem error={error} retry={refetch} /> : <Loading className="h-80" />)}
      {data && (
        <>
          <Card>
            <dl>
              {rows.map(([name, value]) => (
                <div key={name} className="flex flex-wrap gap-x-4 gap-y-0.5 border-t border-line py-2.5 first:border-0 first:pt-0 last:pb-0">
                  <dt className="w-64 text-muted">{name}</dt><dd className="font-semibold">{value}</dd>
                </div>
              ))}
            </dl>
          </Card>
          <Card className="flex flex-col gap-4">
            <Heading>Downloads for each provider</Heading>
            {data.providers.length ? (
              <table className="w-full">
                <thead><tr className="text-left text-[13px] text-muted"><th scope="col" className="pb-2 font-semibold">Provider</th><th scope="col" className="pb-2 text-right font-semibold">Books</th><th scope="col" className="pb-2 text-right font-semibold">Failed</th></tr></thead>
                <tbody>
                  {data.providers.map((row) => (
                    <tr key={row.id} className="border-t border-line"><th scope="row" className="py-2.5 text-left font-semibold [overflow-wrap:anywhere]">{row.name}</th><td className="text-right">{number(row.books)}</td><td className="text-right">{number(row.failed)}</td></tr>
                  ))}
                </tbody>
              </table>
            ) : <p className="text-muted">Nothing has been downloaded yet.</p>}
            {data.providers.some((row) => row.books > 0) && <div><Button onClick={() => setAsking(true)}>Reset the counters</Button></div>}
          </Card>
        </>
      )}
      {asking && (
        <Dialog title="Reset the counters?" onClose={() => setAsking(false)} buttons={
          <><Button onClick={() => setAsking(false)}>Cancel</Button><Button kind="primary" disabled={reset.isPending} onClick={() => reset.mutate()}>Reset</Button></>
        }>
          <p>The number of books from each provider starts at 0 again. The failed downloads come from the history, so they stay.</p>
        </Dialog>
      )}
    </SettingsShell>
  );
}
