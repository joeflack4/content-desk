import { describe, expect, it } from 'vitest';
import { ago, pieces } from './comments';
import { parseDate, parseTime, showDate, whenText } from './schedule';

describe('schedule', () => {
  it('reads a US date and stores it without shifting the day', () => {
    expect(parseDate('01/31/2027')).toBe('2027-01-31');
    expect(parseDate(' 1/5/2027 ')).toBe('2027-01-05');
    expect(parseDate('02/29/2028')).toBe('2028-02-29');
    expect(parseDate('01/01/1999')).toBe('1999-01-01');
    for (const x of ['', '31/01/2027', '02/29/2027', '04/31/2027', '2027-01-31', '1/1/27']) expect(parseDate(x)).toBeNull();
    expect(showDate('2027-01-31')).toBe('01/31/2027');
  });
  it('reads a 24 hour time', () => {
    expect(parseTime('9:30')).toBe('09:30');
    expect(parseTime('23:59')).toBe('23:59');
    for (const x of ['', '24:00', '12:60', '12', '9:3 pm']) expect(parseTime(x)).toBeNull();
  });
  it('shows the date, with the time if there is one', () => {
    expect(whenText('2027-01-31', null)).toBe('01/31/2027');
    expect(whenText('2027-01-31', '09:30')).toBe('01/31/2027, 09:30');
  });
});

describe('comments', () => {
  const now = new Date('2026-05-20T12:00:00Z');
  it('says how long ago', () => {
    expect(ago('2026-05-20T11:59:40Z', now)).toBe('just now');
    expect(ago('2026-05-20T11:55:00Z', now)).toBe('5 min ago');
    expect(ago('2026-05-20T09:00:00Z', now)).toBe('3 h ago');
    expect(ago('2026-05-19T09:00:00Z', now)).toBe('1 day ago');
    expect(ago('2026-03-02T12:00:00Z', now)).toBe('Mar 2');
    expect(ago('2025-03-02T12:00:00Z', now)).toBe('Mar 2, 2025');
  });
  it('finds addresses and leaves the rest as typed', () => {
    expect(pieces('See https://example.com/a(b). <b>no</b>')).toEqual([
      { text: 'See ', link: false }, { text: 'https://example.com/a(b)', link: true }, { text: '. <b>no</b>', link: false }]);
    expect(pieces('(https://example.com)')).toEqual([{ text: '(', link: false }, { text: 'https://example.com', link: true }, { text: ')', link: false }]);
    expect(pieces('javascript:alert(1)')).toEqual([{ text: 'javascript:alert(1)', link: false }]);
  });
});
