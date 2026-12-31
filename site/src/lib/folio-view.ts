/**
 * Pure helpers for the folio page: the data the browser needs, the HTML of one
 * manuscript line, verse links, and the go-to search. No DOM access here.
 */
import { filterFolios, type FolioRow } from './folio-list.ts';
import type { FolioDoc, TeiColumn, TeiLine, Token, ZoneSegment } from './tei.ts';
import { folioRangeSpans, parseVerseQuery } from './verses.ts';

export interface ViewVerse {
  /** Reference, e.g. `Gen 34:12`. */
  ref: string;
  /** Recognition score of the zone, or null. */
  cert: number | null;
  /** Zone segments in image pixels; empty when the verse has no zone. */
  segments: ZoneSegment[];
  /** The `[column, line]` pairs that hold the verse, in reading order. */
  lines: [string, string][];
}

export interface NeighborFolio {
  folio: string;
  range: string;
}

export interface FolioViewData {
  folio: string;
  version: string;
  /** Manifest URL, or null for a folio with no verse zones. */
  manifest: string | null;
  imageService: string | null;
  width: number | null;
  height: number | null;
  /** The leaf in image pixels: `[x, y, width, height]`. */
  leaf: [number, number, number, number] | null;
  verses: ViewVerse[];
  prev: NeighborFolio | null;
  next: NeighborFolio | null;
}

const escapeHtml = (s: string): string =>
  s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] as string);

function verseLines(columns: TeiColumn[]): Map<string, [string, string][]> {
  const out = new Map<string, [string, string][]>();
  for (const col of columns) {
    for (const line of col.lines) {
      for (const ref of new Set(line.tokens.map((t) => t.verse))) {
        if (!ref) continue;
        if (!out.has(ref)) out.set(ref, []);
        out.get(ref)?.push([col.n, line.n]);
      }
    }
  }
  return out;
}

/**
 * Estimate the leaf inside the photo, which also holds a ruler and a color chart.
 * The leaf is a near-constant share of each photo, and the zones place it. This
 * is an estimate, not a measurement; "With ruler" always shows the whole photo.
 */
export function leafBounds(doc: FolioDoc): FolioViewData['leaf'] {
  const { width, height, zones } = doc.facsimile;
  const segs = Object.values(zones).flatMap((z) => z.segments);
  if (!width || !height || segs.length === 0) return null;
  const left = Math.min(...segs.map((s) => s[0]));
  const top = Math.min(...segs.map((s) => s[1]));
  const right = Math.max(...segs.map((s) => s[2]));
  const bottom = Math.max(...segs.map((s) => s[3]));
  const centerX = doc.columns.length > 1 ? (left + right) / 2 : width * 0.536;
  const w = Math.max(width * 0.78, (right - left) * 1.26);
  const h = Math.max(height * 0.75, (bottom - top) * 1.3);
  const x = Math.max(0, centerX - w / 2);
  const y = Math.max(height * 0.115, (top + bottom) / 2 - h / 2);
  return [Math.round(x), Math.round(y), Math.round(Math.min(w, width - x)), Math.round(Math.min(h, height - y))];
}

export function buildViewData(
  doc: FolioDoc,
  opts: {
    folio: string;
    version: string;
    manifest: string | null;
    prev: NeighborFolio | null;
    next: NeighborFolio | null;
  },
): FolioViewData {
  const lines = verseLines(doc.columns);
  return {
    ...opts,
    imageService: doc.facsimile.imageService,
    width: doc.facsimile.width,
    height: doc.facsimile.height,
    leaf: leafBounds(doc),
    verses: doc.verses.map((ref) => ({
      ref,
      cert: doc.facsimile.zones[ref]?.cert ?? null,
      segments: doc.facsimile.zones[ref]?.segments ?? [],
      lines: lines.get(ref) ?? [],
    })),
  };
}

function sectionHtml(subtype: string): string {
  if (subtype === 'pe') return '';
  const [glyph, title] =
    subtype === 'samekh'
      ? ['ס', 'Closed paragraph (setuma)']
      : [escapeHtml(subtype), 'Paragraph division'];
  return `<span class="section-tag" title="${title}">${glyph}</span>`;
}

function verseNumber(ref: string, firstVerse: string | null): string {
  const m = ref.match(/(\d+):(\d+)$/);
  if (!m) return escapeHtml(ref);
  return m[2] === '1' || ref === firstVerse ? `${m[1]}:${m[2]}` : m[2];
}

/**
 * The verse numbers for the gutter of one line, one for each verse that starts on it.
 * A gutter has room for two, so three or more become a range.
 */
