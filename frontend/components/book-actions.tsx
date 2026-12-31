"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { useToast } from "@/components/toast";
import { Button, Choice } from "@/components/ui";
import { change, type KindName, type State } from "@/lib/api";
import { KINDS, KIND_NAMES, plural, releasesLink, rights, STATES } from "@/lib/books";
import { useSession } from "@/lib/session";

const LOOKS: Record<State, string> = {
  have: "bg-soft text-soft-ink",
  wanted: "bg-warn text-warn-ink",
  downloading: "bg-info text-info-ink",
  skipped: "bg-sunk text-muted",
  ignored: "bg-sunk text-muted",
};

export function StateBadge({ state }: { state: State }) {
  return (
    <span className={`inline-block rounded-full px-2.5 py-1 text-[13px] leading-none font-semibold whitespace-nowrap ${LOOKS[state]}`}>
      {STATES[state]}
    </span>
  );
}

/** What the actions need to know about a book */
export type Subject = { id: string; title: string; kinds: KindName[] };
export type Action = "get" | "skip" | "own" | "remove";

/** Everything on the page that shows the state of a book */
export function useRefreshBooks() {
  const client = useQueryClient();
  return () => {
    for (const key of ["books", "book", "bookChoices", "wanted", "authors", "author", "authorSeries", "series", "session", "requests", "search", "findBooks", "activity", "downloads"]) client.invalidateQueries({ queryKey: [key] });
  };
}

type Got = { count: number; searching: boolean; providers: boolean };

/** Gets books in one step, also when they are skipped */
export function useGetBooks() {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const { friend } = rights(useSession().data);
  const requests = friend ? { href: "bookRequests", label: "My requests" } : undefined;
  return useMutation({
    mutationFn: ({ books, kinds, search }: { books: Subject[]; kinds: KindName[]; search: boolean }) =>
      change<Got>("dataGetBooks", {
        BookIDs: books.map((book) => book.id).join(","),
        kinds: kinds.join(","),
        search: search ? "1" : "",
      }),
    onSuccess: (got, { books, kinds, search }) => {
      refresh();
      const what = books.length === 1 ? books[0].title : plural(got.count, "book");
      if (!got.count) return toast({ text: "There was nothing to do. You have it, or it is downloading." });
      if (got.searching)
        return toast({
          text: `Searching for ${what}.`,
          link: requests ?? (books.length === 1 && kinds.length === 1
            ? { href: releasesLink(books[0].id, kinds[0]), label: "Choose a release" }
            : undefined),
        });
      toast({
        text: search && !got.providers
          ? `${what} is on the Wanted list. No search provider is switched on, so nothing can look for it yet.`
          : friend ? `You asked for ${what}.` : `Added ${what} to Wanted.`,
        link: requests,
      });
    },
    onError: (error) => toast({ text: error.message, bad: true }),
  });
}

/** What happens after a friend asks for a book */
export const ASKED = "Bookbag starts looking at once. You can follow it under My requests.";

const TEXTS: Record<Action, { title: string; button: string; done: string }> = {
  get: { title: "Get", button: "Get", done: "" },
  skip: { title: "Stop looking for", button: "Stop looking", done: "Bookbag stopped looking." },
  own: { title: "Mark as in the library:", button: "Mark as in the library", done: "Marked as in the library." },
  remove: { title: "Remove", button: "Remove", done: "Removed from the list." },
};

type DialogProps = { action: Action; books: Subject[]; verb?: string; onClose: () => void; onDone?: () => void };

