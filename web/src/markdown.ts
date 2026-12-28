import DOMPurify from 'dompurify';
import { marked } from 'marked';

DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A') {
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noreferrer');
  }
});

/** An answer in the chat. Without pictures: loading one could send words from the repo to somebody's server. */
export const chatHtml = (markdown: string) => DOMPurify.sanitize(marked.parse(markdown, { async: false }), { FORBID_TAGS: ['img', 'picture', 'source', 'video', 'audio', 'svg', 'style', 'form', 'input', 'button'], FORBID_ATTR: ['style', 'background', 'poster'] });
/** A post or an issue. The server's content policy keeps it from loading pictures from other sites: see api.py. */
export const toHtml = (markdown: string) => DOMPurify.sanitize(marked.parse(markdown, { async: false }), { FORBID_TAGS: ['style', 'form', 'input', 'button'], FORBID_ATTR: ['style'] });
