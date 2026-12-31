/** When you want to post. Dates are wall-clock text ("2027-01-31", "09:30"): no Date object, which could shift the day. */
const two = (n: string | number) => String(n).padStart(2, '0');

/** "01/31/2027" (or "1/31/2027") to "2027-01-31". null: not such a date. */
export function parseDate(text: string): string | null {
  const m = /^\s*(\d{1,2})\/(\d{1,2})\/(\d{4})\s*$/.exec(text);
  if (!m) return null;
  const [month, day, year] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
  return days && day >= 1 && day <= days && year > 0 ? `${m[3]}-${two(month)}-${two(day)}` : null;
}

/** "9:30" to "09:30". null: not a time of day. */
export function parseTime(text: string): string | null {
  const m = /^\s*(\d{1,2}):(\d{2})\s*$/.exec(text);
  return m && Number(m[1]) < 24 && Number(m[2]) < 60 ? `${two(m[1])}:${m[2]}` : null;
}

export const showDate = (on: string) => on.replace(/^(\d{4})-(\d{2})-(\d{2})$/, '$2/$3/$1');
export const whenText = (on: string, time: string | null) => (time ? `${showDate(on)}, ${time}` : showDate(on));