/** Asks which kind, and what to do with it. For one book or for the ones that someone selected */
export function ActionDialog({ action, books, verb = "Get", onClose, onDone }: DialogProps) {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const get = useGetBooks();
  const offered = KIND_NAMES.filter((kind) => books.some((book) => book.kinds.includes(kind)));
  const [kinds, setKinds] = useState<KindName[]>(offered);
  const [search, setSearch] = useState(true);
  const [files, setFiles] = useState(false);
  const save = useMutation({
    mutationFn: () => {
      const values = { BookIDs: books.map((book) => book.id).join(","), kinds: kinds.join(",") };
      if (action === "remove") return change("dataRemoveBooks", { ...values, files: files ? "1" : "" });
      return change("dataSetBooks", { ...values, state: action === "own" ? "have" : "skipped" });
    },
    onSuccess: () => {
      toast({ text: TEXTS[action].done });
      onClose();
      onDone?.();
    },
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: refresh,
  });
  const go = () =>
    action === "get"
      ? get.mutate({ books, kinds, search }, { onSuccess: () => { onClose(); onDone?.(); } })
      : save.mutate();
  const name = books.length === 1 ? books[0].title : plural(books.length, "book");
  const title = action === "get" ? `${verb} ${name}` : `${TEXTS[action].title} ${name}${action === "own" ? "" : "?"}`;
  return (
    <Dialog
      title={title}
      onClose={onClose}
      buttons={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button kind={files ? "danger" : "primary"} disabled={!kinds.length || save.isPending || get.isPending} onClick={go}>
            {action === "get" ? verb : files ? "Remove and delete files" : TEXTS[action].button}
          </Button>
        </>
      }
    >
      {offered.length > 1 && (
        <fieldset className="grid grid-cols-2 gap-2">
          <legend className="sr-only">Which kind</legend>
          {offered.map((kind) => (
            <label key={kind} className="flex min-h-12 items-center gap-2.5 rounded-xl border border-line px-3 font-semibold hover:bg-sunk">
              <input
                type="checkbox"
                className="size-4.5"
                checked={kinds.includes(kind)}
                onChange={() => setKinds(kinds.includes(kind) ? kinds.filter((k) => k !== kind) : [...kinds, kind])}
              />
              <Icon name={KINDS[kind].icon} />
              {KINDS[kind].label}
            </label>
          ))}
        </fieldset>
      )}
      {action === "get" && verb === "Request" && <p className="text-muted">{ASKED}</p>}
      {action === "get" && verb !== "Request" && (
        <div className="flex flex-col gap-2">
          <Choice name="how" title="Search and download now" text="Bookbag takes the best release that passes the filters."
            checked={search} onChange={() => setSearch(true)} />
          <Choice name="how" title="Add to Wanted" text="The next scheduled search looks for it."
            checked={!search} onChange={() => setSearch(false)} />
        </div>
      )}
      {action === "remove" && (
        <div className="flex flex-col gap-2">
          <Choice name="files" title="Remove from the list, and keep the files" text="Bookbag ignores the book from now on."
            checked={!files} onChange={() => setFiles(false)} />
          <Choice name="files" title="Remove, and delete the files" text="This cannot be undone. The files are deleted from the disk."
            checked={files} onChange={() => setFiles(true)} />
        </div>
      )}
      {action === "skip" && <p className="text-muted">Bookbag marks it as skipped. You can get it again at any time.</p>}
      {action === "own" && <p className="text-muted">Use this for books that you have somewhere else.</p>}
    </Dialog>
  );
}

const READING = [
  ["toread", "On my reading list", "You want to read them."],
  ["read", "Read", "You read them already."],
  ["", "Not read", "Takes them off both lists."],
] as const;

/** Puts books on someone's own reading list, or marks them as read */
export function ReadingDialog({ books, onClose, onDone }: { books: Subject[]; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const save = useMutation({
    mutationFn: (state: string) => change<{ count: number }>("dataSetReading", { BookIDs: books.map((book) => book.id).join(","), state }),
    onSuccess: ({ count }, state) => {
      const what = plural(count, "book");
      toast({ text: state === "toread" ? `Put ${what} on your reading list.` : state ? `Marked ${what} as read.` : `Marked ${what} as not read.` });
      onClose();
      onDone();
    },
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: refresh,
  });
  return (
    <Dialog title={`My reading: ${books.length === 1 ? books[0].title : plural(books.length, "book")}`} onClose={onClose}>
      {READING.map(([state, title, text]) => (
        <button key={title} type="button" disabled={save.isPending} onClick={() => save.mutate(state)} className="rounded-xl border border-line p-3.5 text-left hover:bg-sunk disabled:opacity-60">
          <span className="block font-semibold">{title}</span>
          <span className="block text-sm text-muted">{text}</span>
        </button>
      ))}
    </Dialog>
  );
}
