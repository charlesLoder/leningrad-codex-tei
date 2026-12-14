import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseFolioXml } from '../src/lib/tei.ts';

const here = dirname(fileURLToPath(import.meta.url));
const editionDir = join(here, '..', '..', 'edition');

describe('parseFolioXml', () => {
  it('parses a real folio from edition/', () => {
    const xml = readFileSync(join(editionDir, '002A.xml'), 'utf8');
    const doc = parseFolioXml(xml);
    assert.equal(doc.title, 'Leningrad Codex — 002A (Genesis 1:26 – Genesis 2:19)');
    assert.equal(
      doc.graphicUrl,
      'https://manuscripts.sefaria.org/leningrad-color/BIB_LENCDX_F002A.jpg',
    );
    assert.equal(doc.columns.length, 3);
    assert.ok(doc.verses.includes('Gen 1:26'));
    assert.ok(doc.verses.includes('Gen 2:19'));
    const firstToken = doc.columns[0].lines[0].tokens[0];
    // UXLC spelling: vav then holam (holam male), as the edition keeps it
    assert.equal(firstToken.text, 'וּבְע֣וֹף');
    assert.equal(firstToken.verse, 'Gen 1:26');
  });

  it('tolerates extra attributes, reordered attributes, and extra header children', () => {
    // Mirrors the index.xml `when`/`contributor` outage: new attributes or
    // children must not break parsing.
    const xml = `<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader>
    <fileDesc>
      <titleStmt>
        <title>Leningrad Codex — 099X (Genesis 1:1 – Genesis 1:2)</title>
        <respStmt xml:id="contrib-x" when="2026-09-18T04:37:25Z" contributor="Someone">
          <resp>TEI encoding</resp>
          <persName ref="mailto:x@example.com">X</persName>
          <date when="2026-09-18T04:37:25Z"/>
        </respStmt>
      </titleStmt>
    </fileDesc>
  </teiHeader>
  <facsimile>
    <surface xml:id="s">
      <graphic type="facsimile" xml:id="g1" url="https://example.test/f.jpg" when="2026-01-01" contributor="X"/>
    </surface>
  </facsimile>
  <text>
    <body>
      <div n="1" xml:id="ed1" type="edition" when="2026-01-01">
        <pb n="099X" xml:id="pb" contributor="X"/>
        <ab>
          <cb contributor="X" when="2026-01-01" n="1" xml:id="cb1"/>
          <lb xml:id="lb1" contributor="X" n="1"/>
          <milestone xml:id="v1" contributor="X" n="Genesis-1-1" unit="verse" when="2026-01-01"/>
          <w xml:id="w1" lemma="X" morph="noun" contributor="X">בְּרֵאשִׁ֖ית</w>
          <pc xml:id="pc1" contributor="X" type="sof-pasuq">׃</pc>
          <milestone unit="section" subtype="samekh" xml:id="s1" when="2026-01-01" contributor="X"/>
        </ab>
      </div>
    </body>
  </text>
</TEI>`;
    const doc = parseFolioXml(xml);
    assert.equal(doc.title, 'Leningrad Codex — 099X (Genesis 1:1 – Genesis 1:2)');
    assert.equal(doc.graphicUrl, 'https://example.test/f.jpg');
    assert.equal(doc.columns.length, 1);
    assert.deepEqual(doc.verses, ['Gen 1:1']);
    const line = doc.columns[0].lines[0];
    assert.equal(line.n, '1');
    assert.equal(line.tokens.length, 2);
    assert.equal(line.tokens[0].text, 'בְּרֵאשִׁ֖ית');
    assert.equal(line.tokens[0].verse, 'Gen 1:1');
    assert.equal(line.tokens[1].kind, 'sof-pasuq');
    assert.equal(line.tokens[1].marks.filter((m) => m.kind === 'section').length, 1);
  });

  it('handles whitespace/self-closing variations and nested markup in w', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title>T</title></titleStmt></fileDesc></teiHeader>
  <facsimile><surface><graphic url="https://example.test/g.jpg" /></surface></facsimile>
  <text><body><div
    type="edition">
      <cb
        n="1" />
      <lb
        n="7"  />
      <milestone unit="verse" n="Genesis-1-2"></milestone>
      <w xml:id="w1">a<seg>b</seg>c</w>
      <pc type="paseq" xml:id="p1" >׀</pc>
    </div></body></text>
</TEI>`;
    const doc = parseFolioXml(xml);
    assert.equal(doc.columns.length, 1);
    assert.equal(doc.columns[0].lines[0].n, '7');
    assert.equal(doc.columns[0].lines[0].tokens[0].text, 'abc');
    assert.equal(doc.columns[0].lines[0].tokens[1].kind, 'paseq');
    assert.deepEqual(doc.verses, ['Gen 1:2']);
  });

  it('keeps the inverted nun as its own token kind', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc><titleStmt><title>T</title></titleStmt></fileDesc></teiHeader>
  <text><body><div type="edition">
      <cb n="1"/><lb n="1"/>
      <w xml:id="w1">a</w>
      <pc type="sof-pasuq" xml:id="p1">׃</pc>
      <pc type="inverted-nun" xml:id="p2">׆</pc>
    </div></body></text>
</TEI>`;
    const doc = parseFolioXml(xml);
    const kinds = doc.columns[0].lines[0].tokens.map((t) => t.kind);
    assert.deepEqual(kinds, ['w', 'sof-pasuq', 'inverted-nun']);
  });
});

