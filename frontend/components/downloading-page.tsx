"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ActivityShell, BookCell, CancelDialog, KindCell, useMayChange, useParts } from "@/components/activity";
import { Empty, Grid, LoadingRows, More } from "@/components/list";
import { Button, LinkButton, Problem } from "@/components/ui";
import { read, type Progress, type RunningDownload, type RunningList } from "@/lib/api";
import { appName } from "@/lib/books";
import { useWide } from "@/lib/hooks";

/** Undefined while we ask, and null when the app does not say */
export function progressText(percent: number | null | undefined, app: string) {
  if (app === "BLACKHOLE") return "In the folder of your download app";
  if (percent === undefined) return "";
  if (percent === null) return "Progress unknown";
  if (percent === 0) return "Waiting to start";
  return percent === 100 ? "Finished, Bookbag files it soon" : `${percent}%`;
}

function Bar({ row, percent }: { row: RunningDownload; percent: number | null | undefined }) {
  const text = progressText(percent, row.app);
  if (!percent) return <span className="text-muted">{text}</span>;
  return (
    <span className="flex items-center gap-2.5">
      <span role="progressbar" aria-label={`Progress of ${row.title}`} aria-valuenow={percent} className="h-1.5 w-28 flex-none overflow-hidden rounded-full bg-sunk">
        <span className="block h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none" style={{ width: `${percent}%` }} />
      </span>
      <span>{text}</span>
    </span>
  );
}

export function DownloadingPage() {
  const wide = useWide(900);
  const client = useQueryClient();
  const mayChange = useMayChange();
  const [cancelling, cancel] = useState<RunningDownload | "all" | null>(null);
  const { list, first, rows } = useParts<RunningList, RunningDownload>("dataRunning", "", (part) => part.downloads, { every: 30_000 });
  const ids = rows.map((row) => row.id).join(",");
  // this asks the download apps, so the list does not wait for it
  const { data: now } = useQuery({
    queryKey: ["activity", "progress", ids],
    queryFn: () => read<Progress>(`dataProgress?ids=${ids}`),
    enabled: !!ids,
    refetchInterval: 5000,
    placeholderData: keepPreviousData,
  });
  const total = first?.total;
  useEffect(() => {
    if (now && total !== undefined && now.total !== total) {
      client.invalidateQueries({ queryKey: ["activity", "dataRunning"] });
      client.invalidateQueries({ queryKey: ["session"] });
    }
  }, [now, total, client]);
  return (
    <ActivityShell tab="Downloading" page="activeDownloads">
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {total === 0 && (
        <Empty text="Nothing is downloading."><LinkButton href="manage">See what Bookbag looks for</LinkButton></Empty>
      )}
      {!!total && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-muted">Updates by itself every few seconds.</p>
            {mayChange && total > 1 && <Button kind="danger" onClick={() => cancel("all")}>Cancel all</Button>}
          </div>
          <div>
            <Grid rows={rows} wide={wide}
              columns={[
                { title: "Book", cell: (row) => <BookCell row={row} /> },
                { title: "Format", cell: (row) => <KindCell kind={row.kind} /> },
                { title: "Downloading with", cell: (row) => appName(row.app) },
                { title: "Found at", cell: (row) => row.provider },
                { title: "Progress", cell: (row) => <Bar row={row} percent={now?.progress[row.id]} /> },
              ]}
              actions={mayChange ? (row) => <Button aria-label={`Cancel ${row.title}`} onClick={() => cancel(row)}>Cancel</Button> : undefined}
            />
            <More shown={rows.length} total={total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="downloads" />
          </div>
        </>
      )}
      {cancelling && <CancelDialog download={cancelling === "all" ? undefined : cancelling} count={total} onClose={() => cancel(null)} />}
    </ActivityShell>
  );
}
