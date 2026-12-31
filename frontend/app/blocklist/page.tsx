import type { Metadata } from "next";
import { BlockedPage } from "@/components/blocked-page";

export const metadata: Metadata = { title: "Blocked releases" };

export default function Page() {
  return <BlockedPage />;
}
