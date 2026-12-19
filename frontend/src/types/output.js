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
  const lines = markdown.split(/\r?\n/);
  const cells = (line) => line.trim().slice(1, -1).split(/(?<!\\)\|/).map((cell) => cell.trim());
  const tableLine = (line) => line?.trim().startsWith('|') && line.trim().endsWith('|');
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    if (tableLine(line) && tableLine(lines[index + 1])) {
      const headings = cells(line);
      const separator = cells(lines[index + 1]);
      if (headings.length > 1 && separator.length === headings.length && separator.every((part) => /^:?-{3,}:?$/.test(part))) {
        const rows = [];
        index += 1;
        while (tableLine(lines[index + 1]) && cells(lines[index + 1]).length === headings.length) {
          rows.push(cells(lines[++index]));
        }
        blocks.push({ kind: 'table', headings, rows });
        list = null;
        continue;
      }
    }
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
