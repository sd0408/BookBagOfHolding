"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { OldVersion } from "@/components/shell";
import { Button, Field, FIELD, Loading, Problem, TextLink } from "@/components/ui";
import { change, read } from "@/lib/api";
import { passwordProblem, type Entry } from "@/lib/entry";
import { useAddress } from "@/lib/hooks";

export const useEntry = () => useQuery({ queryKey: ["entry"], queryFn: () => read<Entry>("dataEntry") });

export const Wrong = ({ children }: { children: ReactNode }) => <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{children}</p>;

/** For everyone who isn't signed in: a card without the menu */
function Outside({ title, page, logo, children }: { title: string; page?: string; logo?: boolean; children: ReactNode }) {
  // what a person or a password manager fills in before the page runs would get lost, so there is no form until then
  const [running, setRunning] = useState(false);
  useEffect(() => setRunning(true), []);
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-rail px-4 py-6">
      <main className="flex w-full max-w-[400px] flex-col gap-4.5 rounded-2xl bg-surface px-6 py-8 sm:px-8 sm:py-9">
        {logo ? <img src="images/ll128.png" alt="" width={72} height={72} />
          : <p className="flex items-center gap-2 font-semibold text-muted"><img src="images/ll128.png" alt="" width={28} height={28} />Bookbag of Holding</p>}
        <h1 className="font-display text-[28px] leading-tight font-bold tracking-tight">{title}</h1>
        {running ? children : <Loading className="h-60" />}
      </main>
      {page && <p className="text-sm"><OldVersion page={page} className="text-rail-ink" /></p>}
    </div>
  );
}

/** Sends with the Enter key too */
function Form({ onSend, children }: { onSend: () => void; children: ReactNode }) {
  return <form className="flex flex-col gap-4.5" onSubmit={(event: FormEvent) => { event.preventDefault(); onSend(); }}>{children}</form>;
}

const Send = ({ busy, children }: { busy: boolean; children: ReactNode }) => <Button type="submit" kind="primary" disabled={busy} className="sm:min-h-11.5">{children}</Button>;

export function PasswordField({ label, hint, value, onChange, current }: { label: string; hint?: string; value: string; onChange: (value: string) => void; current?: boolean }) {
  const [shown, show] = useState(false);
  return (
    <div className="relative">
      <Field label={label} hint={hint}>
        <input type={shown ? "text" : "password"} autoComplete={current ? "current-password" : "new-password"} autoCapitalize="none" spellCheck={false}
          value={value} onChange={(e) => onChange(e.target.value)} className={`${FIELD} pr-16`} />
      </Field>
      <button type="button" aria-label={`${shown ? "Hide" : "Show"}: ${label}`} onClick={() => show(!shown)} className="absolute top-[26px] right-0 min-h-11 rounded-lg px-3 text-sm font-semibold text-soft-ink sm:min-h-10">{shown ? "Hide" : "Show"}</button>
    </div>
  );
}

export const NameField = ({ label = "User name", hint, value, onChange }: { label?: string; hint?: string; value: string; onChange: (value: string) => void }) => (
  <Field label={label} hint={hint}><input autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} className={FIELD} /></Field>
);
const EmailField = ({ value, onChange }: { value: string; onChange: (value: string) => void }) => (
  <Field label="Email"><input type="email" autoComplete="email" value={value} onChange={(e) => onChange(e.target.value)} className={FIELD} /></Field>
);

export function SignInPage() {
  const { data } = useEntry();
  const [query] = useAddress();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [stay, setStay] = useState(false);
  const send = useMutation({
    mutationFn: () => change<{ to: string }>("dataSignIn", { username, password, stay: stay ? "1" : "", to: query?.to ?? "" }),
    onSuccess: ({ to }) => window.location.replace(to),
  });
  if (data && data.method !== "Forms")
    return (
      <Outside title="Bookbag of Holding" logo>
        <p>You sign in with another service here, and it did not say who you are. Open Bookbag through that service.</p>
        {data.contact && <p>Questions go to {data.contact}.</p>}
      </Outside>
    );
  return (
    <Outside title="Bookbag of Holding" page="signIn" logo>
      <Form onSend={() => send.mutate()}>
        {send.error && <Wrong>{send.error.message}</Wrong>}
        <NameField value={username} onChange={setUsername} />
        <PasswordField label="Password" current value={password} onChange={setPassword} />
        <label className="flex min-h-8 items-center gap-2.5"><input type="checkbox" checked={stay} onChange={(e) => setStay(e.target.checked)} className="size-4.5 accent-primary" />Stay signed in</label>
        <Send busy={send.isPending || send.isSuccess}>{send.isPending || send.isSuccess ? "Signing in" : "Sign in"}</Send>
      </Form>
      <p className="flex flex-wrap justify-between gap-2 text-sm">
        <TextLink href="forgotPassword">Forgot your password?</TextLink>
        {data?.ask && <TextLink href="askAccess">Ask for an account</TextLink>}
      </p>
    </Outside>
  );
}

