"use client";

import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AuthorBadge, GetMissing, Menu, Portrait, RemoveAuthors, useAuthorActions, type MenuEntry } from "@/components/author-actions";
import { Icon } from "@/components/icon";
import { Chip, Empty, FilterBox, Head, LoadingRows, LookSwitch, More, SelectionBar, Tabs, type Sorting } from "@/components/list";
import { Shell } from "@/components/shell";
import { Button, FIELD, LinkButton, Problem } from "@/components/ui";
import { read, type AuthorList, type AuthorRow, type AuthorView, type KindCount, type KindName } from "@/lib/api";
import { authorLink, editAuthorLink, KIND_NAMES, KINDS, number, plural, rights } from "@/lib/books";
import { toQuery, useAddress, useWide, type Query } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const VIEWS: Record<AuthorView, string> = {
  following: "Following", paused: "Paused", nothing: "Nothing in library yet", all: "Everyone", ignored: "Ignored",
};
const SORTS: [sort: string, direction: string, label: string][] = [
  ["name", "asc", "Name"], ["audiobook", "desc", "Most audiobooks"], ["ebook", "desc", "Most eBooks"],
  ["books", "desc", "Most known books"], ["added", "desc", "Recently added"], ["latest", "desc", "Latest book"],
];
const LETTERS = [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ#"];

type Rights = ReturnType<typeof rights>;
type Dialogs = { get?: AuthorRow[]; remove?: AuthorRow[] };
type RowProps = { may: Rights; actions: ReturnType<typeof useAuthorActions>; open: (dialog: Dialogs) => void };

function entries(author: AuthorRow, { may, actions, open }: RowProps): MenuEntry[] {
  const set = (state: "following" | "paused" | "ignored") => () => actions.setState.mutate({ authors: [author], state });
  return [
    may.run && { label: "Check for new books", icon: "refresh" as const, act: () => actions.check.mutate([author]) },
    may.run && author.state !== "following" && { label: "Follow", icon: "check" as const, act: set("following") },
    may.run && author.state === "following" && { label: "Pause", icon: "pause" as const, act: set("paused") },
    may.run && author.state !== "ignored" && { label: "Ignore", icon: "block" as const, act: set("ignored") },
    may.edit && { label: "Edit details", icon: "edit" as const, href: editAuthorLink(author.id) },
    may.run && { label: "Remove", icon: "trash" as const, act: () => open({ remove: [author] }), bad: true },
  ].filter((entry) => !!entry);
}

/** How many of the known books are there */
function Share({ count, of }: { count: number; of: number }) {
  return (
    <span className="flex items-center gap-2.5">
      <span className="min-w-6 text-right">{number(count)}</span>
      <span aria-hidden="true" className="hidden h-1.5 w-20 overflow-hidden rounded-full bg-sunk xl:block">
        <span className="block h-full rounded-full bg-primary" style={{ width: `${of ? Math.min(100, (count / of) * 100) : 0}%` }} />
      </span>
    </span>
  );
}

function Table({ authors, kinds, sorting, selected, select, ...row }: RowProps & {
  authors: AuthorRow[];
  kinds: KindName[];
  sorting: Sorting;
  selected?: Map<string, AuthorRow>;
  select: (authors: AuthorRow[], on: boolean) => void;
}) {
  const every = authors.every((author) => selected?.has(author.id));
  const cell = "px-3 py-2";
  return (
    <div className="rounded-xl border border-line bg-surface">
      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b border-line">
            {selected && (
              <th scope="col" className="w-10 pl-3 text-left">
                <input type="checkbox" className="block size-4.5" aria-label="Select every author that is shown" checked={every} onChange={() => select(authors, !every)} />
              </th>
            )}
            <Head name="name" sorting={sorting}>Author</Head>
            {kinds.map((kind) => <Head key={kind} name={kind} sorting={sorting}>{KINDS[kind].label}s</Head>)}
            <Head name="wanted" sorting={sorting} className="hidden lg:table-cell">Wanted</Head>
            <Head name="books" sorting={sorting}>Known books</Head>
            <Head sorting={sorting}>Status</Head>
            <th><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {authors.map((author) => (
            <tr key={author.id} className={`border-t border-line first:border-0 ${selected?.has(author.id) ? "bg-soft/30" : "hover:bg-sunk/50"}`}>
              {selected && (
                <td className="pl-3">
                  <input type="checkbox" className="block size-4.5" aria-label={`Select ${author.name}`} checked={selected.has(author.id)} onChange={(e) => select([author], e.target.checked)} />
                </td>
              )}
              <td className={`${cell} min-w-48`}>
                <a href={authorLink(author.id)} className="flex items-center gap-3 font-semibold hover:underline">
                  <Portrait name={author.name} src={author.image} />
                  {author.name}
                </a>
              </td>
              {kinds.map((kind) => <td key={kind} className={cell}><Share count={author.kinds[kind]?.have ?? 0} of={author.books} /></td>)}
              <td className={`${cell} hidden lg:table-cell`}>{number(kinds.reduce((n, kind) => n + (author.kinds[kind]?.wanted ?? 0), 0))}</td>
              <td className={cell}>{number(author.books)}</td>
              <td className={cell}><AuthorBadge state={author.state} loading={author.loading} /></td>
              <td className={cell}>
                <span className="flex items-center justify-end gap-1">
                  {row.may.get && <Button icon="plus" aria-label={`${row.may.verb} books by ${author.name}`} onClick={() => row.open({ get: [author] })}>{row.may.verb} books</Button>}
                  <RowMenu author={author} {...row} />
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RowMenu({ author, ...row }: RowProps & { author: AuthorRow }) {
  const list = entries(author, row);
  if (!list.length) return null;
  return (
    <Menu label={`More for ${author.name}`} entries={list}>
      <span className="flex size-11 items-center justify-center rounded-lg hover:bg-sunk sm:size-10"><Icon name="more" /></span>
    </Menu>
  );
}

/** Like "20 audiobooks, 16 eBooks" */
export function owned(kinds: Partial<Record<KindName, KindCount>>) {
  const have = KIND_NAMES.filter((kind) => kinds[kind]?.have).map((kind) => plural(kinds[kind]!.have, KINDS[kind].label === "eBook" ? "eBook" : "audiobook"));
  return have.join(", ");
}

function Cards({ authors, ...row }: RowProps & { authors: AuthorRow[] }) {
  return (
    <ul className="-mx-4 border-y border-line bg-surface">
      {authors.map((author) => (
        <li key={author.id} className="flex items-center gap-1 border-t border-line py-2 pr-2 pl-4 first:border-0">
          <a href={authorLink(author.id)} className="flex min-w-0 flex-1 items-center gap-3">
            <Portrait name={author.name} src={author.image} className="size-11 text-sm" />
            <span className="min-w-0">
              <span className="block truncate font-semibold">{author.name}</span>
              <span className="block truncate text-sm text-muted">
                {author.loading ? "Loading" : owned(author.kinds) || "Nothing in library yet"}{author.state === "following" ? "" : author.state === "paused" ? " · Paused" : " · Ignored"}
              </span>
            </span>
          </a>
          {row.may.get && (
            <button type="button" aria-label={`${row.may.verb} books by ${author.name}`} onClick={() => row.open({ get: [author] })} className="flex size-11 flex-none items-center justify-center rounded-lg text-soft-ink hover:bg-sunk">
              <Icon name="plus" />
            </button>
          )}
          <RowMenu author={author} {...row} />
        </li>
      ))}
    </ul>
  );
}

function Portraits({ authors }: { authors: AuthorRow[] }) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))] gap-x-4 gap-y-6 sm:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))]">
      {authors.map((author) => (
        <li key={author.id}>
          <a href={authorLink(author.id)} className="flex flex-col items-center text-center">
            <Portrait name={author.name} src={author.image} className="size-28 text-3xl" />
            <span className="mt-2 line-clamp-2 text-sm font-semibold">{author.name}</span>
            <span className="text-[13px] text-muted">{owned(author.kinds) || "Nothing in library yet"}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

function Letters({ letter, choose }: { letter: string; choose: (letter: string) => void }) {
  return (
    <div role="group" aria-label="First letter" className="-mx-4 flex overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:px-0">
      {LETTERS.map((one) => (
        <button key={one} type="button" aria-pressed={letter === one} aria-label={one === "#" ? "Other names" : one} onClick={() => choose(letter === one ? "" : one)}
          className={`min-h-11 min-w-10 flex-none rounded-lg text-sm font-semibold sm:min-h-8 sm:min-w-8 ${letter === one ? "bg-primary text-on-primary" : "text-soft-ink hover:bg-sunk"}`}>
          {one}
        </button>
      ))}
    </div>
  );
}

export function AuthorsPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const wide = useWide(768);
  const may = rights(session);
  const [selected, setSelected] = useState(new Map<string, AuthorRow>());
  const [dialog, open] = useState<Dialogs>({});
  const clear = () => setSelected(new Map());
  const actions = useAuthorActions(clear);

  const query = address ?? {};
  const view = (query.view in VIEWS ? query.view : "following") as AuthorView;
  const order = { sort: query.sort || "name", direction: query.direction || "asc" };
  const text = toQuery({ view, q: query.q ?? "", letter: query.letter ?? "", ...order });
  const list = useInfiniteQuery({
    queryKey: ["authors", text],
    queryFn: ({ pageParam }) => read<AuthorList>(`dataAuthors?${text}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const shown = pages.reduce((n, page) => n + page.authors.length, 0);
      return last.authors.length && shown < last.total ? shown : undefined;
    },
    enabled: !!address,
    placeholderData: keepPreviousData,
    refetchInterval: ({ state }) => (state.data?.pages.some((page) => page.authors.some((author) => author.loading)) ? 10_000 : false),
  });
  const authors = [...new Map(list.data?.pages.flatMap((page) => page.authors).map((author) => [author.id, author])).values()];
  const total = list.data?.pages[0].total ?? 0;
  const counts = list.data?.pages[0].counts;
  const update = (values: Query) => {
    clear();
    setAddress(values);
  };
  const select = (some: AuthorRow[], on: boolean) => {
    const next = new Map(selected);
    for (const author of some) if (on) next.set(author.id, author); else next.delete(author.id);
    setSelected(next);
  };
  const chosen = [...selected.values()];
  const kinds = KIND_NAMES.filter((kind) => authors[0]?.kinds[kind]);
  const row: RowProps = { may, actions, open };
  const filtered = !!(query.q || query.letter);
  const portraits = query.show === "portraits";
  const set = (state: "following" | "paused" | "ignored") => () => actions.setState.mutate({ authors: chosen, state });

  return (
    <Shell current="Authors" title="Authors" page="authors" actions={
      <div className="flex flex-wrap gap-2">
        {may.run && <Button icon="refresh" disabled={actions.check.isPending} onClick={() => actions.check.mutate([])}>Check all for new books</Button>}
        {may.search && <LinkButton href="bulkAddAuthors?tab=list" icon="rows">Paste a list</LinkButton>}
        {may.search && <LinkButton href="bulkAddAuthors" kind="primary" icon="plus">Add an author</LinkButton>}
      </div>
    }>
      <Tabs label="Which authors" tabs={(Object.keys(VIEWS) as AuthorView[]).filter((name) => name !== "ignored" || counts?.ignored || view === name).map((name) => ({
        name: VIEWS[name], count: counts?.[name], on: view === name,
        open: () => update({ view: name === "following" ? "" : name, letter: "", q: "" }),
      }))} />
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter authors" text={query.q ?? ""} onChange={(q) => update({ q })} />
        <select aria-label="Sort by" className={`${FIELD} w-auto!`} value={`${order.sort}.${order.direction}`}
          onChange={(e) => { const [sort, direction] = e.target.value.split("."); update({ sort, direction }); }}>
          {SORTS.filter(([sort]) => !(sort in KINDS) || !kinds.length || kinds.includes(sort as KindName)).map(([sort, direction, label]) => <option key={sort} value={`${sort}.${direction}`}>{label}</option>)}
          {!SORTS.some(([sort, direction]) => sort === order.sort && direction === order.direction) && <option value={`${order.sort}.${order.direction}`}>Another column</option>}
        </select>
        <div className="sm:ml-auto">
          <LookSwitch looks={[{ name: "list", label: "List", icon: "rows" }, { name: "portraits", label: "Portraits", icon: "grid" }]}
            now={portraits ? "portraits" : "list"} choose={(show) => setAddress({ show: show === "list" ? "" : show })} />
        </div>
      </div>
      <Letters letter={query.letter ?? ""} choose={(letter) => update({ letter })} />
      {query.q && <div><Chip onRemove={() => update({ q: "" })}>{`Name: ${query.q}`}</Chip></div>}
      {selected.size > 0 && (
        <SelectionBar what="authors" count={selected.size} onClear={clear}>
          {may.get && <Button icon="plus" onClick={() => open({ get: chosen })}>{may.verb} books</Button>}
          {may.run && <Button icon="refresh" onClick={() => actions.check.mutate(chosen)}>Check for new books</Button>}
          {may.run && <Button icon="check" onClick={set("following")}>Follow</Button>}
          {may.run && <Button icon="pause" onClick={set("paused")}>Pause</Button>}
          {may.run && <Button icon="block" onClick={set("ignored")}>Ignore</Button>}
          {may.run && <Button icon="trash" onClick={() => open({ remove: chosen })}>Remove</Button>}
        </SelectionBar>
      )}
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {list.data && total === 0 && (
        <Empty text={filtered ? "No authors match these filters." : "There are no authors here."}>
          {filtered && <Button onClick={() => update({ q: "", letter: "" })}>Remove the filters</Button>}
        </Empty>
      )}
      {total > 0 && (
        <div className={`transition-opacity ${list.isPlaceholderData ? "opacity-60" : ""}`}>
          {portraits ? <Portraits authors={authors} /> : wide ? (
            <Table {...row} authors={authors} kinds={kinds} sorting={{ ...order, onSort: (sort, direction) => update({ sort, direction }) }}
              selected={may.get || may.run ? selected : undefined} select={select} />
          ) : <Cards authors={authors} {...row} />}
          <More shown={authors.length} total={total} busy={list.isFetching} more={() => list.fetchNextPage()} what="authors" />
        </div>
      )}
      {dialog.get && <GetMissing verb={may.verb} authors={dialog.get} counts={together(dialog.get)} onClose={() => open({})} onDone={clear} />}
      {dialog.remove && <RemoveAuthors authors={dialog.remove} mayDelete={may.edit} onClose={() => open({})} onDone={clear} />}
    </Shell>
  );
}

/** The numbers of a few authors in one */
export function together(authors: AuthorRow[]) {
  const sum: Partial<Record<KindName, KindCount>> = {};
  for (const author of authors)
    for (const kind of KIND_NAMES) {
      const one = author.kinds[kind];
      if (!one) continue;
      const all = (sum[kind] ??= { have: 0, wanted: 0, missing: 0 });
      for (const name of ["have", "wanted", "missing"] as const) all[name] += one[name];
    }
  return sum;
}
