/** What the pages for getting in know before someone signs in. See bookbagofholding/web/entry_data.py */
export type Entry = {
  method: "Forms" | "Basic" | "External" | "None";
  /** People can ask for an account */
  ask: boolean;
  contact: string;
  /** Without users, the first setup starts */
  users: boolean;
  admin: boolean;
};

export type AccountQuestion = {
  id: number;
  kind: "account" | "password";
  userId: string;
  username: string;
  name: string;
  email: string;
  message: string;
  time: number;
};

export type SignedIn = { id: string; started: number; browser: string; address: string; here: boolean };
export type Profile = {
  account: { id: string; username: string; name: string; email: string; bookType: string };
  bookTypes: string[];
  /** Otherwise another service knows the user name and the password */
  ownPassword: boolean;
  key: boolean;
  api: boolean;
  /** Whose name and password opens the catalog for e-reader apps */
  catalog: "off" | "shared" | "own";
  audio: boolean;
  sessions: SignedIn[];
} | { account: null };

const BROWSERS: [RegExp, string][] = [
  [/Edg/, "Edge"], [/OPR|Opera/, "Opera"], [/SamsungBrowser/, "Samsung Internet"], [/Firefox|FxiOS/, "Firefox"], [/Chrome|CriOS/, "Chrome"], [/Safari/, "Safari"],
];
const DEVICES: [RegExp, string][] = [
  [/iPhone/, "an iPhone"], [/iPad/, "an iPad"], [/Android/, "Android"], [/Windows/, "Windows"], [/Mac OS X/, "a Mac"], [/CrOS/, "a Chromebook"], [/Linux/, "Linux"],
];

/** Like "Firefox on Windows", from what a browser says about itself */
export function browserName(agent: string) {
  const find = (list: [RegExp, string][]) => list.find(([pattern]) => pattern.test(agent))?.[1];
  const browser = find(BROWSERS);
  const device = find(DEVICES);
  return browser && device ? `${browser} on ${device}` : (browser ?? "Another browser");
}

/** What is wrong with a new password, or an empty text */
export function passwordProblem(password: string, again: string) {
  if (password.length < 8 || /\s/.test(password)) return "The password needs at least 8 characters, without spaces.";
  return password === again ? "" : "The two passwords are different.";
}

/** Like "Found, 1,792 books" */
export function foundText(kind: "ebook" | "audiobook" | "downloads", { found, more }: { found: number; more: boolean }) {
  if (kind === "downloads") return "Bookbag can use this folder.";
  if (!found) return more ? "Found. Bookbag is still looking for books in it." : "Found. There are no books in it yet.";
  const name = kind === "audiobook" ? "audiobook" : "eBook file";
  return `Found, ${more ? "more than " : ""}${found.toLocaleString("en-US")} ${name}${found === 1 ? "" : "s"}.`;
}
