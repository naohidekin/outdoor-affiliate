import assert from 'node:assert/strict';
import test from 'node:test';
import {readEarlyGsc} from './early-gsc-query.mjs';

const url = 'https://camp-gear-lab.com/articles/down';
const window = {url, startDate: '2026-12-03', endDate: '2026-12-09'};
const settlement = {source: 'GSC metadata', settledThrough: '2026-12-09'};
const today = '2026-12-13';

test('reads one finalized exact URL and preserves missing data', async () => {
  const calls = [];
  const api = {searchanalytics: {query: async (...args) => {
    calls.push(args);
    return {data: {responseAggregationType: 'byPage'}};
  }}};
  assert.deepEqual(await readEarlyGsc(api, [window], settlement, today),
    [{...window, status: 'no_row'}]);
  assert.equal(calls.length, 1);
  const [request, options] = calls[0];
  assert.equal(request.requestBody.dataState, 'final');
  assert.equal(options.retry, false);
  assert.deepEqual(request.requestBody.dimensionFilterGroups[0].filters, [
    {dimension: 'country', operator: 'equals', expression: 'jpn'},
    {dimension: 'page', operator: 'equals', expression: url}]);
});

test('rejects invalid scope, unsettled or guessed dates before any API call', async () => {
  const api = {searchanalytics: {query: async () => assert.fail('unexpected request')}};
  await assert.rejects(readEarlyGsc(api, [window], {...settlement, source: 'estimated'}, today));
  await assert.rejects(readEarlyGsc(api, [window], {...settlement, settledThrough: '2026-12-08'}, today));
  await assert.rejects(readEarlyGsc(api, [window, {...window, url: 'https://other.example/articles/down'}], settlement, today));
  await assert.rejects(readEarlyGsc(api, Array(4).fill(window), settlement, today));
});

test('distinguishes measured zero, valid counts and invalid provider output', async () => {
  const read = async (rows, responseAggregationType = 'byPage') =>
    (await readEarlyGsc({searchanalytics: {
      query: async () => ({data: {responseAggregationType, rows}}),
    }}, [window], settlement, today))[0];
  assert.deepEqual(await read([{clicks: 0, impressions: 0}]),
    {...window, status: 'observed', clicks: 0, impressions: 0});
  assert.deepEqual(await read([{clicks: 2, impressions: 5}]),
    {...window, status: 'observed', clicks: 2, impressions: 5});
  assert.deepEqual(await read([{clicks: 5, impressions: 2}]), {...window, status: 'unavailable'});
  assert.deepEqual(await read([], 'byProperty'), {...window, status: 'unavailable'});
});

test('fallback requires seven unique finalized dates and never imputes a missing date', async () => {
  const rows = Array.from({length: 7}, (_, i) =>
    ({keys: ['2026-12-0' + (i + 3)], clicks: i ? 1 : 0, impressions: 2}));
  const fallback = {...settlement, source: 'final_daily_rows_required'};
  const run = data => readEarlyGsc({searchanalytics: {query: async ({requestBody}) => {
    assert.deepEqual(requestBody.dimensions, ['date']);
    assert.equal(requestBody.aggregationType, 'auto');
    return {data: {responseAggregationType: 'byPage', rows: data}};
  }}}, [window], fallback, today);
  assert.deepEqual(await run(rows), [{...window, status: 'observed', finalDates: 7,
    clicks: 6, impressions: 14}]);
  assert.deepEqual(await run(rows.slice(0, 6)), [{...window, status: 'coverage_unconfirmed'}]);
  assert.deepEqual(await run([...rows.slice(0, 6), rows[0]]), [{...window, status: 'unavailable'}]);
});
