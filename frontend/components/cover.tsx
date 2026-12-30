"use client";

import { useState } from "react";

const COLOURS = ["#1f4e5f", "#7a2e2e", "#3d3a6b", "#7a5312", "#245c3a", "#5b2a55", "#2b2f36", "#8a3b12"];

export function coverColour(title: string) {
  let sum = 0;
  for (const letter of title) sum += letter.codePointAt(0)!;
  return COLOURS[sum % COLOURS.length];
}

/** The cover of a book, or a drawn one with the title when there is no picture */
export function Cover({ title, author, src, small }: { title: string; author: string; src: string; small?: boolean }) {
  const [failed, setFailed] = useState(false);
  if (src && !failed) {
    return (
      <img
        src={src}
        alt=""
        loading="lazy"
        onError={() => setFailed(true)}
        className={`aspect-2/3 w-full bg-sunk object-cover ${small ? "rounded" : "rounded-md"}`}
      />
    );
  }
  if (small)
    return (
      <span
        aria-hidden="true"
        style={{ background: coverColour(title) }}
        className="flex aspect-2/3 w-full items-center justify-center rounded text-xs font-bold text-white"
      >
        {title.slice(0, 1).toUpperCase()}
      </span>
    );
  return (
    <div
      aria-hidden="true"
      style={{ background: coverColour(title) }}
      className="flex aspect-2/3 w-full flex-col justify-between overflow-hidden rounded-md p-3 text-white"
    >
      <span className="line-clamp-5 font-display leading-tight font-bold">{title}</span>
      <span className="line-clamp-2 text-xs">{author}</span>
    </div>
  );
}