export function lineVerseNumbers(line: TeiLine, firstVerse: string | null = null): { ref: string; label: string }[] {
  const starts = line.tokens.flatMap((t) =>
    t.verse && t.marks.some((m) => m.kind === 'verse') ? [{ ref: t.verse, label: verseNumber(t.verse, firstVerse) }] : [],
  );
  if (starts.length < 3) return starts;
  return [{ ref: starts[0].ref, label: `${starts[0].label}–${starts[starts.length - 1].label}` }];
}

/** `1 Kgs 3:14` -> `3:14`. The header names the book, and this fits in a gutter. */
export const chapterAndVerse = (ref: string): string => ref.slice(ref.lastIndexOf(' ') + 1);

/**
 * An erasure: the erased words struck through, and a box for the part that
 * cannot be read. `whole` makes the box fill a line that has nothing else.
 */
export function erasureHtml(t: Token, whole = false): string {
  const label = 'Erased text that cannot be read';
  const gap = `<span class="erased-gap${whole ? ' whole' : ''}" role="img" aria-label="${label}" title="${label}"></span>`;
  const text = (s: string) => `<del class="erased-text" title="Erased by the scribe">${escapeHtml(s)}</del>`;
  // Keep the TEI order: a gap may come before, between or after the readable words.
  const parts = t.parts ?? [...(t.text ? [t.text] : []), ...(t.illegible ? [null] : [])];
  return `<span class="erasure">${parts.map((p) => (p === null ? gap : text(p))).join(' ')}</span>`;
}

/**
 * True when a line holds only erasures that cannot be read, e.g. a fully erased line.
 * A setuma blank holds no text either way, so it does not count.
 */
export const isErasedLine = (line: TeiLine): boolean => {
  const texts = line.tokens.filter((t) => t.kind !== 'space');
  return texts.length > 0 && texts.every((t) => t.kind === 'erasure' && !t.text);
};

/**
 * One manuscript line as HTML. Words of the same verse share a `.verse-run`, so
 * a highlight also covers the spaces between them. No space follows a maqaf or
 * comes before a sof pasuq. An erasure stands outside the verse runs. A setuma
 * blank (`.tei-space`) also stands outside them, between the verse runs or at
 * the start of the line, and takes the place of the plain space between runs:
 * the highlight does not cover the blank.
 */
export function lineHtml(line: TeiLine): string {
  const whole = isErasedLine(line);
  const runs: { verse: string | null; tokens: Token[]; erasure: boolean; space: boolean }[] = [];
  for (const token of line.tokens) {
    const last = runs[runs.length - 1];
    const erasure = token.kind === 'erasure';
    const space = token.kind === 'space';
    if (space) runs.push({ verse: null, tokens: [token], erasure: false, space: true });
    else if (last && !last.space && !erasure && !last.erasure && last.verse === token.verse) last.tokens.push(token);
    else runs.push({ verse: token.verse, tokens: [token], erasure, space: false });
  }
  const tokenHtml = (t: Token): string => {
    const text = escapeHtml(t.text);
    const wordHtml = t.segments
      ? t.segments
          .map((s) => (s.rend ? `<span class="char-${s.rend}">${escapeHtml(s.text)}</span>` : escapeHtml(s.text)))
          .join('')
      : text;
    const body = t.kind === 'w' ? wordHtml : `<span class="${t.kind}">${text}</span>`;
    const sections = t.marks.flatMap((m) => (m.kind === 'section' ? [sectionHtml(m.subtype)] : [])).join('');
    return body + sections;
  };
  const noSpaceAfter = (t: Token): boolean => t.text.endsWith('־');
  // Words of a token list with the usual spacing rules (no space before a sof pasuq, none after a maqaf).
  const joinTokens = (tokens: Token[]): string => {
    let out = '';
    tokens.forEach((t, i) => {
      out += tokenHtml(t);
      const next = tokens[i + 1];
      if (next && next.kind !== 'sof-pasuq' && !noSpaceAfter(t)) out += ' ';
    });
    return out;
  };
  // One span around each run of consecutive tokens sharing the same damage/unclear state,
  // so text stays inside its verse run.
  const chunkTokens = (tokens: Token[]): Token[][] => {
    const chunks: Token[][] = [];
    for (const t of tokens) {
      const last = chunks[chunks.length - 1];
      if (last && (last[0].damage ?? null) === (t.damage ?? null) && (last[0].unclear ?? null) === (t.unclear ?? null)) {
        last.push(t);
      } else {
        chunks.push([t]);
      }
    }
    return chunks;
  };
  let html = '';
  runs.forEach((run, r) => {
    if (run.space) {
      html += '<span class="tei-space" aria-hidden="true"></span>';
      return;
    }
    if (run.erasure) {
      html += erasureHtml(run.tokens[0], whole);
      if (r < runs.length - 1 && !runs[r + 1].space) html += ' ';
      return;
    }
    const chunks = chunkTokens(run.tokens);
    let body = '';
    chunks.forEach((chunk, i) => {
      let inner = joinTokens(chunk);
      const reason = chunk[0].unclear;
      if (reason) {
        const title = reason === 'unclear' ? 'Unclear reading' : `Unclear reading (${reason})`;
        inner = `<span class="unclear" title="${escapeHtml(title)}">${inner}</span>`;
      }
      const agent = chunk[0].damage;
      if (agent) {
        inner = `<span class="damaged" title="${escapeHtml(`Text obscured by ${agent}`)}">${inner}</span>`;
      }
      body += inner;
      const next = chunks[i + 1];
      if (next && next[0].kind !== 'sof-pasuq' && !noSpaceAfter(chunk[chunk.length - 1])) body += ' ';
    });
    html += `<span class="verse-run" data-verse="${escapeHtml(run.verse ?? '')}">${body}</span>`;
    const lastToken = run.tokens[run.tokens.length - 1];
    if (r < runs.length - 1 && !runs[r + 1].space && !noSpaceAfter(lastToken)) html += ' ';
  });
  for (const mark of line.marks) {
    const s = sectionHtml(mark.subtype);
    if (s) html += (html ? ' ' : '') + s;
  }
  if (line.metamarks?.length) {
    const inner = line.metamarks
      .map((m) => `<span class="metamark metamark-${m.rend}">${escapeHtml(m.text)}</span>`)
      .join('');
    html += (html ? ' ' : '') + `<span class="metamark-line">${inner}</span>`;
  }
  return html;
}

