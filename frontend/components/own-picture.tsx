"use client";

import { useState } from "react";
import { FileButton } from "@/components/file-button";
import { Button, FIELD, Field } from "@/components/ui";

/** A picture from someone's own device, or from an address */
export function OwnPicture({ busy, use }: { busy: boolean; use: (from: { address: string } | { picture: File }) => void }) {
  const [address, setAddress] = useState("");
  return (
    <>
      <FileButton accept="image/jpeg,image/png,image/webp,image/gif" choose={(picture) => use({ picture })}>Upload a picture</FileButton>
      <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); use({ address }); }}>
        <div className="min-w-0 flex-1">
          <Field label="Address of a picture">
            <input type="url" required className={FIELD} value={address} onChange={(e) => setAddress(e.target.value)} placeholder="https://" />
          </Field>
        </div>
        <Button type="submit" disabled={busy}>Use it</Button>
      </form>
    </>
  );
}
