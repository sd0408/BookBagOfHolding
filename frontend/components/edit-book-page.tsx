"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useRefreshBooks } from "@/components/book-actions";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Card, FIELD, Field, Heading, LinkButton, Loading, Problem } from "@/components/ui";
import { change, read, type BookChoices, type BookEdit, type OtherCover } from "@/lib/api";
import { bookLink, language } from "@/lib/books";
import { useAddress } from "@/lib/hooks";

function CoverCard({ id, first }: { id: string; first: string }) {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const [now, setNow] = useState(first);
  const [address, setAddress] = useState("");
  const others = useQuery({
    queryKey: ["covers", id],
    queryFn: () => read<{ covers: OtherCover[] }>(`dataCovers?BookID=${encodeURIComponent(id)}`),
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const save = useMutation({
    mutationFn: (values: { source?: string; address?: string; picture?: File }) => {
      const form = new FormData();
      form.set("BookID", id);
      for (const [name, value] of Object.entries(values)) form.set(name, value);
      return change<{ cover: string }>("dataSetCover", form);
    },
    onSuccess: ({ cover }) => {
      setNow(cover);
      setAddress("");
      toast({ text: "The new cover is saved." });
      refresh();
    },
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  return (
    <Card className="flex flex-col gap-4 self-start">
      <Heading>Cover</Heading>
      <div className="grid grid-cols-3 gap-3">
        <figure>
          {now ? <img src={now} alt="The cover now" className="aspect-2/3 w-full rounded-md object-cover ring-2 ring-primary" />
            : <div className="flex aspect-2/3 items-center justify-center rounded-md bg-sunk text-sm text-muted">No cover</div>}
          <figcaption className="mt-1 text-[13px] text-muted">Now</figcaption>
        </figure>
        {others.data?.covers.map((cover) => (
          <button key={cover.source} type="button" disabled={save.isPending} onClick={() => save.mutate({ source: cover.source })} className="flex flex-col text-left">
            <img src={cover.link} alt={`Use the cover: ${cover.label}`} className="aspect-2/3 w-full rounded-md object-cover hover:ring-2 hover:ring-primary" />
            <span className="mt-1 text-[13px] text-muted">{cover.label}</span>
          </button>
        ))}
      </div>
      {others.isFetching && <p role="status" className="text-sm text-muted">Looking for other covers.</p>}
      {others.error && <p className="text-sm text-muted">Bookbag could not look for other covers.</p>}
      <label className="flex min-h-11 cursor-pointer items-center justify-center rounded-lg border border-line px-3.5 text-sm font-semibold focus-within:outline-2 focus-within:outline-primary hover:bg-sunk">
        Upload a picture
        <input type="file" accept="image/jpeg,image/png,image/webp,image/gif" className="sr-only"
          onChange={(e) => { const picture = e.target.files?.[0]; if (picture) save.mutate({ picture }); e.target.value = ""; }} />
      </label>
      <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate({ address }); }}>
        <div className="min-w-0 flex-1">
          <Field label="Address of a picture">
            <input type="url" required className={FIELD} value={address} onChange={(e) => setAddress(e.target.value)} placeholder="https://" />
          </Field>
        </div>
        <Button type="submit" disabled={save.isPending}>Use it</Button>
      </form>
    </Card>
  );
}

function Form({ id, book }: { id: string; book: BookEdit }) {
  const refresh = useRefreshBooks();
  const choices = useQuery({ queryKey: ["bookChoices"], queryFn: () => read<BookChoices>("dataBookChoices") });
  const save = useMutation({
    mutationFn: (form: FormData) => {
      form.set("BookID", id);
      form.set("keep", form.get("keep") ? "1" : "");
      return change("dataSaveBook", form);
    },
    onSuccess: () => {
      refresh();
      window.location.assign(bookLink(id));
    },
  });
  const languages = [...new Set([book.language, ...(choices.data?.languages ?? [])])].filter(Boolean);
  const text = (name: "title" | "subtitle" | "author" | "released" | "series" | "number" | "genre", label: string, more = {}, hint?: string) => (
    <Field label={label} hint={hint}><input name={name} defaultValue={book[name]} className={FIELD} {...more} /></Field>
  );
  const list = (name: string, values: string[]) => <datalist id={name}>{values.map((value) => <option key={value} value={value} />)}</datalist>;
  return (
    <form className="flex flex-col gap-4" onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); save.mutate(new FormData(event.currentTarget)); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        {text("title", "Title", { required: true })}
        {text("subtitle", "Subtitle")}
        {text("author", "Author", { required: true, list: "authors", autoComplete: "off" }, "Choosing another author moves the book.")}
        {text("released", "Released", { placeholder: "2017 or 2017-11-14", pattern: "\\d{4}(-\\d\\d(-\\d\\d)?)?", title: "A date like 2017, 2017-11 or 2017-11-14" })}
        <div className="grid grid-cols-[1fr_6rem] gap-3">
          {text("series", "Series", { list: "series", autoComplete: "off" })}
          {text("number", "Number")}
        </div>
        {text("genre", "Genre", { list: "genres", autoComplete: "off" })}
      </div>
      <Field label="Language">
        <select key={languages.length} name="language" defaultValue={book.language} className={FIELD}>
          <option value="">Unknown</option>
          {languages.map((code) => <option key={code} value={code}>{language(code)}</option>)}
        </select>
      </Field>
      <Field label="Description">
        <textarea name="description" defaultValue={book.description} rows={8} className={`${FIELD} py-2`} />
      </Field>
      <label className="flex gap-2.5 border-t border-line pt-4">
        <input type="checkbox" name="keep" defaultChecked className="mt-0.5 size-4.5" />
        <span>
          <span className="block font-semibold">Keep my changes</span>
          <span className="text-sm text-muted">Updates from the book sources then leave this book alone.</span>
        </span>
      </label>
      {list("authors", book.authors)}
      {list("series", book.allSeries)}
      {list("genres", choices.data?.genres ?? [])}
      {save.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{save.error.message}</p>}
      <div className="flex gap-2">
        <LinkButton href={bookLink(id)}>Cancel</LinkButton>
        <Button type="submit" kind="primary" disabled={save.isPending}>Save</Button>
      </div>
    </form>
  );
}

export function EditBookPage() {
  const [address] = useAddress();
  const id = address?.bookid ?? "";
  const { data: book, error, refetch } = useQuery({
    queryKey: ["editBook", id],
    queryFn: () => read<BookEdit>(`dataEditBook?BookID=${encodeURIComponent(id)}`),
    enabled: !!address,
    refetchOnWindowFocus: false, // it would not change what someone typed
    gcTime: 0,
  });
  return (
    <Shell current="Books" title="Edit book details" back={{ href: id ? bookLink(id) : "books", label: book?.title ?? "Book" }}>
      {error && !book && <Problem error={error} retry={refetch} />}
      {!book && !error && <Loading className="h-96" />}
      {book && (
        <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
          <Form id={id} book={book} />
          <CoverCard id={id} first={book.cover} />
        </div>
      )}
    </Shell>
  );
}
