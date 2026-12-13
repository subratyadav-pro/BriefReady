export function markdownText(value) {
  return value.trim().replace(/\s+/g, ' ')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/[\\`*_{}\[\]()#+!|~]/g, (char) => `\\${char}`);
}

export async function copyText(text, clipboard = globalThis.navigator?.clipboard) {
  if (!clipboard?.writeText) throw new Error('Clipboard unavailable.');
  await clipboard.writeText(text);
}

export function downloadText(text, filename, documentRef = document, url = URL) {
  const file = new Blob([text], { type: 'text/markdown;charset=utf-8' });
  const link = documentRef.createElement('a');
  const href = url.createObjectURL(file);
  link.href = href;
  link.download = filename;
  documentRef.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    setTimeout(() => url.revokeObjectURL(href), 1000);
  }
}

const entities = { '&lt;': '<', '&gt;': '>', '&amp;': '&', '&quot;': '"' };

export function inlineMarkdown(text) {
  const segments = [];
  const tokens = /\\([\\`*_{}\[\]()#+!|~])|(`+)(.+?)\2|\*\*([^*]+)\*\*|&(lt|gt|amp|quot);/g;
  let cursor = 0;
  for (const match of text.matchAll(tokens)) {
    if (cursor < match.index) segments.push({ kind: 'text', text: text.slice(cursor, match.index) });
    if (match[1]) segments.push({ kind: 'text', text: match[1] });
    else if (match[2]) segments.push({ kind: 'code', text: match[3].trim() });
    else if (match[4]) segments.push({ kind: 'strong', text: match[4] });
    else segments.push({ kind: 'text', text: entities[match[0]] });
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) segments.push({ kind: 'text', text: text.slice(cursor) });
  return segments;
}

export function markdownBlocks(markdown) {
  const blocks = [];
  let list = null;
  for (const line of markdown.split(/\r?\n/)) {
    const bullet = line.match(/^[-*] (.+)$/);
    if (bullet) {
      if (!list) { list = { kind: 'list', items: [] }; blocks.push(list); }
      list.items.push(bullet[1]);
      continue;
    }
    list = null;
    const heading = line.match(/^(#{1,6}) (.+)$/);
    if (heading) blocks.push({ kind: 'heading', level: heading[1].length, text: heading[2] });
    else if (line.trim()) blocks.push({ kind: 'paragraph', text: line });
  }
  return blocks;
}
