/** A long name, cut with an ellipsis. Never in the middle of an emoji. */
export function cut(name: string, max = 24): string {
  const all = [...name];
  return all.length <= max ? name : `${all.slice(0, max - 1).join('').trimEnd()}…`;
}
