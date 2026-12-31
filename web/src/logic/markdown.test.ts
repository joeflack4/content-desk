import { expect, it, vi } from 'vitest';

vi.mock('dompurify', () => ({ default: { addHook: () => {}, sanitize: (html: string) => html } }));   // it needs a browser
const { fileUrl, toPreview } = await import('../markdown');

it('finds pictures beside a text, and leaves other addresses alone', () => {
  expect(fileUrl('posts/a', 'map.svg')).toBe('api/file?path=posts%2Fa%2Fmap.svg');
  expect(fileUrl('posts/a', './images/the%20map.png')).toBe('api/file?path=posts%2Fa%2Fimages%2Fthe%20map.png');
  expect(fileUrl('posts/a', '../b/x.png')).toBe('api/file?path=posts%2Fb%2Fx.png');
  expect(fileUrl('posts/a', '100%.png')).toBe('api/file?path=posts%2Fa%2F100%25.png');
  for (const x of ['https://example.com/x.png', 'data:image/png;base64,AA', '/x.png', '../../../x.png']) expect(fileUrl('posts/a', x)).toBe(x);
  expect(toPreview('![A map](map.svg)', 'posts/a')).toContain('src="api/file?path=posts%2Fa%2Fmap.svg"');
});

it('formats a short post too, and keeps its single line breaks', () => {
  const html = toPreview('## Head\n\n**bold** one\ntwo\n\n- a', 'posts/a', true);
  expect(html).toContain('<h2>Head</h2>');
  expect(html).toContain('<strong>bold</strong> one<br>two');
  expect(html).toContain('<li>a</li>');
  expect(toPreview('one\ntwo', 'posts/a')).not.toContain('<br>');
});
