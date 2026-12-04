import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const siteUrl = 'https://camp-gear-lab.com/';
const articleUrl = /^https:\/\/camp-gear-lab\.com\/articles\/[a-z0-9-]+$/;
const dayMillis = 86400000;

function day(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const time = Date.parse(value + 'T00:00:00Z');
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value
    ? time : null;
}

/** Read only exact article totals. Early data is not a before/after comparison. */
export async function readEarlyGsc(api, targets, settlement, pacificToday) {
  const settled = day(settlement?.settledThrough);
  const today = day(pacificToday);
  const dailyProof = settlement?.source === 'final_daily_rows_required';
  if (!Array.isArray(targets) || targets.length > 3 ||
      new Set(targets.map(item => item?.url)).size !== targets.length ||
      (!dailyProof && settlement?.source !== 'GSC metadata') || settled === null || today === null ||
      settled >= today || (dailyProof && settled > today - 3 * dayMillis))
    throw new Error('early_gsc_scope_invalid');

  // Validate the entire request before making even the first provider call.
  for (const target of targets) {
    const start = day(target?.startDate), end = day(target?.endDate);
    if (!articleUrl.test(target?.url || '') || start === null || end === null ||
        end - start !== 6 * dayMillis || end > settled)
      throw new Error('early_gsc_window_invalid');
  }

  const observations = [];
  for (const {url, startDate, endDate} of targets) {
    const scope = {url, startDate, endDate};
    try {
      const {data} = await api.searchanalytics.query({siteUrl, requestBody: {
        startDate, endDate, type: 'web', dataState: 'final',
        dimensions: dailyProof ? ['date'] : [], aggregationType: 'auto', rowLimit: dailyProof ? 8 : 2,
        dimensionFilterGroups: [{filters: [
          {dimension: 'country', operator: 'equals', expression: 'jpn'},
          {dimension: 'page', operator: 'equals', expression: url},
        ]}],
      }}, {timeout: 12000, retry: false});
      const rows = data?.rows ?? [];
      if (!data || !Array.isArray(rows) || rows.length > (dailyProof ? 7 : 1) ||
          (data.responseAggregationType !== 'byPage' &&
           (rows.length || data.responseAggregationType !== undefined)))
        throw new Error('early_gsc_response_invalid');
      if (dailyProof) {
        const dates = rows.map(row => row?.keys?.length === 1 ? day(row.keys[0]) : null);
        if (new Set(dates).size !== dates.length ||
            dates.some(date => date === null || date < day(startDate) || date > day(endDate)))
          throw new Error('early_gsc_response_invalid');
        if (dates.length !== 7) {
          observations.push({...scope, status: 'coverage_unconfirmed'});
          continue;
        }
        if (!rows.every(metricsValid)) throw new Error('early_gsc_metrics_invalid');
        observations.push({...scope, status: 'observed', finalDates: dates.length,
          clicks: rows.reduce((sum, row) => sum + row.clicks, 0),
          impressions: rows.reduce((sum, row) => sum + row.impressions, 0)});
        continue;
      }
      if (!rows.length) {
        observations.push({...scope, status: 'no_row'});
        continue;
      }
      const {clicks, impressions} = rows[0];
      if (!metricsValid(rows[0])) throw new Error('early_gsc_metrics_invalid');
      observations.push({...scope, status: 'observed', clicks, impressions});
    } catch {
      observations.push({...scope, status: 'unavailable'});
    }
  }
  return observations;
}

function metricsValid({clicks, impressions}) {
  return [clicks, impressions].every(value => Number.isSafeInteger(value) && value >= 0) &&
    clicks <= impressions;
}

async function main() {
  try {
    const raw = fs.readFileSync(0, 'utf8');
    if (Buffer.byteLength(raw) > 8192) throw new Error('input');
    const {seoRepo, targets, settlement, pacificToday} = JSON.parse(raw);
    if (!path.isAbsolute(seoRepo)) throw new Error('input');
    const {google} = createRequire(path.join(seoRepo, 'package.json'))('googleapis');
    const credentials = JSON.parse(process.env.INDEXING_CREDENTIALS || process.env.GOOGLE_CREDENTIALS || '{}');
    if (!credentials.client_email || !credentials.private_key) throw new Error('credentials');
    const auth = new google.auth.GoogleAuth({
      credentials, scopes: ['https://www.googleapis.com/auth/webmasters.readonly'],
    });
    const api = google.webmasters({version: 'v3', auth});
    console.log(JSON.stringify(await readEarlyGsc(api, targets, settlement, pacificToday)));
  } catch {
    console.log(JSON.stringify({error: 'early_gsc_read_unavailable'}));
    process.exitCode = 1;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
