import type { Metadata } from "next";
import { EditAuthorPage } from "@/components/edit-author-page";

export const metadata: Metadata = { title: "Edit author details" };

export default function Page() {
  return <EditAuthorPage />;
}
