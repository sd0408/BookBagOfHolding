"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { NameField, PasswordField, Wrong } from "@/components/entry-pages";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Card, Field, FIELD, Heading, Loading, Problem } from "@/components/ui";
import { change, read } from "@/lib/api";
import { moment } from "@/lib/books";
import { copy } from "@/lib/copy";
import { browserName, type Profile } from "@/lib/entry";
import { savedTheme, setTheme, THEMES, type Theme } from "@/lib/theme";

type Own = Extract<Profile, { bookTypes: string[] }>;
const THEME_NAMES: Record<Theme, string> = { system: "Same as my device", light: "Light", dark: "Dark" };

/** Changes something, and shows the profile that the server sends back */
function useChange<V>(name: string, values: (one: V) => Record<string, string>, done: string, after?: () => void) {
  const client = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (one: V) => change<Profile>(name, values(one)),
    onSuccess: (answer) => {
      client.setQueryData(["profile"], answer);
      client.invalidateQueries({ queryKey: ["session"] });
      toast({ text: done });
      after?.();
    },
  });
}

function Radio({ legend, name, options, value, onChange }: { legend: string; name: string; options: [string, string][]; value: string; onChange: (value: string) => void }) {
  return (
    <fieldset>
      <legend className="text-sm font-semibold">{legend}</legend>
      <div className="flex flex-wrap gap-x-5">
        {options.map(([key, label]) => <label key={key} className="flex min-h-11 items-center gap-2"><input type="radio" name={name} checked={value === key} onChange={() => onChange(key)} className="size-4.5 accent-primary" />{label}</label>)}
      </div>
    </fieldset>
  );
}

function Details({ profile }: { profile: Own }) {
  const [values, setValues] = useState(() => { const { id: _, ...rest } = profile.account; return rest; });
  const set = (next: Partial<typeof values>) => setValues((now) => ({ ...now, ...next }));
  const save = useChange<void>("dataSaveProfile", () => values, "Saved your profile.");
  const types = [...new Set([...profile.bookTypes, ...(profile.account.bookType ? [profile.account.bookType] : [])])];
  return (
    <Card>
      <form aria-label="Details" className="flex flex-col gap-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
        <Heading>Details</Heading>
        <Field label="Full name"><input autoComplete="name" value={values.name} onChange={(e) => set({ name: e.target.value })} className={FIELD} /></Field>
        {profile.ownPassword ? <NameField value={values.username} onChange={(username) => set({ username })} />
          : <p><span className="block text-sm font-semibold">User name</span>{values.username}</p>}
        <Field label="Email" hint="An admin uses it when you forget your password."><input type="email" autoComplete="email" value={values.email} onChange={(e) => set({ email: e.target.value })} className={FIELD} /></Field>
        <Radio legend="Usual eBook type" name="type" value={values.bookType} onChange={(bookType) => set({ bookType })} options={[["", "Any"], ...types.map((type): [string, string] => [type, type.toUpperCase()])]} />
        {save.error && <Wrong>{save.error.message}</Wrong>}
        <div><Button type="submit" kind="primary" disabled={save.isPending}>Save</Button></div>
      </form>
    </Card>
  );
}

function Look() {
  const [theme, choose] = useState<Theme>("system");
  useEffect(() => choose(savedTheme()), []);
  return (
    <Card className="flex flex-col gap-2">
      <Heading>Theme</Heading>
      <p className="text-sm text-muted">For this browser. It changes at once.</p>
      <Radio legend="Colors" name="theme" value={theme} options={THEMES.map((name): [string, string] => [name, THEME_NAMES[name]])} onChange={(value) => { choose(value as Theme); setTheme(value as Theme); }} />
    </Card>
  );
}

function Password({ username }: { username: string }) {
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const save = useChange<void>("dataChangePassword", () => ({ current, password }), "Changed your password.", () => { setCurrent(""); setPassword(""); });
  return (
    <Card>
      <form aria-label="Password" className="flex flex-col gap-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
        <Heading>Password</Heading>
        <input type="hidden" autoComplete="username" value={username} readOnly />
        <PasswordField label="Current password" current value={current} onChange={setCurrent} />
        <PasswordField label="New password" hint="At least 8 characters, without spaces" value={password} onChange={setPassword} />
        {save.error && <Wrong>{save.error.message}</Wrong>}
        <div className="flex flex-wrap items-center gap-3"><Button type="submit" disabled={save.isPending}>Change password</Button><span className="text-sm text-muted">You are then signed out everywhere else.</span></div>
      </form>
    </Card>
  );
}

function Address({ label, address }: { label: string; address: string }) {
  const [copied, setCopied] = useState("");
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="min-w-0 flex-1 basis-60"><Field label={label}><input readOnly value={address} onFocus={(e) => e.target.select()} className={FIELD} /></Field></div>
      <Button aria-label={`Copy: ${label}`} onClick={() => copy(address).then((done) => setCopied(done ? "Copied." : "Press Ctrl+C to copy it."))}>Copy</Button>
      <span role="status" className="self-center text-sm text-muted empty:hidden">{copied}</span>
    </div>
  );
}

