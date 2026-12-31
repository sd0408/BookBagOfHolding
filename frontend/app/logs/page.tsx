import type { Metadata } from "next";
import { LogsPage } from "@/components/logs-page";

export const metadata: Metadata = { title: "Logs" };

export default function Page() {
  return <LogsPage />;
}
