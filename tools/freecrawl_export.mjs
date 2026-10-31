#!/usr/bin/env node
// FreeCrawl projesinden (.seoproject) seotools'un analiz katmanı için veri çıkarır.
//
// Kullanım:
//   node tools/freecrawl_export.mjs <freecrawl-dizini> <proje.seoproject> <çıktı-dizini>
//
// Üretilen dosyalar:
//   fc_issues.json  FreeCrawl'ın 200+ kontrolünden boş olmayanlar, etkilenen URL listesiyle
//   heads.jsonl     Her HTML sayfası için <meta>, <link> etiketleri ve JSON-LD blokları
//                   (gövdeler zstd + sözlükle sıkıştırılmış saklandığı için Node tarafında açılır)
import { mkdirSync, writeFileSync, createWriteStream } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [fcDir, projectPath, outDir] = process.argv.slice(2);
if (!fcDir || !projectPath || !outDir) {
  console.error('Kullanım: freecrawl_export.mjs <freecrawl-dizini> <proje.seoproject> <çıktı-dizini>');
  process.exit(2);
}

const imp = (p) => import(pathToFileURL(resolve(fcDir, p)).href);
const { ProjectDb } = await imp('packages/db/dist/index.js');
const { ISSUE_GROUPS, ISSUE_SEVERITY } = await imp('packages/shared-types/dist/index.js');

// Türkçe etiketler masaüstü uygulamasının çeviri dosyasından gelir (TS dosyası;
// Node 22.18+ tip ayıklamayı varsayılan yapar). Bulunamazsa İngilizce kalır.
let TR = {};
try {
  ({ TR_LABELS: TR } = await imp('apps/desktop/src/renderer/src/i18n/labels/tr.ts'));
} catch (e) {
  console.error(`Uyarı: Türkçe etiketler yüklenemedi, İngilizce kullanılacak (Node 22.18+ gerekli): ${e?.code ?? e?.message}`);
  TR = {};
}

mkdirSync(outDir, { recursive: true });
const db = new ProjectDb(resolve(projectPath), { readOnly: true });

// 1) Sorun kontrolleri
const issues = [];
for (const group of ISSUE_GROUPS) {
  for (const item of group.items) {
    const urls = [];
    try {
      for (const row of db.iterateUrlsByCategory(item.category)) urls.push(row.url);
    } catch (err) {
      // Bazı kategoriler sadece masaüstünde hesaplanan tablolara dayanır; atla.
      continue;
    }
    if (urls.length === 0) continue;
    issues.push({
      category: item.category,
      key: item.key,
      label: item.label,
      label_tr: TR[item.label] ?? null,
      group: group.label,
      group_tr: TR[group.label] ?? null,
      severity: ISSUE_SEVERITY[item.category] ?? 'info',
      count: urls.length,
      urls,
    });
  }
}
writeFileSync(join(outDir, 'fc_issues.json'), JSON.stringify(issues, null, 1));

// 2) <head> verisi ve JSON-LD
const META_RE = /<meta\b[^>]*>/gi;
const LINK_RE = /<link\b[^>]*>/gi;
const LDJSON_RE = /<script\b[^>]*type\s*=\s*["']?application\/ld\+json["']?[^>]*>([\s\S]*?)<\/script>/gi;
const TIME_RE = /<time\b[^>]*datetime\s*=\s*["']([^"']+)["'][^>]*>/gi;

const out = createWriteStream(join(outDir, 'heads.jsonl'));
let n = 0;
for (const { url, body } of db.iterateStoredBodies()) {
  if (!body) continue;
  const headEnd = body.search(/<\/head>/i);
  const head = headEnd > 0 ? body.slice(0, headEnd) : body.slice(0, 200_000);
  const rec = {
    url,
    metas: head.match(META_RE) ?? [],
    links: (head.match(LINK_RE) ?? []).filter((l) => /rel\s*=\s*["']?(amphtml|alternate|canonical|next|prev|author|preload)/i.test(l)),
    jsonld: [...body.matchAll(LDJSON_RE)].map((m) => m[1].trim()).filter(Boolean),
    times: [...body.matchAll(TIME_RE)].slice(0, 5).map((m) => m[1]),
  };
  if (!out.write(JSON.stringify(rec) + '\n')) await new Promise((r) => out.once('drain', r));
  n++;
}
await new Promise((r) => out.end(r));
db.close();
console.log(JSON.stringify({ issues: issues.length, heads: n }));