const Back = () => <p className="text-sm"><TextLink href="signIn">Back to sign in</TextLink></p>;

export function ForgotPage() {
  const { data } = useEntry();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const send = useMutation({ mutationFn: () => change("dataAskLink", { username, email }) });
  return (
    <Outside title="Forgot your password?" page="forgotPassword">
      {send.isSuccess ? (
        <p role="status">If this matches an account, an admin sees your question now. They can send you a link to choose a new password.</p>
      ) : (
        <Form onSend={() => send.mutate()}>
          <p>Enter your user name and email. If they match an account, an admin gets your question and can send you a link.</p>
          {send.error && <Wrong>{send.error.message}</Wrong>}
          <NameField value={username} onChange={setUsername} />
          <EmailField value={email} onChange={setEmail} />
          <Send busy={send.isPending}>Ask for a link</Send>
        </Form>
      )}
      {data?.contact && <p className="text-sm">You can also write to {data.contact}.</p>}
      <p className="text-sm text-muted">Are you the only admin? Set a new password on the computer that runs Bookbag, with the option <code className="whitespace-nowrap">--reset-password</code>. The README explains how, also for Docker.</p>
      <Back />
    </Outside>
  );
}

export function AskAccessPage() {
  const [values, setValues] = useState({ name: "", username: "", email: "", message: "" });
  const set = (next: Partial<typeof values>) => setValues((now) => ({ ...now, ...next }));
  const send = useMutation({ mutationFn: () => change("dataAskAccount", values) });
  return (
    <Outside title="Ask for an account">
      {send.isSuccess ? (
        <p role="status">Thank you. An admin sees your question now. If they add you, they send you a link to choose a password.</p>
      ) : (
        <Form onSend={() => send.mutate()}>
          {send.error && <Wrong>{send.error.message}</Wrong>}
          <Field label="Full name"><input autoComplete="name" maxLength={100} value={values.name} onChange={(e) => set({ name: e.target.value })} className={FIELD} /></Field>
          <NameField label="User name you would like" value={values.username} onChange={(username) => set({ username })} />
          <EmailField value={values.email} onChange={(email) => set({ email })} />
          <Field label="Message" hint="Such as who you are. You can leave it empty."><textarea rows={3} maxLength={1000} value={values.message} onChange={(e) => set({ message: e.target.value })} className={`${FIELD} py-2`} /></Field>
          <Send busy={send.isPending}>Send</Send>
        </Form>
      )}
      <Back />
    </Outside>
  );
}

export function ResetPage() {
  const [query] = useAddress();
  const token = query?.token ?? "";
  const { data, error, refetch } = useQuery({ queryKey: ["link", token], queryFn: () => change<{ username: string }>("dataPasswordFor", { token }), enabled: !!query, staleTime: Infinity });
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const send = useMutation({
    mutationFn: async () => {
      const problem = passwordProblem(password, again);
      if (problem) throw new Error(problem);
      return change("dataNewPassword", { token, password });
    },
    onSuccess: () => window.location.replace("home"),
  });
  return (
    <Outside title="Choose a new password" page="resetPassword">
      {!data ? (error ? <Problem error={error} retry={refetch} /> : <Loading className="h-48" />)
        : !data.username ? <><p role="alert">This link was used already, or it is too old. Ask an admin for a new one.</p><Back /></>
          : (
            <Form onSend={() => send.mutate()}>
              {send.error && <Wrong>{send.error.message}</Wrong>}
              <p>This is for the user <strong>{data.username}</strong>.</p>
              {/* so that a password manager knows whose it is */}
              <input type="hidden" autoComplete="username" value={data.username} readOnly />
              <PasswordField label="New password" hint="At least 8 characters, without spaces" value={password} onChange={setPassword} />
              <PasswordField label="New password again" value={again} onChange={setAgain} />
              <Send busy={send.isPending || send.isSuccess}>Save and sign in</Send>
              <p className="text-sm text-muted">A link works once. Ask an admin for a new one if this link is too old.</p>
            </Form>
          )}
    </Outside>
  );
}
