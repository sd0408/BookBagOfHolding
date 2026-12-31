import type { Metadata } from "next";
import { AskAccessPage } from "@/components/entry-pages";

export const metadata: Metadata = { title: "Ask for an account" };

export default function Page() {
  return <AskAccessPage />;
}
