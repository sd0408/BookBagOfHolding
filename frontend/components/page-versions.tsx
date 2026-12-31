"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SettingsShell } from "@/components/settings-shell";
import { Button, Card, Loading, Problem } from "@/components/ui";
import { change, read, type PageSwitch, type PageSwitches } from "@/lib/api";

function Row({ page }: { page: PageSwitch }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (version: "old" | "new") => change<PageSwitches>("dataSetPage", { name: page.name, version }),
    onSuccess: (answer) => client.setQueryData(["pages"], answer),
  });
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-line py-4 first:border-0 first:pt-0 last:pb-0">
      <div className="flex-[1_1_220px]">
        <h2 className="font-semibold">{page.title}</h2>
        <p className="text-sm text-muted" role="status">
          {page.new && page.ready && "Everyone sees the new version."}
          {page.new && !page.ready && "The files of the new version are missing, so everyone sees the old one."}
          {!page.new && "Everyone sees the old version. Admins can still open the new one."}
        </p>
        {save.error && (
          <p role="alert" className="text-sm text-bad-ink">
            {save.error.message}
          </p>
        )}
      </div>
      {page.ready && !page.new && (
        <a href={`switchPage?page=${page.name}&version=new`} className="text-soft-ink underline underline-offset-2">
          Open the new version
        </a>
      )}
      <Button
        kind={page.new ? "plain" : "primary"}
        disabled={save.isPending || (!page.ready && !page.new)}
        onClick={() => save.mutate(page.new ? "old" : "new")}
      >
        {page.new ? "Go back to the old version" : "Use the new version"}
      </Button>
    </li>
  );
}

export function PageVersions() {
  const { data, error, refetch } = useQuery({ queryKey: ["pages"], queryFn: () => read<PageSwitches>("dataPages") });
  return (
    <SettingsShell section="New pages">
      <p className="max-w-2xl text-muted">
        Everyone sees the new version of a page as soon as it is ready. If something is wrong with one, you can set it back
        to the old version here. People can also do that for themselves, with the link at the bottom of each page.
      </p>
      {!data && error && <Problem error={error} retry={refetch} />}
      {!data && !error && <Loading className="h-24" />}
      {data && (
        <Card>
          <ul>
            {data.pages.map((page) => (
              <Row key={page.name} page={page} />
            ))}
          </ul>
        </Card>
      )}
    </SettingsShell>
  );
}
