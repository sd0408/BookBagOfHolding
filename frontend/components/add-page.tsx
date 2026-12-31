"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { KindBoxes, Portrait } from "@/components/author-actions";
import { Dialog } from "@/components/dialog";
import { FileButton } from "@/components/file-button";
import { SourceChoice } from "@/components/find-book";
import { Icon } from "@/components/icon";
import { Tabs } from "@/components/list";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Card, Choice, FIELD, Heading, LinkButton, Loading, LoadingBar, Problem } from "@/components/ui";
import { change, read, type CsvRow, type FoundAuthor, type KindName, type ListStatus, type Session } from "@/lib/api";
import { authorLink, bookLink, KIND_NAMES, number, plural, rights } from "@/lib/books";
import { useAddress, useSlowly } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import { can } from "@/lib/menu";

const MAX_AUTHORS = 500;
const TABS = { book: "Books", author: "Authors", list: "Paste a list", csv: "CSV file" } as const;
type Tab = keyof typeof TABS;
const Wrong = ({ error }: { error: Error | null }) =>
  error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{error.message}</p>;

/** The kinds that this person may ask for */
export const kindsFor = (session?: Session) =>
  KIND_NAMES.filter((kind) => session && can(session, kind === "ebook" ? "ebook" : "audio") && (kind === "ebook" || session.audio));

// ONE AUTHOR

export function AddOne({ author, session, onClose }: { author: FoundAuthor; session: Session; onClose: () => void }) {
  const offered = kindsFor(session);
  const may = rights(session);
  const [what, setWhat] = useState<"all" | "new" | "none">("new");
  const [kinds, setKinds] = useState<KindName[]>(offered.slice(0, 1));
  const add = useMutation({
    mutationFn: () => change<{ id: string }>("dataAddAuthor", { name: author.name, what, kinds: what === "none" ? "" : kinds.join(",") }),
    onSuccess: ({ id }) => window.location.assign(authorLink(id)),
  });
  return (
    <Dialog title={`Add ${author.name}`} onClose={onClose} buttons={
      <>
        <Button onClick={onClose}>Cancel</Button>
        <Button kind="primary" disabled={add.isPending || add.isSuccess || (what !== "none" && !kinds.length)} onClick={() => add.mutate()}>Add author</Button>
      </>
    }>
      <div className="flex flex-col gap-2">
        {may.get && <Choice name="what" title="Follow, and get every book" text="All of their books go on the Wanted list." checked={what === "all"} onChange={() => setWhat("all")} />}
        <Choice name="what" title="Follow, and get new books only" text="Older books are shown as skipped, and you can get each one later." checked={what === "new"} onChange={() => setWhat("new")} />
        <Choice name="what" title="Only add the author" text="Nothing is downloaded until you ask for a book." checked={what === "none"} onChange={() => setWhat("none")} />
      </div>
      {what !== "none" && <KindBoxes offered={offered} kinds={kinds} onChange={setKinds} />}
      <Wrong error={add.error} />
    </Dialog>
  );
}