/** `Gen 34:12` -> `Gen-34-12` */
export const refToHash = (ref: string): string => ref.replace(/[\s:]+/g, '-');

/** The verse key of a reference, for comparison across spellings of a book. */
export const refKey = (ref: string): number | null => parseVerseQuery(ref)?.start ?? null;

/** `Gen-34-12` or `exodus-3-14` -> a verse key, or null when it names no verse. */
export function hashToKey(hash: string): number | null {
  const m = hash.replace(/^#/, '').match(/^(.+)-(\d+)-(\d+)$/);
  return m ? refKey(`${decodeURIComponent(m[1]).replace(/-/g, ' ')} ${m[2]}:${m[3]}`) : null;
}

/** `Column 2, lines 16–22`; a verse that crosses columns lists each part. */
export function lineSummary(lines: [string, string][]): string {
  const byColumn = new Map<string, number[]>();
  for (const [col, line] of lines) {
    if (!byColumn.has(col)) byColumn.set(col, []);
    byColumn.get(col)?.push(Number(line));
  }
  return [...byColumn]
    .map(([col, ns]) => {
      const a = Math.min(...ns);
      const b = Math.max(...ns);
      return `Column ${col}, line${a === b ? ` ${a}` : `s ${a}–${b}`}`;
    })
    .join('; ');
}

/** The folios that a verse crosses into, for the selected-verse card. */
export function verseNeighbors(data: FolioViewData, ref: string): { label: string; folio: string }[] {
  const key = refKey(ref);
  const out: { label: string; folio: string }[] = [];
  if (key === null) return out;
  if (data.prev && folioRangeSpans(data.prev.range).at(-1)?.end === key) out.push({ label: 'Starts on', folio: data.prev.folio });
  if (data.next && folioRangeSpans(data.next.range)[0]?.start === key) out.push({ label: 'Continues on', folio: data.next.folio });
  return out;
}

export interface GoToHit {
  folio: string;
  range: string;
  href: string;
}

/** Search the folio list as the home page does. Folios whose name starts with the query come first. */
export function searchFolios(list: [string, string][], query: string, limit = 5): GoToHit[] {
  const q = query.trim();
  if (!q) return [];
  const rows: FolioRow[] = list.map(([folio, range]) => ({
    folio,
    range,
    search: `${folio} ${range}`.toLowerCase(),
    spans: folioRangeSpans(range),
  }));
  const needle = q.toLowerCase();
  const span = parseVerseQuery(q);
  const hash = span && span.start === span.end ? `#${encodeURIComponent(refToHash(q))}` : '';
  return filterFolios(rows, q)
    .sort((a, b) => Number(b.folio.toLowerCase().startsWith(needle)) - Number(a.folio.toLowerCase().startsWith(needle)))
    .slice(0, limit)
    .map((r) => ({ folio: r.folio, range: r.range, href: `/folio/${r.folio}/${hash}` }));
}
