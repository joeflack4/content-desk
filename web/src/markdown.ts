import DOMPurify from 'dompurify';
import { marked } from 'marked';
import { fileName, linkable, onWeb } from './scope';

DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A') {
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noreferrer');
  }
});

/** An answer in the chat. Without pictures: loading one could send words from the repo to somebody's server. */
export const chatHtml = (markdown: string) => DOMPurify.sanitize(marked.parse(markdown, { async: false }), { FORBID_TAGS: ['img', 'picture', 'source', 'video', 'audio', 'svg', 'style', 'form', 'input', 'button'], FORBID_ATTR: ['style', 'background', 'poster'] });
const clean = (html: string) => DOMPurify.sanitize(html, { FORBID_TAGS: ['style', 'form', 'input', 'button'], FORBID_ATTR: ['style'] });

/** A post or an issue. The server's content policy keeps it from loading pictures from other sites: see api.py. */
export const toHtml = (markdown: string, breaks = false) => {
  const html = clean(marked.parse(markdown, { async: false, breaks }));
  return onWeb() ? linked(html) : html;
};

/** Each picture and video as a plain link, or as its name when there's nowhere to link to. A template loads nothing. */
function linked(html: string) {
  const box = document.createElement('template');
  box.innerHTML = html;
  box.content.querySelectorAll('img, video, audio').forEach((el) => {
    const address = el.getAttribute('src') ?? el.querySelector('source')?.getAttribute('src') ?? '';
    const to = linkable(address) && !el.closest('a') ? document.createElement('a') : document.createElement('span');
    to.textContent = el.getAttribute('alt') || fileName(address);
    if (to instanceof HTMLAnchorElement) { to.href = address; to.target = '_blank'; to.rel = 'noreferrer'; }
    el.replaceWith(to);
  });
  box.content.querySelectorAll('source, picture > :not(a, span)').forEach((el) => el.remove());
  return box.innerHTML;
}

/** The same, with the pictures that lie beside the text. `breaks`: a single line break stays one, as in a short post. */
export const toPreview = (markdown: string, folder: string, breaks = false) => toHtml(markdown.replace(/(!\[[^\]]*\]\()([^)\s]+)/g, (_, start, path) => start + fileUrl(folder, path)), breaks);

/** Where the app serves a file. Full addresses, and paths out of the repo, stay as they are. */
export function fileUrl(folder: string, path: string): string {
  if (/^([a-z][\w+.-]*:|\/|#)/i.test(path)) return path;
  const at: string[] = folder.split('/');
  for (const x of path.split('/')) {
    if (x === '..') { if (!at.length) return path; at.pop(); } else if (x !== '.') at.push(x);
  }
  let file = at.join('/');
  try { file = decodeURI(file); } catch { /* a % that's part of the name */ }
  return `api/file?path=${encodeURIComponent(file)}`;
}
