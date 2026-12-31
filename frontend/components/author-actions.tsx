"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { coverColour } from "@/components/cover";
import { Dialog } from "@/components/dialog";
import { Icon, type IconName } from "@/components/icon";
import { useToast } from "@/components/toast";
import { Button, Choice, FIELD, Field } from "@/components/ui";
import { change, type AuthorState, type KindCount, type KindName } from "@/lib/api";
import { authorLink, KIND_NAMES, KINDS, number, plural } from "@/lib/books";

export const AUTHOR_STATES: Record<AuthorState, string> = { following: "Following", paused: "Paused", ignored: "Ignored" };

export function AuthorBadge({ state, loading }: { state: AuthorState; loading?: boolean }) {
  const look = loading ? "bg-info text-info-ink" : state === "following" ? "bg-soft text-soft-ink" : "bg-sunk text-muted";
  return (
    <span className={`inline-block rounded-full px-2.5 py-1 text-[13px] leading-none font-semibold whitespace-nowrap ${look}`}>
      {loading ? "Loading" : AUTHOR_STATES[state]}
    </span>
  );
}

/** The picture of an author, or their initials */
export function Portrait({ name, src, className = "size-9 text-xs" }: { name: string; src: string; className?: string }) {
  const [failed, setFailed] = useState("");
  const look = `flex-none rounded-full ${className}`;
  if (src && failed !== src)
    return <img src={src} alt="" loading="lazy" onError={() => setFailed(src)} className={`bg-sunk object-cover object-top ${look}`} />;
  const words = name.split(/\s+/).filter(Boolean);
  return (
    <span aria-hidden="true" style={{ background: coverColour(name) }} className={`flex items-center justify-center font-bold text-white ${look}`}>
      {(words.length > 1 ? [words[0], words[words.length - 1]] : words).map((word) => word.slice(0, 1).toUpperCase()).join("")}
    </span>
  );
}

