"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Portrait, useRefreshAuthors } from "@/components/author-actions";
import { OwnPicture } from "@/components/own-picture";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Card, FIELD, Field, Heading, LinkButton, Loading, Problem } from "@/components/ui";
import { change, read, type AuthorEdit } from "@/lib/api";
import { authorLink, KIND_NAMES, KINDS } from "@/lib/books";
import { useAddress } from "@/lib/hooks";

function PortraitCard({ id, name, first }: { id: string; name: string; first: string }) {
  const toast = useToast();
  const refresh = useRefreshAuthors();
  const [now, setNow] = useState(first);
  const save = useMutation({
    mutationFn: (values: { address: string } | { picture: File }) => {
      const form = new FormData();
      form.set("AuthorID", id);
      for (const [key, value] of Object.entries(values)) form.set(key, value);
      return change<{ image: string }>("dataSetPortrait", form);
    },
    onSuccess: ({ image }) => {
      setNow(image);
      toast({ text: "The new portrait is saved." });
      refresh();
    },
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  return (
    <Card className="flex flex-col gap-4 self-start">
      <Heading>Portrait</Heading>
      <Portrait name={name} src={now} className="size-32 self-center text-4xl" />
      <OwnPicture key={now} busy={save.isPending} use={save.mutate} />
    </Card>
  );
}

function Form({ id, author }: { id: string; author: AuthorEdit }) {
  const refresh = useRefreshAuthors();
  const save = useMutation({
    mutationFn: (form: FormData) => {
      form.set("AuthorID", id);
      form.set("keep", form.get("keep") ? "1" : "");
      return change("dataSaveAuthor", form);
    },
    onSuccess: () => {
      refresh();
      window.location.assign(authorLink(id));
    },
  });
  const date = { pattern: "\\d{4}-\\d\\d-\\d\\d", placeholder: "1975-12-19", title: "A date like 1975-12-19" };
  return (
    <form className="flex flex-col gap-4" onSubmit={(event) => { event.preventDefault(); save.mutate(new FormData(event.currentTarget)); }}>
      <Field label="Name" hint="The folders of new books use this name. Folders that exist keep theirs.">
        <input name="name" required defaultValue={author.name} className={FIELD} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Born"><input name="born" defaultValue={author.born} className={FIELD} {...date} /></Field>
        <Field label="Died"><input name="died" defaultValue={author.died} className={FIELD} {...date} /></Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {KIND_NAMES.filter((kind) => author.new[kind] !== undefined).map((kind) => (
          <Field key={kind} label={`New ${KINDS[kind].label === "eBook" ? "eBooks" : "audiobooks"} by this author`}>
            <select name={kind} defaultValue={author.new[kind]} className={FIELD}>
              <option value="">Do what the settings say</option>
              <option value="wanted">Get them</option>
              <option value="skipped">Skip them</option>
            </select>
          </Field>
        ))}
      </div>
      <label className="flex gap-2.5 border-t border-line pt-4">
        <input type="checkbox" name="keep" defaultChecked className="mt-0.5 size-4.5" />
        <span>
          <span className="block font-semibold">Keep my changes</span>
          <span className="text-sm text-muted">Updates from the book sources then leave these details alone.</span>
        </span>
      </label>
      {save.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{save.error.message}</p>}
      <div className="flex gap-2">
        <LinkButton href={authorLink(id)}>Cancel</LinkButton>
        <Button type="submit" kind="primary" disabled={save.isPending}>Save</Button>
      </div>
    </form>
  );
}

export function EditAuthorPage() {
  const [address] = useAddress();
  const id = address?.authorid ?? "";
  const { data: author, error, refetch } = useQuery({
    queryKey: ["editAuthor", id],
    queryFn: () => read<AuthorEdit>(`dataEditAuthor?AuthorID=${encodeURIComponent(id)}`),
    enabled: !!address,
    refetchOnWindowFocus: false, // it would not change what someone typed
    gcTime: 0,
  });
  return (
    <Shell current="Authors" title="Edit author details" page="editAuthor" back={{ href: id ? authorLink(id) : "authors", label: author?.name ?? "Author" }}>
      {error && !author && <Problem error={error} retry={refetch} />}
      {!author && !error && <Loading className="h-96" />}
      {author && (
        <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
          <Form id={id} author={author} />
          <PortraitCard id={id} name={author.name} first={author.image} />
        </div>
      )}
    </Shell>
  );
}