function OneAuthor({ session, q, source, ask }: { session: Session; q: string; source: string; ask: (q: string, source: string) => void }) {
  const [name, setName] = useState(q);
  const [where, setWhere] = useState(source);
  const [adding, setAdding] = useState<FoundAuthor | null>(null);
  const found = useQuery({
    queryKey: ["findAuthors", q, source],
    queryFn: () => read<{ authors: FoundAuthor[] }>(`dataFindAuthors?${new URLSearchParams({ q, source })}`),
    enabled: !!q,
    staleTime: 300_000,
    refetchOnWindowFocus: false,
    retry: false,
  });
  return (
    <div className="flex flex-col gap-4">
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(name.trim(), where); }}>
        <input type="search" required minLength={2} aria-label="Name of the author" placeholder="Name of the author" className={`${FIELD} max-w-xl`} value={name} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" kind="primary" icon="search" disabled={found.isFetching}>Search</Button>
      </form>
      <SourceChoice value={where} onChange={(next) => { setWhere(next); if (q) ask(q, next); }} />
      {found.isFetching && <LoadingBar text="Asking the book sources." />}
      {found.error && !found.isFetching && <Problem error={found.error} retry={found.refetch} />}
      {found.data && !found.isFetching && (
        <Card>
          <Heading>{found.data.authors.length ? `Authors named ${q}` : "No author was found"}</Heading>
          {!found.data.authors.length && (
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <p className="text-muted">Check the spelling, or try another source. You can also add the name as it is.</p>
              <Button icon="plus" onClick={() => setAdding({ name: q, knownFor: [], id: "" })}>Add {q}</Button>
            </div>
          )}
          <ul className="mt-2">
            {found.data.authors.map((author) => (
              <li key={author.name} className="flex items-center gap-3 border-t border-line py-3 first:border-0">
                <Portrait name={author.name} src="" className="size-11 text-sm" />
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{author.name}</span>
                  <span className="line-clamp-2 text-sm text-muted">Known for {author.knownFor.join(", ")}</span>
                </span>
                {author.id ? <LinkButton href={authorLink(author.id)} label={`Open ${author.name}`}>Open</LinkButton>
                  : <Button icon="plus" aria-label={`Add ${author.name}`} onClick={() => setAdding(author)}>Add</Button>}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {adding && <AddOne author={adding} session={session} onClose={() => setAdding(null)} />}
    </div>
  );
}

// A LIST

/** The names in a pasted list, in the same way as parse_author_list in bulkadd.py */
export function names(text: string) {
  const found = new Map<string, string>();
  for (const line of text.split(/[\r\n;]+/)) {
    const name = line.trim().replace(/^["']+|["']+$/g, "").split(/\s+/).filter(Boolean).join(" ");
    if (name && !name.startsWith("#") && !found.has(name.toLowerCase())) found.set(name.toLowerCase(), name);
  }
  return [...found.values()];
}

/** A csv file can have more columns than the names */
export const firstColumn = (text: string) =>
  text.split(/\r?\n/).map((line) => /^\s*(?:"((?:[^"]|"")*)"|([^,]*))/.exec(line)!.slice(1).find((part) => part !== undefined)).join("\n");

function PasteList({ session, onStart }: { session: Session; onStart: () => void }) {
  const offered = kindsFor(session);
  const may = rights(session);
  const options: [value: string, title: string][] = [
    ["", "Only add the authors"], // the first is the default, and that must never get every book
    ...(may.get ? [
      ...(offered.includes("audiobook") ? [["audiobook", "Get every audiobook"] as [string, string]] : []),
      ...(offered.includes("ebook") ? [["ebook", "Get every eBook"] as [string, string]] : []),
      ...(offered.length > 1 ? [["audiobook,ebook", "Get both"] as [string, string]] : []),
    ] : []),
  ];
  const [kinds, setKinds] = useState(options[0][0]);
  const [text, setText] = useState("");
  const list = names(text);
  const [count, setCount] = useState(0);
  const [, typeCount] = useSlowly("0", (value) => setCount(Number(value)));
  const edit = (next: string) => { setText(next); typeCount(String(names(next).length)); };
  const estimate = useQuery({
    queryKey: ["estimate", count],
    queryFn: () => read<{ message: string }>(`bulkAddEstimate?count=${count}`),
    enabled: count > 0,
    placeholderData: keepPreviousData,
  });
  const start = useMutation({ mutationFn: () => change("dataAddAuthors", { names: text, kinds }), onSuccess: onStart });
  const tooMany = list.length > MAX_AUTHORS;
  return (
    <form className="grid gap-5 lg:grid-cols-[1fr_20rem]" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
      <Card className="flex flex-col gap-3">
        <label className="flex flex-col gap-1.5">
          <span className="text-sm font-semibold">Author names, one on each line</span>
          <textarea rows={12} className={`${FIELD} py-2`} value={text} onChange={(e) => edit(e.target.value)} placeholder={"Gene Wolfe\nUrsula K. Le Guin"} />
        </label>
        <p className={`text-sm ${tooMany ? "text-bad-ink" : "text-muted"}`}>{plural(list.length, "author")}. A list can have up to {MAX_AUTHORS}.</p>
        <div className="self-start">
          <FileButton accept=".txt,.csv,text/plain" choose={(file) => { file.text().then((text) => edit(file.name.toLowerCase().endsWith(".csv") ? firstColumn(text) : text)); }}><Icon name="folder" />Load from a file</FileButton>
        </div>
      </Card>
      <Card className="flex flex-col gap-3 self-start">
        <Heading>For these authors</Heading>
        {options.map(([value, title]) => (
          <label key={value} className={`flex min-h-11 items-center gap-3 rounded-xl border px-3.5 font-semibold ${kinds === value ? "border-primary bg-soft/40" : "border-line hover:bg-sunk"}`}>
            <input type="radio" name="kinds" className="size-4.5" checked={kinds === value} onChange={() => setKinds(value)} />
            {title}
          </label>
        ))}
        {count > 0 && <p className="text-sm text-muted">{estimate.data?.message}</p>}
        <Wrong error={start.error} />
        <Button type="submit" kind="primary" icon="plus" disabled={!list.length || tooMany || start.isPending}>
          Add {list.length ? plural(list.length, "author") : "authors"}
        </Button>
      </Card>
    </form>
  );
}

type Line = { name: string; id?: string; result: string; look: string };

/** Every author of the list with what came of them */
export function lines(status: ListStatus): Line[] {
  return [
    ...status.not_found.map((name) => ({ name, result: "Not found", look: "bg-bad text-bad-ink" })),
    ...status.waiting.map((a) => ({ name: a.name, id: a.authorid, result: "Waiting", look: "bg-info text-info-ink" })),
    ...status.stopped.map((name) => ({ name, result: "Left out", look: "bg-sunk text-muted" })),
    ...status.added.map((a) => ({ name: a.name, id: a.authorid, result: "Added", look: "bg-soft text-soft-ink" })),
    ...status.existing.map((a) => ({ name: a.name, id: a.authorid, result: "Already there", look: "bg-sunk text-muted" })),
  ];
}

function Progress({ status, again }: { status: ListStatus; again: () => void }) {
  const toast = useToast();
  const client = useQueryClient();
  const stop = useMutation({
    mutationFn: () => change("dataStopAuthors", {}),
    onSuccess: () => client.invalidateQueries({ queryKey: ["listStatus"] }),
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  const copy = (what: string[]) =>
    navigator.clipboard?.writeText(what.join("\n")).then(
      () => toast({ text: "The names are copied." }),
      () => toast({ text: "Your browser did not allow copying.", bad: true }),
    ) ?? toast({ text: "Copying only works when Bookbag has a secure https address.", bad: true });
  const numbers: [string, number][] = [
    ["Authors added", status.added.length], ["Books added", status.books_added],
    ["Audiobooks wanted", status.audio_wanted], ["eBooks wanted", status.ebook_wanted], ["Not found", status.not_found.length],
  ];
  const left = [...status.not_found, ...status.stopped];
  return (
    <div className="flex flex-col gap-4">
      <Card className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p role="status">
            <span className="font-semibold">{number(status.processed)} of {number(status.total)} done</span>
            {status.running && <span className="ml-2 text-muted">{status.stopping ? "Stopping" : status.current && `Loading books by ${status.current}`}</span>}
          </p>
          {status.running ? <Button kind="danger" disabled={status.stopping || stop.isPending} onClick={() => stop.mutate()}>Stop</Button>
            : <Button kind="primary" icon="plus" onClick={again}>Add another list</Button>}
        </div>
        <progress aria-label="Authors done" value={status.processed} max={status.total}
          className="h-1.5 w-full overflow-hidden rounded-full bg-sunk [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-sunk [&::-webkit-progress-value]:bg-primary" />
        {status.running && <p className="text-sm text-muted">You can leave this page. The work goes on, and this page keeps the result.</p>}
      </Card>
      {status.error && <Wrong error={new Error(status.error)} />}
      {status.notice && <p className="rounded-xl bg-warn p-4 text-warn-ink">{status.notice}</p>}
      <Card>
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-5">
          {numbers.map(([label, n]) => (
            <div key={label} className="flex flex-col-reverse">
              <dt className="text-sm font-semibold">{label}</dt>
              <dd className="font-display text-2xl font-bold">{number(n)}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <ul className="rounded-xl border border-line bg-surface">
        {lines(status).map((line) => (
          <li key={line.name} className="flex min-h-14 items-center gap-3 border-t border-line px-4 py-2 first:border-0">
            <span className="min-w-0 flex-1 truncate font-semibold">{line.name}</span>
            <span className={`rounded-full px-2.5 py-1 text-[13px] leading-none font-semibold ${line.look}`}>{line.result}</span>
            {line.id ? <LinkButton href={authorLink(line.id)} label={`Open ${line.name}`}>Open</LinkButton>
              : <LinkButton href={`bulkAddAuthors?q=${encodeURIComponent(line.name)}`} icon="search" label={`Search for ${line.name}`}><span className="hidden sm:inline">Search by hand</span></LinkButton>}
          </li>
        ))}
      </ul>
      {left.length > 0 && <div><Button onClick={() => copy(left)}>Copy the names that were not added</Button></div>}
    </div>
  );
}

function List({ session }: { session: Session }) {
  const client = useQueryClient();
  const [again, setAgain] = useState(false);
  const { data: status, error, refetch } = useQuery({
    queryKey: ["listStatus"],
    queryFn: () => read<ListStatus>("bulkAddAuthorsStatus"),
    refetchInterval: ({ state }) => (state.data?.running ? 2000 : false),
  });
  if (error && !status) return <Problem error={error} retry={refetch} />;
  if (!status) return <Loading className="h-72" />;
  if (status.running || (status.total && !again)) return <Progress status={status} again={() => setAgain(true)} />;
  return <PasteList session={session} onStart={() => { client.invalidateQueries({ queryKey: ["listStatus"] }); setAgain(false); }} />;
}

// A CSV FILE

type Fate = "ready" | "lookup" | "nothing" | "skip";
export function fate(row: CsvRow, kinds: KindName[]): Fate {
  if (!row.title || !row.author) return "skip";
  if (!row.match) return "lookup";
  return kinds.some((kind) => ["skipped", "ignored"].includes(row.match!.states[kind] ?? "")) ? "ready" : "nothing";
}
const FATES: Record<Fate, [string, string]> = {
  ready: ["Ready", "bg-soft text-soft-ink"], lookup: ["Will be looked up", "bg-info text-info-ink"],
  nothing: ["Nothing to do", "bg-sunk text-muted"], skip: ["Left out", "bg-sunk text-muted"],
};
const SHOWN = 200;

function CsvFile({ session }: { session: Session }) {
  const toast = useToast();
  const client = useQueryClient();
  const offered = kindsFor(session);
  const [kinds, setKinds] = useState<KindName[]>(offered.slice(0, 1));
  const load = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.set("file", file);
      return change<{ rows: CsvRow[] }>("dataReadCsv", form);
    },
  });
  const rows = load.data?.rows ?? [];
  const useful = rows.filter((row) => ["ready", "lookup"].includes(fate(row, kinds)));
  const save = useMutation({
    mutationFn: () => change<{ wanted: number; waiting: number }>("dataImportCsv", {
      kinds: kinds.join(","), rows: JSON.stringify(useful.map((row) => ({ id: row.match?.id ?? "", title: row.title, author: row.author }))),
    }),
    onSuccess: ({ wanted, waiting }) => {
      client.invalidateQueries({ queryKey: ["books"] });
      load.reset();
      toast({
        text: [wanted && `${plural(wanted, "book")} went on the Wanted list.`, waiting && `${plural(waiting, "book")} must be looked up first.`].filter(Boolean).join(" ") || "There was nothing to do.",
        link: waiting ? { href: "metadataQueue", label: "See the queue" } : undefined,
      });
    },
  });
  return (
    <Card className="flex flex-col gap-5">
      <div className="flex flex-col items-center gap-3 rounded-xl border-2 border-dashed border-line px-4 py-10 text-center"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); const file = e.dataTransfer.files[0]; if (file) load.mutate(file); }}>
        <Icon name="folder" size={28} />
        <p><span className="block font-semibold">Drop a CSV file here</span>
          <span className="text-muted">Bookbag reads the title, author and ISBN columns. A file from Goodreads works too.</span></p>
        <FileButton accept=".csv,text/csv" choose={(file) => load.mutate(file)}>Choose a file</FileButton>
      </div>
      {load.isPending && <LoadingBar text="Comparing the file with your library." />}
      <Wrong error={load.error} />
      {rows.length > 0 && (
        <>
          <Heading>Check before you import</Heading>
          <ul className="rounded-xl border border-line">
            {rows.slice(0, SHOWN).map((row, i) => {
              const [text, look] = FATES[fate(row, kinds)];
              return (
                <li key={i} className="grid items-center gap-x-4 gap-y-1 border-t border-line px-4 py-2.5 first:border-0 sm:grid-cols-[3fr_3fr_9.5rem]">
                  <span className="min-w-0 font-semibold break-words">{[row.title || "No title", row.author || "no author"].join(", ")}</span>
                  <span className="min-w-0 text-muted">
                    {row.match ? <a href={bookLink(row.match.id)} className="hover:underline">{row.match.title}, {row.match.author}</a> : "Not in Bookbag yet"}
                  </span>
                  <span className={`justify-self-start rounded-full px-2.5 py-1 text-[13px] leading-none font-semibold ${look}`}>{text}</span>
                </li>
              );
            })}
          </ul>
          {rows.length > SHOWN && <p className="text-sm text-muted">{number(rows.length - SHOWN)} more rows are in the file, and Bookbag imports them too.</p>}
          <div className="max-w-md"><KindBoxes offered={offered} kinds={kinds} onChange={setKinds} /></div>
          <Wrong error={save.error} />
          <div><Button kind="primary" icon="plus" disabled={!useful.length || !kinds.length || save.isPending} onClick={() => save.mutate()}>Import {plural(useful.length, "book")}</Button></div>
        </>
      )}
    </Card>
  );
}

const tabsFor = (session?: Session) => (Object.keys(TABS) as Tab[]).filter((tab) => tab !== "csv" || rights(session).get);

/** The ways to add something. The books are on a page of their own, see search-page.tsx */
export function AddTabs({ now, session, open }: { now: Tab; session?: Session; open: (tab: Tab) => void }) {
  return <Tabs label="How to add" tabs={tabsFor(session).map((name) => ({ name: TABS[name], on: now === name, open: () => open(name) }))} />;
}

export function AddPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const tab = tabsFor(session).find((name) => name !== "book" && name === address?.tab) ?? "author";
  return (
    <Shell current="Authors" title={rights(session).friend ? "Request books by an author" : "Add books and authors"} page="bulkAddAuthors">
      <AddTabs now={tab} session={session} open={(name) => (name === "book" ? window.location.assign("searchForAuthor") : setAddress({ tab: name === "author" ? "" : name, q: "" }))} />
      {(!session || !address) && <Loading className="h-72" />}
      {session && address && tab === "author" && (
        <OneAuthor key={address.q ?? ""} session={session} q={address.q ?? ""} source={address.source ?? ""} ask={(q, source) => setAddress({ q, source })} />
      )}
      {session && address && tab === "list" && <List session={session} />}
      {session && address && tab === "csv" && <CsvFile session={session} />}
    </Shell>
  );
}