/** Boxes to choose audiobooks, eBooks or both */
export function KindBoxes({ offered, kinds, onChange, note }: {
  offered: KindName[];
  kinds: KindName[];
  onChange: (kinds: KindName[]) => void;
  note?: (kind: KindName) => ReactNode;
}) {
  return (
    <fieldset className="grid grid-cols-2 gap-2">
      <legend className="sr-only">Which kind</legend>
      {offered.map((kind) => (
        <label key={kind} className="flex min-h-12 items-center gap-2 rounded-xl border border-line px-3 py-2 font-semibold hover:bg-sunk">
          <input
            type="checkbox"
            className="size-4.5 flex-none"
            checked={kinds.includes(kind)}
            onChange={() => onChange(offered.filter((k) => (k === kind) !== kinds.includes(k)))}
          />
          <span className="hidden sm:block"><Icon name={KINDS[kind].icon} /></span>
          <span className="min-w-0">
            {KINDS[kind].label}s
            {note && <span className="block text-[13px] font-normal text-muted">{note(kind)}</span>}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

export function SearchNow({ search, onChange }: { search: boolean; onChange: (search: boolean) => void }) {
  return (
    <label className="flex gap-2.5 border-t border-line pt-4">
      <input type="checkbox" className="mt-0.5 size-4.5 flex-none" checked={search} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="block font-semibold">Start searching now</span>
        <span className="text-sm text-muted">Without this, the next scheduled search looks for them.</span>
      </span>
    </label>
  );
}

/** Which kind to start with: the one that there is most of. Both at once would often be hundreds of books */
export function firstKinds(counts: Partial<Record<KindName, KindCount>>): KindName[] {
  const used = (kind: KindName) => counts[kind]!.have || counts[kind]!.wanted / 1e6;
  return KIND_NAMES.filter((kind) => counts[kind]?.missing).sort((a, b) => used(b) - used(a)).slice(0, 1);
}

/** Like "106 audiobooks and 2 eBooks" */
export function amount(counts: Partial<Record<KindName, KindCount>>, kinds: KindName[]) {
  return kinds.map((kind) => plural(counts[kind]?.missing ?? 0, KINDS[kind].label === "eBook" ? "eBook" : "audiobook")).join(" and ");
}

/** Everything on the page that shows an author or the books of one */
export function useRefreshAuthors() {
  const client = useQueryClient();
  /** An author that was removed can't be loaded again */
  return (removed = false) => {
    for (const key of ["authors", ...(removed ? [] : ["author", "authorSeries", "series", "books"]), "bookChoices", "wanted", "session"])
      client.invalidateQueries({ queryKey: [key] });
  };
}

type Got = { count: number; searching: boolean; providers: boolean };
type GetProps = {
  verb: string;
  counts: Partial<Record<KindName, KindCount>>;
  onClose: () => void;
  onDone?: () => void;
} & ({ authors: { id: string; name: string }[]; series?: undefined } | { series: { id: number; name: string }; authors?: undefined });

/** Gets every missing book of an author or a series */
export function GetMissing({ verb, counts, onClose, onDone, authors, series }: GetProps) {
  const toast = useToast();
  const refresh = useRefreshAuthors();
  const [kinds, setKinds] = useState(firstKinds(counts));
  const [what, setWhat] = useState<"all" | "new" | "tick">("all");
  const [search, setSearch] = useState(true);
  const name = series ? series.name : authors.length === 1 ? authors[0].name : plural(authors.length, "author");
  const total = kinds.reduce((n, kind) => n + (counts[kind]?.missing ?? 0), 0);
  const save = useMutation({
    mutationFn: () => {
      const values = { kinds: kinds.join(","), search: search && what === "all" ? "1" : "" };
      if (series) return change<Got>("dataGetSeries", { ...values, SeriesID: String(series.id) });
      return change<Got>("dataGetAuthors", { ...values, what, AuthorIDs: authors.map((author) => author.id).join(",") });
    },
    onSuccess: (got) => {
      if (what === "new") toast({ text: `Bookbag gets the new books by ${name} from now on.` });
      else if (got.searching) toast({ text: `Searching for ${plural(got.count, "book")}.` });
      else toast({
        text: search && !got.providers
          ? `${plural(got.count, "book")} are on the Wanted list. No search provider is switched on, so nothing can look for them yet.`
          : `Added ${plural(got.count, "book")} to Wanted.`,
      });
      onDone?.();
      onClose();
    },
    onSettled: () => refresh(),
  });
  const tick = what === "tick" && authors?.length === 1;
  const go = () => {
    if (!tick) return save.mutate();
    window.location.assign(`${authorLink(authors[0].id)}&view=skipped&tick=1`);
  };
  const nothing = what === "all" && !total;
  return (
    <Dialog
      title={series ? `${verb} the missing books of ${name}` : `${verb} books by ${name}`}
      onClose={onClose}
      buttons={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button kind="primary" disabled={!tick && (!kinds.length || nothing || save.isPending)} onClick={go}>
            {tick ? "Show the list" : what === "new" ? "Save" : `${verb} ${amount(counts, kinds) || "books"}`}
          </Button>
        </>
      }
    >
      {!tick && (
        <KindBoxes offered={KIND_NAMES.filter((kind) => counts[kind])} kinds={kinds} onChange={setKinds} note={(kind) => `${number(counts[kind]!.missing)} missing`} />
      )}
      {!series && (
        <div className="flex flex-col gap-2">
          <Choice name="what" title="Every missing book" text="Books that were skipped are included. Ignored books are not included."
            checked={what === "all"} onChange={() => setWhat("all")} />
          <Choice name="what" title="Only books released from now on" text="Bookbag adds each new book to Wanted when it appears."
            checked={what === "new"} onChange={() => setWhat("new")} />
          {authors.length === 1 && (
            <Choice name="what" title="Let me tick the books" text="Opens the list with a box in front of each book."
              checked={what === "tick"} onChange={() => setWhat("tick")} />
          )}
        </div>
      )}
      {series && <p className="text-muted">Books that were skipped are included. Ignored books are not included.</p>}
      {what === "all" && <SearchNow search={search} onChange={setSearch} />}
      {save.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{save.error.message}</p>}
    </Dialog>
  );
}

type Named = { id: string; name: string };

/** Asks before it forgets authors, and wants the name typed before it deletes files */
export function RemoveAuthors({ authors, mayDelete, onClose, onDone }: {
  authors: Named[];
  mayDelete: boolean;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const refresh = useRefreshAuthors();
  const [files, setFiles] = useState(false);
  const [typed, setTyped] = useState("");
  const one = authors.length === 1;
  const name = one ? authors[0].name : plural(authors.length, "author");
  const proof = one ? name : String(authors.length);
  const remove = useMutation({
    mutationFn: () => change("dataRemoveAuthors", { AuthorIDs: authors.map((author) => author.id).join(","), files: files ? "1" : "" }),
    onSuccess: () => {
      toast({ text: `Removed ${name}.` });
      refresh(true);
      onClose();
      onDone();
    },
    onError: () => refresh(),
  });
  return (
    <Dialog
      title={`Remove ${name}?`}
      onClose={onClose}
      buttons={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button kind="danger" disabled={remove.isPending || (files && typed.trim() !== proof)} onClick={() => remove.mutate()}>
            {files ? "Remove and delete files" : "Remove"}
          </Button>
        </>
      }
    >
      <p className="text-muted">Bookbag forgets {one ? "this author" : "these authors"} and all of their books. To only stop new downloads, pause {one ? "the author" : "them"} instead.</p>
      {mayDelete && (
        <div className="flex flex-col gap-2">
          <Choice name="files" title="Keep the files" text="The next library scan can add the author again." checked={!files} onChange={() => setFiles(false)} />
          <Choice name="files" title="Delete the files too" text="This cannot be undone. The eBooks and audiobooks are deleted from the disk." checked={files} onChange={() => setFiles(true)} />
        </div>
      )}
      {files && (
        <Field label={one ? `Type "${name}" to delete the files` : `Type ${proof} to delete the files of these authors`}>
          <input className={FIELD} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
        </Field>
      )}
      {remove.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{remove.error.message}</p>}
    </Dialog>
  );
}

/** Following, pausing and ignoring authors, and looking for their new books */
export function useAuthorActions(done?: () => void) {
  const toast = useToast();
  const refresh = useRefreshAuthors();
  const failed = (error: Error) => toast({ text: error.message, bad: true });
  const names = (authors: Named[]) => (authors.length === 1 ? authors[0].name : plural(authors.length, "author"));
  const ids = (authors: Named[]) => authors.map((author) => author.id).join(",");
  const setState = useMutation({
    mutationFn: ({ authors, state }: { authors: Named[]; state: AuthorState }) => change("dataSetAuthors", { AuthorIDs: ids(authors), state }),
    onSuccess: (_, { authors, state }) => {
      const what = { following: "Bookbag follows", paused: "Bookbag paused", ignored: "Bookbag ignores" }[state];
      toast({ text: `${what} ${names(authors)}.` });
      done?.();
    },
    onError: failed,
    onSettled: () => refresh(),
  });
  const check = useMutation({
    mutationFn: (authors: Named[]) => change<{ held: string }>("dataRefreshAuthors", { AuthorIDs: ids(authors) }),
    onSuccess: ({ held }, authors) => {
      toast({ text: `Looking for new books by ${authors.length ? names(authors) : "everyone you follow"}.${held ? ` ${held}` : ""}` });
      done?.();
    },
    onError: failed,
    onSettled: () => refresh(),
  });
  const scan = useMutation({
    mutationFn: ({ author, kind }: { author: Named; kind: KindName }) => change("dataScanAuthor", { AuthorID: author.id, kind }),
    onSuccess: (_, { author, kind }) => toast({ text: `Scanning the ${KINDS[kind].label === "eBook" ? "eBook" : "audiobook"} folder of ${author.name}.` }),
    onError: failed,
  });
  return { setState, check, scan };
}

export type MenuEntry = { label: string; icon: IconName; href?: string; act?: () => void; bad?: boolean };

/** A button that opens a short list of actions */
export function Menu({ label, children, entries }: { label: string; children: ReactNode; entries: MenuEntry[] }) {
  const box = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (event: Event) => {
      if (box.current?.open && !(event instanceof KeyboardEvent ? event.key !== "Escape" : box.current.contains(event.target as Node))) box.current.open = false;
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, []);
  const look = "flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-left font-semibold hover:bg-sunk";
  return (
    <details ref={box} className="relative flex-none">
      <summary aria-label={label} className="list-none rounded-lg [&::-webkit-details-marker]:hidden">{children}</summary>
      <div className="absolute right-0 z-20 mt-1 w-64 rounded-xl border border-line bg-surface p-1.5 shadow-lg">
        {entries.map((entry) =>
          entry.href ? (
            <a key={entry.label} href={entry.href} className={look}><Icon name={entry.icon} />{entry.label}</a>
          ) : (
            <button key={entry.label} type="button" className={`${look} ${entry.bad ? "text-bad-ink" : ""}`}
              onClick={() => { if (box.current) box.current.open = false; entry.act?.(); }}>
              <Icon name={entry.icon} />{entry.label}
            </button>
          ),
        )}
      </div>
    </details>
  );
}
