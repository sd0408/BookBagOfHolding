"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { ActivityShell, SELECT, useMayChange, useParts } from "@/components/activity";
import { useRefreshBooks } from "@/components/book-actions";
import { Dialog } from "@/components/dialog";
import { Empty, FilterBox, Grid, LoadingRows, More } from "@/components/list";
import { useToast } from "@/components/toast";
import { Button, Problem, TextLink } from "@/components/ui";
import { change, type BlockedList, type BlockedRelease } from "@/lib/api";
import { bookLink, KINDS, moment, plural } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";

function For({ row }: { row: BlockedRelease }) {
  if (!row.works) return <span className="text-warn-ink">Your settings allow it</span>;
  if (!row.onlyThisBook) return <span>Every book</span>;
  return <span>Only the {KINDS[row.kind].label} of {row.bookId ? <TextLink href={bookLink(row.bookId)}>{row.title}</TextLink> : "a book that is gone"}</span>;
}

export function BlockedPage() {
  const [address, setAddress] = useAddress();
  const wide = useWide(900);
  const mayChange = useMayChange();
  const toast = useToast();
  const refresh = useRefreshBooks();
  const [clearing, clear] = useState(false);
  const { q = "", reason = "" } = address ?? {};
  const { list, first, rows } = useParts<BlockedList, BlockedRelease>("dataBlocked", toQuery({ q, reason }), (part) => part.releases, { enabled: !!address });
  const allow = useMutation({
    mutationFn: (row: BlockedRelease | null) => change<{ count: number }>("dataUnblock", row ? { id: String(row.id) } : { id: "all", reason }),
    onSuccess: ({ count }, row) => toast({ text: row ? `Bookbag may download ${row.release} again.` : `Bookbag may download ${plural(count, "release")} again.` }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { clear(false); refresh(); },
  });
  const reasonName = first?.reasons.find((r) => r.id === reason)?.name;
  return (
    <ActivityShell tab="Blocked" page="blocklist">
      <p className="text-muted">Bookbag does not download these releases again. You can still take one yourself.</p>
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter releases" text={q} onChange={(text) => setAddress({ q: text })} />
        {((first?.reasons.length ?? 0) > 1 || reason) && (
          <select aria-label="Reason" value={reason} onChange={(e) => setAddress({ reason: e.target.value })} className={SELECT}>
            <option value="">Reason: any</option>
            {first?.reasons.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </select>
        )}
        {mayChange && !!first?.total && !q && <Button kind="danger" className="sm:ml-auto" onClick={() => clear(true)}>Clear the list</Button>}
      </div>
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first?.total === 0 && <Empty text={q || reason ? "No release matches." : "No release is blocked."} />}
      {!!first?.total && (
        <div className={list.isPlaceholderData ? "opacity-60" : ""}>
          <Grid rows={rows} wide={wide}
            columns={[
              { title: "Release", cell: (row) => <span className="font-semibold [overflow-wrap:anywhere]">{row.release || row.title}</span> },
              { title: "Reason", cell: (row) => row.reason },
              { title: "Blocked for", cell: (row) => <For row={row} /> },
              { title: "Found at", cell: (row) => row.provider },
              { title: "Blocked on", cell: (row) => <span className="whitespace-nowrap">{moment(row.date)}</span> },
            ]}
            actions={mayChange ? (row) => <Button aria-label={`Allow ${row.release} again`} disabled={allow.isPending} onClick={() => allow.mutate(row)}>Allow again</Button> : undefined}
          />
          <More shown={rows.length} total={first.total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="releases" />
        </div>
      )}
      {clearing && (
        <Dialog title={`Allow ${plural(first?.total ?? 0, "release")} again?`} onClose={() => clear(false)} buttons={
          <>
            <Button onClick={() => clear(false)}>Keep them blocked</Button>
            <Button kind="danger" disabled={allow.isPending} onClick={() => allow.mutate(null)}>Clear the list</Button>
          </>
        }>
          <p className="text-muted">
            {reason ? `This clears the releases with the reason “${reasonName ?? reason}”. ` : ""}Bookbag can then pick releases again that failed before, or that someone blocked.
          </p>
        </Dialog>
      )}
    </ActivityShell>
  );
}
