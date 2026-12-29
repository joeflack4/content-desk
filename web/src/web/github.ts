/** What GitHub sent the person back with: `APP_URL/?from=github&code=…&state=…`. null: they didn't come from there. */
export type FromGithub = { code: string; state: string } | { denied: true } | null;

/** Reads it and takes it out of the address at once, so that it isn't kept in the history or copied along. */
export function fromGithub(): FromGithub {
  const given = new URLSearchParams(location.search);
  if (given.get('from') !== 'github') return null;
  history.replaceState(null, '', location.pathname + location.hash);
  const code = given.get('code'), state = given.get('state');
  return code && state ? { code, state } : { denied: true };
}
