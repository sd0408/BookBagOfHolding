/** Copies a text. Browsers only have the clipboard on HTTPS and on the computer itself, so this also tries the old way */
export async function copy(text: string, input?: HTMLInputElement | null) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // an input outside an open dialog can't be selected, so a dialog has to give its own
    const box = input ?? document.body.appendChild(Object.assign(document.createElement("textarea"), { value: text, readOnly: true }));
    box.select();
    const done = document.execCommand("copy");
    if (!input) box.remove();
    return done;
  }
}