function Apps({ profile }: { profile: Own }) {
  const [base, setBase] = useState("");
  useEffect(() => setBase(new URL(".", window.location.href).href), []);
  const feed = (type: string) => `${base}rssFeed?type=${type}&user=${encodeURIComponent(profile.account.id)}`;
  return (
    <Card className="flex flex-col gap-4">
      <Heading>Read in another app</Heading>
      {profile.catalog === "off" ? <p className="text-muted">The catalog for e-reader apps is off. An admin can switch it on in Settings, under Sign-in and access.</p> : (
        <>
          <p>Add this address to an e-reader app that supports OPDS. {profile.catalog === "shared" ? "The app asks for the name and password of the catalog. An admin knows them." : profile.ownPassword && "Sign in there with your user name and password of Bookbag."}</p>
          <Address label="Catalog address" address={`${base}opds`} />
        </>
      )}
      <p>Follow new books in a feed reader. Everyone who has a feed address can download its books, so do not share it.</p>
      <Address label={profile.audio ? "Feed address for eBooks" : "Feed address"} address={feed("eBook")} />
      {profile.audio && <Address label="Feed address for audiobooks" address={feed("AudioBook")} />}
    </Card>
  );
}

function Key({ profile }: { profile: Own }) {
  const client = useQueryClient();
  const [key, setKey] = useState("");
  const act = useMutation({
    mutationFn: (action: "new" | "remove") => change<{ key: string }>("dataOwnKey", { action }),
    onSuccess: (answer) => { setKey(answer.key); client.invalidateQueries({ queryKey: ["profile"] }); },
  });
  return (
    <Card className="flex flex-col gap-4">
      <Heading>API key</Heading>
      <p>Other programs use this key to act as you. Keep it secret.</p>
      {!profile.api && <p className="rounded-lg bg-warn px-3 py-2 text-sm text-warn-ink">The API is off now, so a key does not work until an admin switches it on.</p>}
      {key ? <><Address label="Your new key" address={key} /><p className="text-sm text-muted">Copy it now, because Bookbag shows it once.</p></>
        : <p role="status" className="text-muted">{profile.key ? "You have a key." : "You have no key."}</p>}
      {act.error && <Wrong>{act.error.message}</Wrong>}
      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={act.isPending} onClick={() => act.mutate("new")}>Make a new key</Button>
        {profile.key && <Button kind="danger" disabled={act.isPending} onClick={() => act.mutate("remove")}>Remove the key</Button>}
        {profile.key && !key && <span className="text-sm text-muted">A new key replaces the one you have.</span>}
      </div>
    </Card>
  );
}

function SignedIn({ profile }: { profile: Own }) {
  const out = useChange<string>("dataSignOut", (session) => ({ session }), "Signed out there.");
  return (
    <Card className="flex flex-col gap-3">
      <Heading>Where you are signed in</Heading>
      <ul>
        {profile.sessions.map((one) => (
          <li key={one.id} className="flex min-h-14 items-center justify-between gap-3 border-t border-line py-2 first:border-0">
            <span className="min-w-0 [overflow-wrap:anywhere]"><span className="block font-semibold">{browserName(one.browser)}</span>
              <span className="block text-sm text-muted">Since {one.started ? moment(new Date(one.started * 1000).toISOString()) : "an unknown time"}{one.address && `, from ${one.address}`}</span></span>
            {one.here ? <span className="flex-none text-sm font-semibold text-soft-ink">This one</span> : <Button aria-label={`Sign out: ${browserName(one.browser)}`} disabled={out.isPending} onClick={() => out.mutate(one.id)}>Sign out</Button>}
          </li>
        ))}
      </ul>
      {out.error && <Wrong>{out.error.message}</Wrong>}
      {profile.sessions.length > 1 && <div><Button kind="danger" disabled={out.isPending} onClick={() => out.mutate("others")}>Sign out everywhere else</Button></div>}
    </Card>
  );
}

export function ProfilePage() {
  const { data, error, refetch } = useQuery({ queryKey: ["profile"], queryFn: () => read<Profile>("dataProfile") });
  return (
    <Shell current="" title="Your profile" page="profile">
      {!data && (error ? <Problem error={error} retry={refetch} /> : <Loading className="h-96" />)}
      {data && !data.account && <><p>You use Bookbag without an account, so there is not much to change here.</p><div className="max-w-xl"><Look /></div></>}
      {data?.account && (
        <div className="grid max-w-5xl items-start gap-4 lg:grid-cols-2">
          <div className="flex min-w-0 flex-col gap-4"><Details profile={data} />{data.ownPassword && <Password username={data.account.username} />}<Look /></div>
          <div className="flex min-w-0 flex-col gap-4"><Apps profile={data} /><Key profile={data} />{data.sessions.length > 0 && <SignedIn profile={data} />}</div>
        </div>
      )}
    </Shell>
  );
}
