"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ActivityShell, SELECT, useParts } from "@/components/activity";
import { Icon } from "@/components/icon";
import { Empty, FilterBox, Grid, LoadingRows, More } from "@/components/list";
import { useToast } from "@/components/toast";
import { Button, Problem } from "@/components/ui";
import { change, type Lookup, type LookupList } from "@/lib/api";
import { ahead, authorLink, bookLink, plural } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const SHOW = { unfinished: "Waiting", problems: "Problems", finished: "Finished", all: "All" };
const LOOKS: Record<string, string> = {
  Running: "bg-info text-info-ink", Waiting: "bg-warn text-warn-ink", Retrying: "bg-warn text-warn-ink",
  "Needs attention": "bg-bad text-bad-ink", Failed: "bg-bad text-bad-ink", "Not found": "bg-bad text-bad-ink", Done: "bg-soft text-soft-ink",
};
const NAMES: Record<string, string> = { Pending: "In line", Running: "Running now", Retrying: "Will try again" };

export function nextTry(job: Pick<Lookup, "front" | "next">, now = Date.now() / 1000) {
  if (!job.front) return "";
  return job.next > now ? `Next try ${ahead(job.next - now)}` : "When its turn comes";
}

function What({ job }: { job: Lookup }) {
  const link = job.key && (job.type === "author" ? authorLink(job.key) : bookLink(job.key));
  return (
    <span className="block">
      <span className="font-semibold [overflow-wrap:anywhere]">{link ? <a href={link} className="hover:underline">{job.title}</a> : job.title}</span>
      <span className="block text-sm text-muted">{job.what}</span>
    </span>
  );
}

function Status({ job }: { job: Lookup }) {
  return (
    <span className="block max-w-md">
      <span className={`inline-block rounded-full px-2.5 py-1 text-[13px] leading-none font-semibold ${LOOKS[job.status] ?? "bg-sunk text-muted"}`}>
        {NAMES[job.status] ?? job.status}
      </span>
      <span className="mt-1 block text-[13px] text-muted empty:hidden">
        {[job.reason, job.tries > 0 && `${plural(job.tries, "failed try", "failed tries")}.`].filter(Boolean).join(" ")}
      </span>
    </span>
  );
}

const DONE = { retry: "Bookbag tries it again.", cancel: "Cancelled the lookup.", front: "Moved to the front." };

export function LookupsPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const wide = useWide(900);
  const client = useQueryClient();
  const toast = useToast();
  const show = address?.show && address.show in SHOW ? address.show : "unfinished";
  const q = address?.q ?? "";
  const { list, first, rows } = useParts<LookupList, Lookup>("dataLookups", toQuery({ show, q }), (part) => part.lookups, { enabled: !!address, every: 10_000 });
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["activity"] });
    client.invalidateQueries({ queryKey: ["session"] });
  };
  const act = useMutation({
    mutationFn: ({ job, action }: { job: Lookup; action: keyof typeof DONE }) => change<{ hold: string }>("dataChangeLookup", { id: String(job.id), action }),
    onSuccess: ({ hold }, { action }) => toast({ text: `${DONE[action]} ${hold}`.trim() }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: refresh,
  });
  const release = useMutation({
    mutationFn: () => change("dataEndHold", {}),
    onSuccess: () => toast({ text: "Trying again now. If a source still refuses, Bookbag waits again." }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: refresh,
  });
  const button = (job: Lookup, action: keyof typeof DONE, text: string) =>
    job[action] && <Button aria-label={`${text}: ${job.title}`} disabled={act.isPending} onClick={() => act.mutate({ job, action })}>{text}</Button>;
  return (
    <ActivityShell tab="Metadata queue" alone page="metadataQueue">
      <p className="text-muted">
        Bookbag asks the book sources about these authors and books, one at a time.
        {first && first.hardcoverLeft !== null && ` Hardcover has ${plural(first.hardcoverLeft, "request")} left today.`}
      </p>
      {first?.hold && (
        <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl bg-warn p-4 text-warn-ink">
          <Icon name="warn" />
          <span className="min-w-0 flex-[1_1_16rem]">{first.hold}</span>
          {session?.admin && first.canEndHold && <Button icon="refresh" disabled={release.isPending} onClick={() => release.mutate()}>Try again now</Button>}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter lookups" text={q} onChange={(text) => setAddress({ q: text })} />
        <select aria-label="Show" value={show} onChange={(e) => setAddress({ show: e.target.value === "unfinished" ? "" : e.target.value })} className={SELECT}>
          {Object.entries(SHOW).map(([name, text]) => <option key={name} value={name}>{text}</option>)}
        </select>
      </div>
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first?.total === 0 && <Empty text={q || show !== "unfinished" ? "No lookup matches." : "Nothing waits for a book source."} />}
      {!!first?.total && (
        <div className={list.isPlaceholderData ? "opacity-60" : ""}>
          <Grid rows={rows} wide={wide}
            columns={[
              { title: "Author or book", cell: (job) => <What job={job} /> },
              { title: "Asked for by", cell: (job) => <span className="text-muted">{job.by || "Bookbag itself"}</span> },
              { title: "State", cell: (job) => <Status job={job} /> },
              { title: "Next try", cell: (job) => <span className="text-muted">{nextTry(job)}</span> },
            ]}
            actions={session?.admin ? (job) => (
              <>
                {button(job, "retry", "Try again")}
                {button(job, "front", "Move to front")}
                {button(job, "cancel", "Cancel")}
              </>
            ) : undefined}
          />
          <More shown={rows.length} total={first.total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="lookups" />
        </div>
      )}
    </ActivityShell>
  );
}
