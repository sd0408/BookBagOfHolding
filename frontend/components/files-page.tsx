"use client";

import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { KindCell, SELECT, useParts } from "@/components/activity";
import { StateBadge, useRefreshBooks } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Dialog } from "@/components/dialog";
import { Empty, FilterBox, Grid, LoadingRows, More, SelectionBar } from "@/components/list";
import { Bar } from "@/components/maintenance-page";
import { ReviewShell } from "@/components/review-page";
import { useToast } from "@/components/toast";
import { Button, FIELD, Loading, Problem, TextLink } from "@/components/ui";
import { change, read, type FileChoice, type FileList, type LooseFile } from "@/lib/api";
import { bookLink, KIND_NAMES, KINDS, number, plural, size } from "@/lib/books";
import { toQuery, useAddress, useSlowly, useWide } from "@/lib/hooks";
import { can } from "@/lib/menu";
import { useSession } from "@/lib/session";

const SHOW = { unmatched: "Without a book", ignored: "Ignored", matched: "Matched" };

function MatchDialog({ file, onIgnore, onClose }: { file: LooseFile; onIgnore: () => void; onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const [q, setQ] = useState("");
  const [text, type] = useSlowly(q, setQ);
  const [chosen, choose] = useState<FileChoice | null>(null);
  const found = useQuery({
    queryKey: ["fileChoices", file.id, q],
    queryFn: () => read<{ books: FileChoice[] }>(`dataFileChoices?${new URLSearchParams({ id: file.id, q })}`),
    placeholderData: keepPreviousData,
  });
  const match = useMutation({
    mutationFn: (book: FileChoice) => change<{ title: string; problem: string }>("dataMatchFile", { id: file.id, BookID: book.id }),
    onSuccess: ({ title, problem }, book) => {
      toast(problem ? { text: problem, bad: true } : { text: `Saved. This file is ${title}.`, link: { href: bookLink(book.id), label: "Open" } });
      onClose();
    },
    onSettled: refresh,
  });
  const books = found.data?.books ?? [];
  const have = chosen?.states[file.kind] === "have";
  return (
    <Dialog title="Which book is this file?" onClose={onClose} buttons={
      <>
        <Button onClick={onIgnore}>Ignore this file</Button>
        <Button kind="primary" disabled={!chosen || match.isPending} onClick={() => chosen && match.mutate(chosen)}>Use this book</Button>
      </>
    }>
      <p className="rounded-lg bg-sunk px-3 py-2 font-mono text-[13px] [overflow-wrap:anywhere]">{file.name}</p>
      <input type="search" aria-label="Search your library" placeholder="Search your library by title or author" className={`${FIELD} flex-none`}
        value={text} onChange={(e) => { type(e.target.value); choose(null); }} />
      {found.error && !found.data && <Problem error={found.error} retry={found.refetch} />}
      {found.isPending && <Loading className="h-40" />}
      {found.data && !books.length && <p className="text-muted">{q ? "No book matches." : "No book in your library looks like this file. Search for it above."}</p>}
      {books.length > 0 && (
        <fieldset className={found.isPlaceholderData ? "opacity-60" : ""}>
          <legend className="pb-2 text-sm font-semibold text-muted">{q ? "Books that match" : "Books that look like it"}</legend>
          <div className="flex flex-col gap-2">
            {books.map((book) => (
              <label key={book.id} className={`flex items-center gap-3 rounded-xl border px-3 py-2 ${chosen?.id === book.id ? "border-primary bg-soft/40" : "border-line hover:bg-sunk"}`}>
                <input type="radio" name="book" className="size-4.5 flex-none" checked={chosen?.id === book.id} onChange={() => choose(book)} />
                <span className="w-9 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
                <span className="min-w-0 flex-1">
                  <span className="line-clamp-2 font-semibold">{book.title}</span>
                  <span className="block text-sm text-muted">{[book.author, book.released].filter(Boolean).join(", ")}</span>
                </span>
                {book.states[file.kind] && <StateBadge state={book.states[file.kind]!} />}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {have && <p className="rounded-lg bg-warn px-3 py-2 text-warn-ink">You already have this {KINDS[file.kind].label}. Bookbag then uses this file instead of the other one, and deletes nothing.</p>}
      {match.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{match.error.message}</p>}
      <p className="text-sm">
        <TextLink href={`searchForAuthor?${new URLSearchParams({ name: [file.title, file.author].filter(Boolean).join(" ") })}`}>The book is not in my library yet</TextLink>
      </p>
    </Dialog>
  );
}

const DONE = { ignore: "Bookbag ignores this file from now on.", unignore: "The file is in the list again.", forget: "Removed it from the list. The file is still in its folder." };
const DONE_MANY = { ignore: "ignored from now on.", unignore: "in the list again.", forget: "removed from the list. They are still in their folders." };

export function FilesPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const wide = useWide(900);
  const toast = useToast();
  const refresh = useRefreshBooks();
  const [open, setOpen] = useState<LooseFile | null>(null);
  const [more, setMore] = useState<LooseFile | null>(null);
  const [ticked, setTicked] = useState(new Map<number | string, LooseFile>());
  const { q = "", kind = "" } = address ?? {};
  const show = address?.show && address.show in SHOW ? address.show : "unmatched";
  const { list, first, rows } = useParts<FileList, LooseFile>("dataFiles", toQuery({ show, kind, q }), (part) => part.files, {
    enabled: !!address, every: (query) => (query.state.data?.pages[0]?.trying.running ? 2000 : false) });
  const may = !!session && can(session, "status");
  const act = useMutation({
    mutationFn: ({ files, action }: { files: LooseFile[]; action: keyof typeof DONE }) =>
      change<{ count: number }>("dataChangeFile", { ids: files.map((file) => file.id).join(","), action }),
    onSuccess: ({ count }, { files, action }) => {
      toast({ text: files.length === 1 ? DONE[action] : `${plural(count, "file")}: ${DONE_MANY[action]}` });
      setTicked(new Map());
    },
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { setMore(null); setOpen(null); refresh(); },
  });
  const again = useMutation({
    mutationFn: (file: LooseFile) => change<{ bookId: string; title: string; problem: string }>("dataTryFile", { id: file.id }),
    onSuccess: ({ bookId, title, problem }) => toast(
      !bookId ? { text: "Bookbag still does not know which book this is." }
      : problem ? { text: problem, bad: true } : { text: `Found it. This file is ${title}.`, link: { href: bookLink(bookId), label: "Open" } }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { setMore(null); refresh(); },
  });
  const all = useMutation({
    mutationFn: () => change("dataTryFile", { id: "all" }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: refresh,
  });
  const many = (action: keyof typeof DONE) => act.mutate({ files: [...ticked.values()], action });
  const tick = (some: LooseFile[], on: boolean) => {
    const next = new Map(ticked);
    for (const file of some) if (on) next.set(file.id, file); else next.delete(file.id);
    setTicked(next);
  };
  const trying = first?.trying;
  const filtered = !!(q || kind);
  return (
    <ReviewShell tab="Files without a book" page="unmatchedFiles">
      <p className="text-muted">A scan found these files, and could not tell which book they are. Bookbag never changes or deletes them here.</p>
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter files" text={q} onChange={(text) => setAddress({ q: text })} />
        <select aria-label="Show" value={show} onChange={(e) => { setTicked(new Map()); setAddress({ show: e.target.value === "unmatched" ? "" : e.target.value }); }} className={SELECT}>
          {Object.entries(SHOW).map(([name, text]) => <option key={name} value={name}>{text}</option>)}
        </select>
        {session?.audio && (
          <select aria-label="Format" value={kind} onChange={(e) => setAddress({ kind: e.target.value })} className={SELECT}>
            <option value="">Format: any</option>
            {KIND_NAMES.map((name) => <option key={name} value={name}>{KINDS[name].label}</option>)}
          </select>
        )}
        {may && show === "unmatched" && !!first?.total && (
          <Button icon="refresh" className="sm:ml-auto" disabled={all.isPending || trying?.running} onClick={() => all.mutate()}>Try all again</Button>
        )}
      </div>
      {trying?.running ? <Bar label="Trying all files again" done={trying.done} total={trying.total} what="files" />
        : !!trying?.total && show === "unmatched" && <p role="status" className="text-sm text-muted">Bookbag tried {plural(trying.total, "file")} again and found the book of {number(trying.matched)}.</p>}
      {ticked.size > 0 && (
        <SelectionBar what="files" count={ticked.size} onClear={() => setTicked(new Map())}>
          {show === "ignored" ? <Button disabled={act.isPending} onClick={() => many("unignore")}>Stop ignoring</Button> : (
            <>
              <Button icon="block" disabled={act.isPending} onClick={() => many("ignore")}>Ignore</Button>
              <Button icon="close" disabled={act.isPending} onClick={() => many("forget")}>Remove from this list</Button>
            </>
          )}
        </SelectionBar>
      )}
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first?.total === 0 && <Empty text={filtered || show !== "unmatched" ? "No file matches." : "Every file that Bookbag found has a book."} />}
      {!!first?.total && (
        <div className={list.isPlaceholderData ? "opacity-60" : ""}>
          <Grid rows={rows} wide={wide}
            selection={may && show !== "matched" ? { what: "file", name: (file) => file.name, chosen: ticked, select: tick } : undefined}
            columns={[
              { title: "File", cell: (file) => (
                <span className="block min-w-48">
                  <span className="block font-mono text-[13px] font-semibold [overflow-wrap:anywhere]">{file.name}</span>
                  <span className="block text-[13px] text-muted [overflow-wrap:anywhere]">{file.folder}</span>
                </span>
              ) },
              show === "matched"
                ? { title: "Its book", cell: (file) => (file.match ? <TextLink href={bookLink(file.match.id)}>{file.match.title}</TextLink> : <span className="text-muted">The book is gone</span>) }
                : { title: "Bookbag read it as", cell: (file) => (
                  <span className="block [overflow-wrap:anywhere]">{file.title || <span className="text-muted">No title</span>}<span className="block text-sm text-muted">{file.author || "No author"}</span></span>
                ) },
              { title: "Format", cell: (file) => <KindCell kind={file.kind} /> },
              { title: "Size", cell: (file) => <span className="whitespace-nowrap">{size(file.size)}</span> },
            ]}
            actions={may && show !== "matched" ? (file) => (show === "ignored"
              ? <Button aria-label={`Stop ignoring ${file.name}`} disabled={act.isPending} onClick={() => act.mutate({ files: [file], action: "unignore" })}>Stop ignoring</Button>
              : (
                <>
                  <Button aria-label={`Choose the book for ${file.name}`} onClick={() => setOpen(file)}>Choose the book</Button>
                  <Button aria-label={`More for ${file.name}`} icon="more" onClick={() => setMore(file)} />
                </>
              )) : undefined}
          />
          <More shown={rows.length} total={first.total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="files" />
        </div>
      )}
      {open && <MatchDialog file={open} onIgnore={() => act.mutate({ files: [open], action: "ignore" })} onClose={() => setOpen(null)} />}
      {more && (
        <Dialog title="This file" onClose={() => setMore(null)}>
          <p className="rounded-lg bg-sunk px-3 py-2 font-mono text-[13px] [overflow-wrap:anywhere]">{more.folder}/{more.name}</p>
          {([
            ["Try again", "Helps after you added the author or the book.", () => again.mutate(more)],
            ["Ignore this file", "Bookbag does not ask about it any more.", () => act.mutate({ files: [more], action: "ignore" })],
            ["Remove from this list", "It comes back when a scan finds it again without a book.", () => act.mutate({ files: [more], action: "forget" })],
          ] as const).map(([title, text, run]) => (
            <button key={title} type="button" disabled={act.isPending || again.isPending} onClick={run} className="rounded-xl border border-line p-3.5 text-left hover:bg-sunk disabled:opacity-60">
              <span className="block font-semibold">{title}</span>
              <span className="block text-sm text-muted">{text}</span>
            </button>
          ))}
        </Dialog>
      )}
    </ReviewShell>
  );
}

