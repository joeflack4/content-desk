/** Which team this tab shows, on the web. Local: null, and everything here gives back what it was given. */
export const scope = { team: null as number | null };

/** A key for something kept in the browser. */
export const scoped = (key: string) => (scope.team === null ? key : `${key}@${scope.team}`);

/** The web version is about text: it never loads a picture or a video, it links to it. */
export const onWeb = () => scope.team !== null;

/** Only a full address leads somewhere on the web: the web version serves no files. */
export const linkable = (address: string) => /^https?:\/\//i.test(address);

/** What a link to a file is called, when nothing else was given. */
export function fileName(address: string) {
  if (/^data:/i.test(address)) return 'Picture';
  const given = /[?&]path=([^&]*)/.exec(address)?.[1] ?? address.split(/[?#]/)[0];
  let out = given;
  try { out = decodeURIComponent(given); } catch { /* a % that's part of the name */ }
  return out.replace(/\/+$/, '').split('/').pop() || 'File';
}
