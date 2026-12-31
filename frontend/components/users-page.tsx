"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { Grid } from "@/components/list";
import { SettingsShell, useRoomy } from "@/components/settings-shell";
import { useToast } from "@/components/toast";
import { Button, Card, Choice, Field, FIELD, Heading, Loading, Problem } from "@/components/ui";
import { change, read } from "@/lib/api";
import { moment } from "@/lib/books";
import { copy } from "@/lib/copy";
import type { AccountQuestion } from "@/lib/entry";
import { settingLink, type Person, type Role } from "@/lib/settings";

const ROLES: Record<Role, { label: string; text: string }> = {
  admin: { label: "Admin", text: "Can do everything" },
  manager: { label: "Manager", text: "Everything except settings, logs and users" },
  friend: { label: "Friend", text: "Browse, download and request books" },
  guest: { label: "Guest", text: "Browse and download" },
  readonly: { label: "Read only", text: "Browse" },
};
const RIGHTS = ["Browse", "Download", "Request books", "Manage library", "Change settings"];
/** How many of the rights above a role has, from the left */
const HAS: [Role, number][] = [["readonly", 1], ["guest", 2], ["friend", 3], ["manager", 4], ["admin", 5]];

function PasswordLink({ link, name, onClose }: { link: string; name: string; onClose: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [copied, setCopied] = useState("");
  const address = new URL(link, window.location.href).href;
  return (
    <Dialog title={`Password link for ${name}`} onClose={onClose} buttons={
      <>
        <Button onClick={onClose}>Close</Button>
        <Button kind="primary" onClick={() => copy(address, input.current).then((done) => setCopied(done ? "Copied the link." : "Press Ctrl+C to copy it."))}>Copy the link</Button>
      </>
    }>
      <p>Send this link to {name}. They choose a password with it. It works once, in the next 24 hours.</p>
      <input ref={input} aria-label="Password link" readOnly value={address} onFocus={(e) => e.target.select()} className={FIELD} />
      <p role="status" className="min-h-6 text-sm text-muted">{copied}</p>
    </Dialog>
  );
}

type Next = { edit: Person | null; question?: AccountQuestion } | { link: string; name: string } | { remove: Person };

function EditUser({ person, question, onClose, onNext }: { person: Person | null; question?: AccountQuestion; onClose: () => void; onNext: (next: Next) => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const [values, setValues] = useState({ username: (person ?? question)?.username ?? "", name: (person ?? question)?.name ?? "", email: (person ?? question)?.email ?? "", role: person?.role ?? "friend" as Role });
  const set = (next: Partial<typeof values>) => setValues((now) => ({ ...now, ...next }));
  const save = useMutation({
    mutationFn: () => change<{ link: string }>("dataSaveUser", { id: person?.id ?? "", question: String(question?.id ?? ""), ...values }),
    onSuccess: ({ link }) => {
      client.invalidateQueries({ queryKey: ["users"] });
      if (link) return onNext({ link, name: values.username });
      toast({ text: `Saved ${values.username}.` });
      onClose();
    },
  });
  const makeLink = useMutation({
    mutationFn: () => change<{ link: string }>("dataPasswordLink", { id: person!.id }),
    onSuccess: ({ link }) => onNext({ link, name: person!.username }),
  });
  const error = save.error ?? makeLink.error;
  return (
    <Dialog title={person ? `Edit ${person.username}` : "Add a user"} onClose={onClose} buttons={
      <><Button onClick={onClose}>Cancel</Button><Button kind="primary" disabled={save.isPending} onClick={() => save.mutate()}>{person ? "Save" : "Add"}</Button></>
    }>
      <Field label="User name"><input className={FIELD} autoComplete="off" value={values.username} onChange={(e) => set({ username: e.target.value })} /></Field>
      <Field label="Full name"><input className={FIELD} autoComplete="off" value={values.name} onChange={(e) => set({ name: e.target.value })} /></Field>
      <Field label="Email"><input className={FIELD} type="email" autoComplete="off" value={values.email} onChange={(e) => set({ email: e.target.value })} /></Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1.5 text-sm font-semibold">Role</legend>
        {(Object.keys(ROLES) as Role[]).map((role) => (
          <Choice key={role} name="role" title={ROLES[role].label} text={ROLES[role].text} checked={values.role === role} onChange={() => set({ role })} />
        ))}
      </fieldset>
      {person?.custom && <p className="rounded-lg bg-warn px-3 py-2 text-sm text-warn-ink">This person has permissions of their own, from the old version of this page. Another role replaces them.</p>}
      {!person && <p className="text-sm text-muted">After this you get a link, with which the new user chooses a password.</p>}
      {error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{error.message}</p>}
      {person && (
        <div className="flex flex-wrap gap-2">
          <Button disabled={makeLink.isPending} onClick={() => makeLink.mutate()}>Make a password link</Button>
          {!person.you && <Button kind="danger" onClick={() => onNext({ remove: person })}>Delete user</Button>}
        </div>
      )}
    </Dialog>
  );
}

function DeleteUser({ person, onClose }: { person: Person; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const remove = useMutation({
    mutationFn: () => change("dataDeleteUser", { id: person.id }),
    onSuccess: () => { client.invalidateQueries({ queryKey: ["users"] }); toast({ text: `Deleted ${person.username}.` }); onClose(); },
  });
  return (
    <Dialog title={`Delete ${person.username}?`} onClose={onClose} buttons={
      <><Button onClick={onClose}>Cancel</Button><Button kind="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>Delete user</Button></>
    }>
      <p>Their account, reading list and the list of what they requested go away. The books stay in the library.</p>
      {remove.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{remove.error.message}</p>}
    </Dialog>
  );
}

/** What people asked who can't sign in */
function Questions({ questions, onNext }: { questions: AccountQuestion[]; onNext: (next: Next) => void }) {
  const client = useQueryClient();
  const reload = () => client.invalidateQueries({ queryKey: ["users"] });
  const forget = useMutation({ mutationFn: (id: number) => change("dataForgetQuestion", { id: String(id) }), onSuccess: reload });
  const link = useMutation({
    mutationFn: (one: AccountQuestion) => change<{ link: string }>("dataPasswordLink", { id: one.userId }),
    onSuccess: ({ link }, one) => { reload(); onNext({ link, name: one.username }); },
  });
  const error = forget.error ?? link.error;
  return (
    <Card className="flex flex-col gap-3">
      <Heading>Questions from people who can not sign in</Heading>
      <ul>
        {questions.map((one) => (
          <li key={one.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line py-3 first:border-0 first:pt-0 last:pb-0">
            <div className="min-w-0 flex-1 basis-64 [overflow-wrap:anywhere]">
              <p><span className="font-semibold">{one.name || one.username}</span> {one.kind === "account" ? `asks for an account with the user name ${one.username}.` : `forgot the password of ${one.username}.`}</p>
              <p className="text-sm text-muted">{one.email}, {moment(new Date(one.time * 1000).toISOString())}</p>
              {one.message && <p className="mt-1 text-sm whitespace-pre-line">{one.message}</p>}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button aria-label={`Ignore the question of ${one.username}`} disabled={forget.isPending} onClick={() => forget.mutate(one.id)}>Ignore</Button>
              {one.kind === "account"
                ? <Button kind="primary" aria-label={`Add ${one.username}`} onClick={() => onNext({ edit: null, question: one })}>Add this user</Button>
                : <Button kind="primary" aria-label={`Make a password link for ${one.username}`} disabled={link.isPending} onClick={() => link.mutate(one)}>Make a password link</Button>}
            </div>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{error.message}</p>}
    </Card>
  );
}

export function UsersPage() {
  const wide = useRoomy();
  const { data, error, refetch } = useQuery({ queryKey: ["users"], queryFn: () => read<{ users: Person[]; method: string; questions: AccountQuestion[] }>("dataUsers") });
  const [open, setOpen] = useState<Next | null>(null);
  const close = () => setOpen(null);
  return (
    <SettingsShell section="Users" page="userAdmin" actions={<Button icon="plus" onClick={() => setOpen({ edit: null })}>Add a user</Button>}>
      {!data && (error ? <Problem error={error} retry={refetch} /> : <Loading className="h-60" />)}
      {data && (
        <>
          {(data.method === "None" || data.method === "Basic") && (
            <p className="rounded-xl bg-warn p-4 text-warn-ink">Nobody needs a Bookbag account to sign in now. You can change that in <a className="underline underline-offset-2" href={settingLink("access")}>Sign-in and access</a>.</p>
          )}
          {data.questions.length > 0 && <Questions questions={data.questions} onNext={setOpen} />}
          <Grid wide={wide} rows={data.users} columns={[
            { title: "Name", cell: (p) => <span className="[overflow-wrap:anywhere]"><span className="font-semibold">{p.username}</span>{p.you && <span className="text-muted"> (you)</span>}{p.name && p.name !== p.username && <span className="block text-sm text-muted">{p.name}</span>}</span> },
            { title: "Role", cell: (p) => `${ROLES[p.role]?.label ?? p.role}${p.custom ? ", with changes" : ""}` },
            { title: "Last signed in", cell: (p) => (p.lastLogin ? <><span className="lg:hidden">Signed in </span>{moment(p.lastLogin)}</> : <><span className="lg:hidden">Signed in: </span>Never</>) },
          ]} actions={(p) => <Button aria-label={`Edit ${p.username}`} onClick={() => setOpen({ edit: p })}>Edit</Button>} />
          <Card className="flex flex-col gap-3">
            <Heading>What each role can do</Heading>
            {wide ? (
              <table className="w-full text-sm">
                <thead><tr className="text-left text-[13px] text-muted"><th scope="col" className="pb-2 font-semibold">Role</th>{RIGHTS.map((name) => <th key={name} scope="col" className="pb-2 font-semibold">{name}</th>)}</tr></thead>
                <tbody>
                  {HAS.map(([role, many]) => (
                    <tr key={role} className="border-t border-line"><th scope="row" className="py-2.5 text-left font-semibold">{ROLES[role].label}</th>
                      {RIGHTS.map((name, i) => <td key={name}>{i < many ? <span className="text-soft-ink"><Icon name="check" /><span className="sr-only">Yes</span></span> : <span className="text-muted">No</span>}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <dl>{HAS.map(([role]) => <div key={role} className="border-t border-line py-2 first:border-0"><dt className="font-semibold">{ROLES[role].label}</dt><dd className="text-sm text-muted">{ROLES[role].text}</dd></div>)}</dl>}
          </Card>
        </>
      )}
      {open && "edit" in open && <EditUser person={open.edit} question={open.question} onClose={close} onNext={setOpen} />}
      {open && "link" in open && <PasswordLink link={open.link} name={open.name} onClose={close} />}
      {open && "remove" in open && <DeleteUser person={open.remove} onClose={close} />}
    </SettingsShell>
  );
}
