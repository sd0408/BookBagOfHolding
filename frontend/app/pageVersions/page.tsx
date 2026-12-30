import type { Metadata } from "next";
import { PageVersions } from "@/components/page-versions";

export const metadata: Metadata = { title: "New pages" };

export default function Page() {
  return <PageVersions />;
}