describe('erasures', () => {
  const read = (folio) => parseFolioXml(readFileSync(join(editionDir, `${folio}.xml`), 'utf8'));
  const line = (doc, col, n) => doc.columns.find((c) => c.n === col).lines.find((l) => l.n === n);

  it('reads erased words as one erasure token with no verse', () => {
    const tokens = line(read('147A'), '3', '13').tokens;
    const last = tokens[tokens.length - 1];
    assert.deepEqual(last, { text: 'ויאמר', kind: 'erasure', marks: [], verse: null, illegible: false, parts: ['ויאמר'] });
  });

  it('joins words with spaces and a sof pasuq with none', () => {
    assert.equal(line(read('148B'), '1', '10').tokens[0].text, 'לאמר הוצא את');
    assert.equal(line(read('053A'), '1', '5').tokens[0].text, 'המאור׃');
  });

  it('marks a gap as illegible', () => {
    const [erasure] = line(read('080B'), '1', '24').tokens;
    assert.deepEqual(erasure, { text: '', kind: 'erasure', marks: [], verse: null, illegible: true, parts: [null] });
  });

  it('keeps a gap and words in TEI order', () => {
    const [erasure] = line(read('171B'), '2', '1').tokens;
    assert.deepEqual(erasure.parts, [null, 'אשר בגבעה ועזא']);
    assert.equal(erasure.text, 'אשר בגבעה ועזא');
    assert.equal(erasure.illegible, true);
  });

  it('keeps a pe on a line that holds only an erasure', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">
      <cb n="1"/><lb n="1"/>
      <milestone unit="section" subtype="pe"/>
      <del rend="erasure"><gap reason="illegible"/></del>
    </div></body></text></TEI>`;
    const l = parseFolioXml(xml).columns[0].lines[0];
    assert.equal(l.tokens[0].kind, 'erasure');
    assert.deepEqual(l.marks, [{ kind: 'section', subtype: 'pe' }]);
  });

  it('starts the verse at the first real word after an erasure', () => {
    const [erasure, first] = line(read('415A'), '1', '1').tokens;
    assert.equal(erasure.kind, 'erasure');
    assert.deepEqual(first.marks, [{ kind: 'verse', ref: 'Prov 15:26' }]);
    assert.equal(first.verse, 'Prov 15:26');
  });

  it('gives a section mark to the word before an erasure', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">
      <cb n="1"/><lb n="1"/>
      <milestone unit="verse" n="Genesis-1-1"/><w xml:id="w1">a</w>
      <del rend="erasure"><gap reason="illegible"/></del>
      <milestone unit="section" subtype="samekh"/>
    </div></body></text></TEI>`;
    const [w, erasure] = parseFolioXml(xml).columns[0].lines[0].tokens;
    assert.deepEqual(w.marks.at(-1), { kind: 'section', subtype: 'samekh' });
    assert.deepEqual(erasure.marks, []);
  });

  it('parses metamarks on column-boundary pe lines', () => {
    const doc = read('067A');
    const col2 = doc.columns.find((c) => c.n === '2');
    const lastLine = col2.lines.at(-1);
    assert.equal(lastLine.n, '27');
    assert.deepEqual(lastLine.metamarks, [
      { text: 'פ', rend: 'start' },
      { text: 'פ', rend: 'end' },
    ]);
  });
});

it('parseFolioXml reads credits, skips the project entry, and drops emails', () => {
  const xml = readFileSync(join(editionDir, '001B.xml'), 'utf8');
  const doc = parseFolioXml(xml);
  assert.ok(!doc.credits.some((c) => c.id === 'leningrad-codex-tei'));
  const names = doc.credits.flatMap((c) => c.names);
  assert.ok(names.includes('Christopher V. Kimball'));
  assert.ok(names.includes('Charles W. Loder'));
  assert.ok(!JSON.stringify(doc.credits).includes('mailto'));
  assert.ok(!JSON.stringify(doc.credits).includes('@'));
  const uxlc = doc.credits.find((c) => c.id === 'source-uxlc');
  assert.equal(doc.model, 'gemini-3.8-flash');
  assert.ok(uxlc.resp.some((p) => p.href?.includes('tanach.us')));
});

describe('setuma spaces', () => {
  const read = (folio) => parseFolioXml(readFileSync(join(editionDir, `${folio}.xml`), 'utf8'));
  const line = (doc, col, n) => doc.columns.find((c) => c.n === col).lines.find((l) => l.n === n);

  it('reads a space at the start of a line as a token with no verse (067B col. 1 line 3)', () => {
    const tokens = line(read('067B'), '1', '3').tokens;
    assert.deepEqual(tokens[0], { text: '', kind: 'space', marks: [], verse: null });
    assert.equal(tokens[1].verse, 'Lev 18:11');
    assert.deepEqual(tokens[1].marks, [{ kind: 'verse', ref: 'Lev 18:11' }]);
  });

  it('reads a space in the middle of a line, after the sof pasuq (003B col. 1 line 19)', () => {
    const tokens = line(read('003B'), '1', '19').tokens;
    const at = tokens.findIndex((t) => t.kind === 'space');
    assert.ok(at > 0);
    assert.equal(tokens[at - 1].kind, 'sof-pasuq');
    assert.equal(tokens[at + 1].verse, 'Gen 5:3');
  });
});

describe('damage spans', () => {
  const read = (folio) => parseFolioXml(readFileSync(join(editionDir, `${folio}.xml`), 'utf8'));
  const line = (doc, col, n) => doc.columns.find((c) => c.n === col).lines.find((l) => l.n === n);

  it('reads the words of a damageSpan as damaged verse text (072A col. 2 line 21)', () => {
    const tokens = line(read('072A'), '2', '21').tokens;
    assert.deepEqual(tokens.map((t) => t.damage), Array(6).fill('tape'));
    assert.ok(tokens.every((t) => t.verse === 'Lev 25:50'));
  });

  it('closes the span at the anchor and leaves later words untouched', () => {
    const tokens = line(read('072A'), '2', '22').tokens;
    assert.ok(tokens.every((t) => !t.damage));
  });

  it('matches spanTo with or without a leading hash', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">
      <cb n="1"/><lb n="1"/>
      <milestone unit="verse" n="Genesis-1-1"/>
      <damageSpan agent="tape" spanTo="end"/><w xml:id="w1">a</w>
      <anchor xml:id="end"/><w xml:id="w2">b</w>
    </div></body></text></TEI>`;
    const [a, b] = parseFolioXml(xml).columns[0].lines[0].tokens;
    assert.equal(a.damage, 'tape');
    assert.equal(b.damage, undefined);
  });

  it('defaults the agent and keeps the damage out of erasures', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">
      <cb n="1"/><lb n="1"/>
      <damageSpan spanTo="#end"/><w xml:id="w1">a</w>
      <del rend="erasure"><w>b</w></del>
      <anchor xml:id="end"/>
    </div></body></text></TEI>`;
    const [w, erasure] = parseFolioXml(xml).columns[0].lines[0].tokens;
    assert.equal(w.damage, 'damage');
    assert.equal(erasure.damage, undefined);
  });
});

describe('unclear parsing', () => {
  it('marks words inside <unclear> with its reason and keeps them in the verse', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">
      <cb n="3"/><lb n="14"/>
      <milestone unit="verse" n="Samuel_2-3-3"/>
      <w xml:id="w1">אֵ֖שֶׁת</w>
      <unclear reason="illegible"><w xml:id="w2">נָבָ֣ל</w></unclear>
      <unclear><w xml:id="w3">ב</w></unclear>
    </div></body></text></TEI>`;
    const [a, b, c] = parseFolioXml(xml).columns[0].lines[0].tokens;
    assert.equal(a.unclear, undefined);
    assert.equal(b.unclear, 'illegible');
    assert.equal(b.verse, '2 Sam 3:3');
    assert.equal(c.unclear, 'unclear');
  });
});

describe('special letter parsing', () => {
  it('parses <c rend="..."> inside <w> into segments while preserving text', () => {
    const xml = `<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">
      <cb n="1"/><lb n="1"/>
      <milestone unit="verse" n="Leviticus-11-42"/>
      <w xml:id="w1">גָּח֜<c rend="large">וֹ</c>ן</w>
      <w xml:id="w2">אֹ֖רֶ<c rend="small">ן</c></w>
      <w xml:id="w3">מְ<c rend="superscript">נַ</c>שֶּׁ֜ה</w>
      <w xml:id="w4">רגיל</w>
    </div></body></text></TEI>`;
    const [a, b, c, d] = parseFolioXml(xml).columns[0].lines[0].tokens;
    assert.equal(a.text, 'גָּח֜וֹן');
    assert.deepEqual(a.segments, [
      { text: 'גָּח֜' },
      { text: 'וֹ', rend: 'large' },
      { text: 'ן' },
    ]);
    assert.deepEqual(b.segments, [{ text: 'אֹ֖רֶ' }, { text: 'ן', rend: 'small' }]);
    assert.deepEqual(c.segments, [
      { text: 'מְ' },
      { text: 'נַ', rend: 'superscript' },
      { text: 'שֶּׁ֜ה' },
    ]);
    assert.equal(d.segments, undefined);
  });
});
