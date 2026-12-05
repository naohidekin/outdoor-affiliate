import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { bundleHash, productRow, execute, trackDatabaseMutationBoundary } from './publish.mjs';
import {ADVICE_SELECTOR,adviceEvidence,TEMPLATE_FILES} from './template-context.mjs';

function harness({ patched = true, count = 1, absent = false } = {}) {
  const adviceHtml='<aside aria-label="医師からのアドバイス"><h3>既存の注意</h3><p>既存の安全情報。</p><p>※一般的な医学情報で、個別の診療ではありません。</p></aside>';
  const observed=adviceEvidence(adviceHtml), files=Object.fromEntries(TEMPLATE_FILES.map(f=>[f,'a'.repeat(64)]));
  const ids = Array.from({length:count},(_,i)=>'p'+i);
  const baseArticle = {id:'article-024',slug:'firepit-beginner-guide',title:'旧記事',content:'旧本文',categoryId:'firepit',
    productIds:ids,status:'published',createdAt:'2026-01-01T00:00:00+09:00',publishedAt:'2026-02-01T00:00:00+09:00',
    updatedAt:'2026-09-01T00:00:00+09:00',excerpt:'旧要約',faqs:[],tags:[],generationMeta:{legacy:'keep'},author:'ギア男'};
  if(absent){baseArticle.id='article-42e59288744a55545f896d2d';baseArticle.slug='montbell-light-alpine-down-parka-1101606-guide';}
  const baseProducts=ids.map(id=>({id,name:'SOTO ST-310',brand:'SOTO',categoryId:'firepit',specs:{weight:'wrong'},
    imageUrl:'https://images.example/item.png',affiliateUrl:'https://item.rakuten.co.jp/a/b/',amazonUrl:'',
    updatedAt:'2026-09-01T00:00:00+09:00'}));
  const candidateProducts=structuredClone(baseProducts);
  if(patched) for(const p of candidateProducts){p.specs={weight:'350g'};p.updatedAt='2026-11-08T12:00:00+09:00';}
  const productPatches=baseProducts.flatMap((p,i)=>{
    const next=candidateProducts[i];const fields=Object.fromEntries(Object.keys(next).filter(k=>JSON.stringify(next[k])!==JSON.stringify(p[k])).map(k=>[k,next[k]]));
    return Object.keys(fields).length?[{id:p.id,baseHash:bundleHash(p),candidateHash:bundleHash(next),fields}]:[];
  });
  const binding={kind:'article_revision',baseArticle,baseHash:bundleHash(baseArticle),changeSummary:'根拠を整理',
    editorialCorrectionInstructions:'未確認医療主張を削除',verifiedAuthorFacts:[],targetProductIds:ids,productRemovalReasons:{},baseProducts,candidateProducts,productPatches};
  const b={article:{...structuredClone(baseArticle),title:'改訂記事',content:'## 改訂本文\n広告'},products:candidateProducts,
    images:candidateProducts.map(p=>({productId:p.id,url:p.imageUrl,verified:true,sha256:createHash('sha256').update('image').digest('hex'),size:5})),revisionContext:binding,
    inheritedPresentationContext:(absent
      ?{schemaVersion:1,kind:'no_inherited_medical_advice',slug:baseArticle.slug,selector:ADVICE_SELECTOR,
        matchCount:0,medicalAdviceMapStatus:'slug_absent_from_static_literal_map',
        medicalAdviceMapSha256:files['src/lib/medicalAdviceData.ts'],templateFiles:files,
        clinicalReverified:false,unchanged:true}
      :{schemaVersion:1,kind:'unchanged_medical_advice',slug:baseArticle.slug,html:adviceHtml,
        domSha256:observed.domSha256,renderedText:observed.text,templateFiles:files,clinicalReverified:false,unchanged:true})};
  const fieldMap={id:'id',slug:'slug',title:'title',content:'content',categoryId:'category_id',productIds:'product_ids',status:'status',createdAt:'created_at',publishedAt:'published_at',updatedAt:'updated_at',excerpt:'excerpt',faqs:'faqs',tags:'tags',generationMeta:'generation_meta'};
  const state={adviceHtml:absent?'':adviceHtml,files,article:Object.fromEntries(Object.entries(fieldMap).map(([l,r])=>[r,structuredClone(baseArticle[l])])),products:baseProducts.map(p=>({...productRow(p),xmin:'10'})),writes:[],readbacks:0};
  const db={findProductArticles:async()=>[],findArticles:async()=>[structuredClone(state.article)],getProducts:async ids=>structuredClone(state.products.filter(p=>ids.includes(p.id))),
    insertDraft:async()=>{throw Error('no draft write');},
    patchProductCAS:async(before,patch)=>{state.writes.push('product:'+before.id);Object.assign(state.products.find(p=>p.id===before.id),patch);return [structuredClone(state.products.find(p=>p.id===before.id))];},
    patchPublishedCAS:async(before,patch)=>{state.writes.push('article');Object.assign(state.article,patch);return [structuredClone(state.article)];}};
  const deps={db,currentTemplateHashes:async()=>state.files,lock:async fn=>fn(),now:()=> '2026-11-08T12:01:00+09:00',revalidate:async()=>{},
    imageDigest:async()=>({sha256:b.images[0].sha256,size:5,contentType:'image/png'}),
    publicGet:async()=>`<main><article data-review-content-sha256="${createHash('sha256').update(b.article.content).digest('hex')}"><h1>${b.article.title}</h1><div id="article-reading-content">`+candidateProducts.map(p=>`<img src="${p.imageUrl}"><a href="${p.affiliateUrl}">購入</a>`).join('')+state.adviceHtml+'</div></article></main>'};
  const input={action:'publish-revision',bundle:b,revision:bundleHash(b)};
  input.approval={revision:input.revision,approverId:'U',evidence:{requestId:'exact-owner'}};
  return {input,state,deps};
}

function routineHarness() {
 const h=harness({patched:false}),b=h.input.bundle,c=b.revisionContext;
 c.baseArticle.id=b.article.id=h.state.article.id='article-other-published';
 c.baseHash=bundleHash(c.baseArticle);
 c.verifiedAuthorFacts=[];
 c.analysisBinding={kind:'routine_existing_improvement_v1',period:'2026-11-27',rank:1,
  targetUrl:'https://camp-gear-lab.com/articles/'+c.baseArticle.slug,
  baseArticleHash:bundleHash(c.baseArticle),baseProductsHash:bundleHash(c.baseProducts),
  metricsReceipt:{sourceId:'analytics:'+'a'.repeat(64),collectedAt:'2026-11-28T08:00:00+09:00',
   currentPeriod:{startDate:'2026-10-28',endDate:'2026-11-24',dateBasis:'America/Los_Angeles'},
   ga4Period:{startDate:'2026-10-28',endDate:'2026-11-24',dateBasis:'Asia/Tokyo'},
   opportunityHash:'b'.repeat(64),candidateSetHash:'c'.repeat(64),protectedWinnerUrlsHash:'d'.repeat(64),
   gsc:{clicks:10,impressions:100,ctr:.1,position:8,metricScope:'page'},ga4:{sessions:10,engagedSessions:5,keyEvents:0},
   intentEvidence:{status:'unconnected',reason:'page_bound_private_query_classification_not_implemented',rawQueriesExposed:false,serpEvidence:'unconnected'}},
  sourceProof:{sourceId:'catalog-gather:'+'e'.repeat(64),receiptHash:'e'.repeat(64),checkedAt:'2026-11-28T08:10:00+09:00',
   productIds:[...c.baseArticle.productIds],checks:{facts:true,images:true,affiliate:true}},
  constraints:{allOriginalProductsKept:true,productChangesAllowed:false,newFactsAllowed:false,ownerExperienceAllowed:false,
   ctrIntentCheckRequired:true,causalGuarantee:false,winnerProtection:{topPosition:3,topClicks:3},maxGrowthCandidates:3,
   manualOwnerApprovalRequired:true,independentAstraReviewRequired:true}};
 h.input.revision=bundleHash(b);h.input.approval.revision=h.input.revision;
 return h;
}

function observedIntent(c) {
 const value={schemaVersion:1,status:'observed_sample',targetUrl:c.analysisBinding.targetUrl,
  period:structuredClone(c.analysisBinding.metricsReceipt.currentPeriod),signals:[{
   id:'page-intent:'+'f'.repeat(64),
   facets:{garments:[],brands:[],problems:[],seasons:[],intents:['selection'],gearTypes:[]},
   observedRowCount:2}],coverage:{observedRowCount:2,classifiedRowCount:2,signalsTruncated:false,inputTruncated:false},
  rawQueriesExposed:false,diagnosis:false,marketDemand:false,dominantQuery:false,causalGuarantee:false,
  serpEvidence:{status:'unconnected',reason:'serp_collection_not_implemented'}};
 // The signal id binds the controlled facets, not raw query text.
 value.signals[0].id='page-intent:'+bundleHash(value.signals[0].facets);
 value.projectionHash=bundleHash(value);
 return value;
}

test('routine analysis target can stage privately and still requires exact owner approval',async()=>{
 const h=routineHarness();
 assert.equal((await execute({...h.input,action:'stage-revision',approval:null},h.deps)).status,'private_revision');
 await assert.rejects(execute({...h.input,approval:null},h.deps),/owner approval/);
 assert.deepEqual(h.state.writes,[]);
 assert.equal((await execute(h.input,h.deps)).verified,true);
 assert.deepEqual(h.state.writes,['article']);
});

test('routine observation scope is strict while legacy receipts remain accepted',async()=>{
 const good=routineHarness();
 good.input.bundle.revisionContext.analysisBinding.metricsReceipt.observationScope={
  siteUrl:'https://camp-gear-lab.com/',country:'jpn',searchType:'web'};
 good.input.revision=bundleHash(good.input.bundle);good.input.approval.revision=good.input.revision;
 assert.equal((await execute({...good.input,action:'stage-revision',approval:null},good.deps)).status,'private_revision');
 for(const mutate of [s=>s.siteUrl='https://other.example/',s=>s.country='JPN',s=>s.searchType='image']) {
  const h=routineHarness(),metrics=h.input.bundle.revisionContext.analysisBinding.metricsReceipt;
  metrics.observationScope={siteUrl:'https://camp-gear-lab.com/',country:'jpn',searchType:'web'};
  mutate(metrics.observationScope);
  h.input.revision=bundleHash(h.input.bundle);h.input.approval.revision=h.input.revision;
  await assert.rejects(execute({...h.input,action:'stage-revision',approval:null},h.deps),/observation scope/);
  assert.deepEqual(h.state.writes,[]);
 }
});

test('routine observed page intent is accepted only with exact target period and projection',async()=>{
 const good=routineHarness(),c=good.input.bundle.revisionContext;
 c.analysisBinding.metricsReceipt.intentEvidence=observedIntent(c);
 good.input.revision=bundleHash(good.input.bundle);good.input.approval.revision=good.input.revision;
 assert.equal((await execute({...good.input,action:'stage-revision',approval:null},good.deps)).status,'private_revision');
 for(const mutate of [v=>v.targetUrl+='-other',v=>v.period.endDate='2026-11-23',
  v=>v.projectionHash='0'.repeat(64),v=>v.marketDemand=true]) {
  const h=routineHarness(),context=h.input.bundle.revisionContext;
  context.analysisBinding.metricsReceipt.intentEvidence=observedIntent(context);
  mutate(context.analysisBinding.metricsReceipt.intentEvidence);
  h.input.revision=bundleHash(h.input.bundle);h.input.approval.revision=h.input.revision;
  await assert.rejects(execute({...h.input,action:'stage-revision',approval:null},h.deps));
  assert.deepEqual(h.state.writes,[]);
 }
});

test('routine analysis cannot bypass source, baseline, winner, intent or immutable-product guards',async()=>{
 for(const mutate of [c=>delete c.analysisBinding,c=>c.analysisBinding.targetUrl+='?other',
  c=>c.analysisBinding.baseArticleHash='0'.repeat(64),c=>c.analysisBinding.baseProductsHash='0'.repeat(64),
  c=>c.analysisBinding.sourceProof.checks.affiliate=false,c=>c.analysisBinding.sourceProof.receiptHash='f'.repeat(64),
  c=>c.analysisBinding.metricsReceipt.gsc.position=2,c=>c.analysisBinding.metricsReceipt.intentEvidence.status='diagnosed',
  c=>c.analysisBinding.constraints.manualOwnerApprovalRequired=false,c=>c.analysisBinding.extra='unbound',
  c=>c.verifiedAuthorFacts=['invented'],c=>c.productPatches=[{}],c=>c.candidateProducts[0].name='other']) {
  const h=routineHarness();mutate(h.input.bundle.revisionContext);
  h.input.revision=bundleHash(h.input.bundle);h.input.approval.revision=h.input.revision;
  await assert.rejects(execute(h.input,h.deps));assert.deepEqual(h.state.writes,[]);
 }
});

test('revision private staging reads baselines but never mutates public rows',async()=>{
 const h=harness();const result=await execute({...h.input,action:'stage-revision',approval:null},h.deps);
 assert.equal(result.status,'private_revision');assert.deepEqual(h.state.writes,[]);
});
test('exact approval updates corrected shared products before article, preserves published identity and dates',async()=>{
 const h=harness();const before=structuredClone(h.state.article);const result=await execute(h.input,h.deps);
 assert.equal(result.verified,true);assert.deepEqual(h.state.writes,['product:p0','article']);
 for(const k of ['id','slug','status','created_at','published_at'])assert.deepEqual(h.state.article[k],before[k]);
 assert.equal(h.state.article.generation_meta.legacy,'keep');assert.equal(h.state.products[0].specs.weight,'350g');
 assert.equal(result.readback.fingerprint,h.input.revision);
});
test('missing/wrong approval and legacy action cannot publish revisions',async()=>{
 for(const mode of ['missing','wrong','legacy']){const h=harness();if(mode==='missing')h.input.approval=null;
 if(mode==='wrong')h.input.approval.revision='0'.repeat(64);if(mode==='legacy')h.input.action='publish';
 await assert.rejects(execute(h.input,h.deps));assert.deepEqual(h.state.writes,[]);}
});
test('stale any product or article baseline rejects before first write',async()=>{
 for(const mode of ['product','article']){const h=harness({count:2});if(mode==='product')h.state.products[1].description='drift';else h.state.article.content='remote drift';
 await assert.rejects(execute(h.input,h.deps));assert.deepEqual(h.state.writes,[]);}
});
test('nonallowlisted target, product identity/category, protected dates, or product substitutions fail',async()=>{
 for(const mutate of [b=>b.article.id='article-other',b=>b.products[0].categoryId='other',b=>b.article.publishedAt='2026-11-08T00:00:00+09:00',b=>b.products[0].name='unapproved']){
 const h=harness();mutate(h.input.bundle);h.input.revision=bundleHash(h.input.bundle);h.input.approval.revision=h.input.revision;
 await assert.rejects(execute(h.input,h.deps));assert.deepEqual(h.state.writes,[]);}
});
test('partial or unverified product mutation stops before article CAS',async()=>{
 for(const mode of ['unknown','readback','second-stale']){const h=harness({count:2});const patch=h.deps.db.patchProductCAS;
 h.deps.db.patchProductCAS=async(before,fields)=>{if(mode==='unknown')throw Error('unknown');if(mode==='second-stale'&&before.id==='p1')return [];
 const result=await patch(before,fields);if(mode==='readback')h.state.products[0].specs={weight:'drift'};return result;};
 await assert.rejects(execute(h.input,h.deps),/reconciliation/);assert.ok(!h.state.writes.includes('article'));}
});
test('article CAS miss, readback drift and stale public HTML never report success',async()=>{
 for(const mode of ['cas','db','html']){const h=harness({patched:false});const patch=h.deps.db.patchPublishedCAS;
 if(mode==='cas')h.deps.db.patchPublishedCAS=async()=>[];
 if(mode==='db')h.deps.db.patchPublishedCAS=async(...args)=>{const result=await patch(...args);h.state.article.title='drift';return result;};
 if(mode==='html')h.deps.publicGet=async()=>'<h1>stale</h1>';
 await assert.rejects(execute(h.input,h.deps),/reconciliation/);}
});
test('unchanged products are not patched; 13 legacy bound products accepted',async()=>{
 const h=harness({patched:false,count:13});const result=await execute(h.input,h.deps);
 assert.equal(result.verified,true);assert.deepEqual(h.state.writes,['article']);
});

test('production revision transport uses conditional PATCH with unchanged identity and original dates',async t=>{
 const {revisionDependencies}=await import('./revision-publisher.mjs');
 const calls=[];t.mock.method(globalThis,'fetch',async(url,options)=>{calls.push({url:new URL(url),options});return Response.json([]);});
 const deps=revisionDependencies({SUPABASE_URL:'https://db.example',SUPABASE_SERVICE_ROLE_KEY:'test-only'});
 await deps.db.patchProductCAS({id:'p0',xmin:'9798',updated_at:'2026-01-01T00:00:00Z',category_id:'tent'},{specs:{weight:'350g'},updated_at:'2026-11-08T12:00:00+09:00'});
 await deps.db.patchPublishedCAS({id:'article-024',xmin:'9855',slug:'firepit-beginner-guide',updated_at:'2026-01-01T00:00:00Z',created_at:'2026-01-01T00:00:00Z',published_at:'2026-02-01T00:00:00Z',generation_meta:null},{content:'approved',updated_at:'2026-11-08T12:01:00+09:00'});
 assert.equal(calls[0].options.method,'PATCH');assert.equal(calls[0].url.searchParams.get('updated_at'),'eq.2026-01-01T00:00:00Z');
 assert.equal(calls[0].url.searchParams.get('xmin'),'eq.9798');assert.equal(calls[1].url.searchParams.get('xmin'),'eq.9855');
 assert.equal(calls[1].url.searchParams.get('status'),'eq.published');assert.equal(calls[1].url.searchParams.has('generation_meta'),false);
 assert.deepEqual(Object.keys(JSON.parse(calls[1].options.body)).sort(),['content','updated_at']);
});

test('partial product write leaves durable guard marker and cannot auto-replay',async()=>{
 const fs=await import('node:fs'),os=await import('node:os'),path=await import('node:path');
 const {withPublicationLock}=await import('../seo/article-guard.mjs');
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'revision-cas-'));
 try {const h=harness();h.deps.lock=(fn,options)=>withPublicationLock(root,fn,options);
 let attempts=0;h.deps.db.patchProductCAS=async()=>{attempts++;throw Error('unknown');};
 await assert.rejects(execute(h.input,h.deps),/reconciliation/);
 assert.equal(fs.existsSync(path.join(root,'.publication.in-flight.json')),true);
 h.state.products=h.input.bundle.products.map(p=>({...productRow(p),xmin:'20'})); // Desired data never clears an unknown prior attempt.
 await assert.rejects(execute(h.input,h.deps),/in-flight/);assert.equal(attempts,1);
 }finally{fs.rmSync(root,{recursive:true,force:true});}
});

test('raw Python floats remain exactly bound in baseline and complete candidate fingerprints',async()=>{
 const {spawnSync}=await import('node:child_process');const h=harness();
 h.input.bundle.revisionContext.baseArticle.qualityScore=8;
 h.input.bundle.article.qualityScore=8;h.state.article.quality_score=8;
 const script=`import json,sys,hashlib
v=json.load(sys.stdin)
c=v['bundle']['revisionContext']
c['baseArticle']['qualityScore']=8.0
v['bundle']['article']['qualityScore']=8.0
f=lambda x:hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
c['baseHash']=f(c['baseArticle'])
v['revision']=f(v['bundle'])
v['approval']['revision']=v['revision']
print(json.dumps(v,ensure_ascii=False))`;
 const made=spawnSync('python3',['-c',script],{input:JSON.stringify(h.input),encoding:'utf8'});
 assert.equal(made.status,0);h.deps.rawRequest=made.stdout;const input=JSON.parse(made.stdout);
 assert.equal((await execute(input,h.deps)).verified,true);
});


test('revision production reads require fresh xmin and never compare it as article/product content',async t=>{
 const {revisionDependencies}=await import('./revision-publisher.mjs');const calls=[];
 t.mock.method(globalThis,'fetch',async(url)=>{calls.push(new URL(url));return Response.json([{id:'p0',xmin:'42'}]);});
 const deps=revisionDependencies({SUPABASE_URL:'https://db.example',SUPABASE_SERVICE_ROLE_KEY:'test-only'});
 await deps.db.getProducts(['p0']);await deps.db.findArticles('article-024','firepit-beginner-guide');
 await deps.db.findProductArticles(['p0']);
 assert.ok(calls.slice(0,2).every(u=>u.searchParams.get('select').split(',').includes('xmin')));
 for(const field of ['id','slug','status','category_id','product_ids','content','faqs'])
  assert.ok(calls[2].searchParams.get('select').split(',').includes(field));
 await assert.rejects(deps.db.patchProductCAS({id:'p0',updated_at:'same',category_id:'tent'},{}),/version/);
 assert.equal(calls.length,3);
});

test('same-timestamp concurrent product or article edit increments xmin and cannot be overwritten',async t=>{
 const {revisionDependencies}=await import('./revision-publisher.mjs');
 for(const kind of ['products','articles']){
  let stored={id:kind==='products'?'p0':'article-024',slug:'firepit-beginner-guide',category_id:'tent',
    status:'published',created_at:'2026-01-01T00:00:00Z',published_at:'2026-02-01T00:00:00Z',
    updated_at:'2026-09-01T00:00:00Z',xmin:'100',generation_meta:null,content:'original',specs:{weight:'original'}};
  let writes=0;
  const stub=t.mock.method(globalThis,'fetch',async(url,options)=>{
   const u=new URL(url);
   if(options.method!=='PATCH')return Response.json([structuredClone(stored)]);
   // A different writer edits the row after our GET without advancing updated_at.
   stored.xmin='101';if(kind==='products')stored.specs={weight:'concurrent'};else stored.content='concurrent';
   if(u.searchParams.has('xmin') && u.searchParams.get('xmin')!=='eq.'+stored.xmin)return Response.json([]);
   writes++;Object.assign(stored,JSON.parse(options.body));return Response.json([stored]);
  });
  const deps=revisionDependencies({SUPABASE_URL:'https://db.example',SUPABASE_SERVICE_ROLE_KEY:'test-only'});
  const before=(await(kind==='products'?deps.db.getProducts(['p0']):deps.db.findArticles('article-024','firepit-beginner-guide')))[0];
  const result=await(kind==='products'?deps.db.patchProductCAS(before,{specs:{weight:'approved'}}):deps.db.patchPublishedCAS(before,{content:'approved'}));
  assert.deepEqual(result,[]);assert.equal(writes,0);assert.equal(stored.updated_at,before.updated_at);
  assert.equal(kind==='products'?stored.specs.weight:stored.content,'concurrent');stub.mock.restore();
 }
});


function yahooHarness(next) {
 const h=harness({patched:false}),c=h.input.bundle.revisionContext;
 c.baseProducts[0].yahooUrl='https://shopping.yahoo.co.jp/search?p=legacy';
 c.candidateProducts[0].yahooUrl=next;c.candidateProducts[0].updatedAt='2026-11-08T12:00:00+09:00';
 c.changeSummary+='。商品同一性未確認のYahoo検索リンクを非表示';
 const old=c.baseProducts[0],candidate=c.candidateProducts[0];
 c.productPatches=[{id:old.id,baseHash:bundleHash(old),candidateHash:bundleHash(candidate),fields:{yahooUrl:next,updatedAt:candidate.updatedAt}}];
 h.state.products=c.baseProducts.map(p=>({...productRow(p),xmin:'10'}));h.input.revision=bundleHash(h.input.bundle);h.input.approval.revision=h.input.revision;
 return h;
}
test('approved Yahoo route removal only clears that optional field via bound product CAS',async()=>{
 const h=yahooHarness('');assert.equal((await execute(h.input,h.deps)).verified,true);
 assert.equal(h.state.products[0].yahoo_url,'');assert.deepEqual(h.state.writes,['product:p0','article']);
});
test('changed nonempty Yahoo route or null is rejected before any write',async()=>{
 for(const next of ['https://store.shopping.yahoo.co.jp/shop/item.html',null]){
 const h=yahooHarness(next);await assert.rejects(execute(h.input,h.deps),/Yahoo|product field/);assert.deepEqual(h.state.writes,[]);}
});


test('missing inherited context, changed template bytes or public advice blocks before any write',async()=>{
 for(const mode of ['missing','template','dom']){
  const h=harness();
  if(mode==='missing'){delete h.input.bundle.inheritedPresentationContext;h.input.revision=bundleHash(h.input.bundle);h.input.approval.revision=h.input.revision;}
  if(mode==='template')h.state.files={...h.state.files,[TEMPLATE_FILES[1]]:'b'.repeat(64)};
  if(mode==='dom')h.state.adviceHtml=h.state.adviceHtml.replace('既存の安全情報','changed public advice');
  await assert.rejects(execute(h.input,h.deps),/inherited/);assert.deepEqual(h.state.writes,[]);
 }
});
test('typed absence is map-grounded, keeps medical display strict and returns no fake DOM hash',async()=>{
 const h=harness({absent:true});const result=await execute(h.input,h.deps);
 assert.equal(result.verified,true);assert.equal(result.readback.inheritedAdviceApplicability,'not_applicable');
 assert.equal('inheritedAdviceDomSha256' in result.readback,false);
 const unexpected=harness({absent:true});unexpected.state.adviceHtml=unexpected.state.adviceHtml
   +'<aside aria-label="医師からのアドバイス"><p>unexpected</p></aside>';
 await assert.rejects(execute(unexpected.input,unexpected.deps),/inherited|reconciliation/);
 assert.deepEqual(unexpected.state.writes,[]);
 const forged=harness();forged.input.bundle.inheritedPresentationContext=harness({absent:true}).input.bundle.inheritedPresentationContext;
 forged.input.bundle.inheritedPresentationContext.slug=forged.input.bundle.article.slug;
 forged.input.revision=bundleHash(forged.input.bundle);forged.input.approval.revision=forged.input.revision;
 await assert.rejects(execute(forged.input,forged.deps),/applicability/);assert.deepEqual(forged.state.writes,[]);
});
test('inherited context drift during product writes blocks article CAS and requires reconciliation',async()=>{
 const h=harness();const patch=h.deps.db.patchProductCAS;
 h.deps.db.patchProductCAS=async(...args)=>{const result=await patch(...args);h.state.adviceHtml=h.state.adviceHtml.replace('既存の安全情報','changed public advice');return result;};
 await assert.rejects(execute(h.input,h.deps),/reconciliation/);assert.deepEqual(h.state.writes,['product:p0']);
});

test('revision accepts exact desired rows without patch, refuses any third field or timestamp before writes',async()=>{
 for(const mode of ['desired','field','timestamp']){
  const h=harness({count:2});h.state.products=h.input.bundle.products.map(p=>({...productRow(p),xmin:'20'}));
  if(mode==='field')h.state.products[1].description='third state';
  if(mode==='timestamp')h.state.products[1].updated_at='2026-11-08T12:00:01+09:00';
  if(mode==='desired'){
   assert.equal((await execute(h.input,h.deps)).verified,true);assert.deepEqual(h.state.writes,['article']);
  }else{await assert.rejects(execute(h.input,h.deps));assert.deepEqual(h.state.writes,[]);}
 }
});

test('revision fresh pre-CAS read skips candidate installed since initial baseline check',async()=>{
 const h=harness(),get=h.deps.db.getProducts;let reads=0;
 h.deps.db.getProducts=async ids=>{if(++reads===2)h.state.products=h.input.bundle.products.map(p=>({...productRow(p),xmin:'20'}));return get(ids);};
 assert.equal((await execute(h.input,h.deps)).verified,true);assert.deepEqual(h.state.writes,['article']);
});

test('revision mixed rows patch only baseline; fresh third state blocks before product or article mutation',async()=>{
 for(const mode of ['mixed','third']){
  const h=harness({count:2});
  if(mode==='mixed')h.state.products[1]={...productRow(h.input.bundle.products[1]),xmin:'20'};
  else{const get=h.deps.db.getProducts;let reads=0;h.deps.db.getProducts=async ids=>{if(++reads===2)h.state.products[0].updated_at='2026-11-08T12:00:01+09:00';return get(ids);};}
  if(mode==='mixed'){
   assert.equal((await execute(h.input,h.deps)).verified,true);assert.deepEqual(h.state.writes,['product:p0','article']);
  }else{await assert.rejects(execute(h.input,h.deps),/reconcil/);assert.deepEqual(h.state.writes,[]);}
 }
});

test('bounded public reconciliation retries only reads and requires exact content',async()=>{
 const {verifyRevisionPublicReadback}=await import('./revision-publisher.mjs');
 const h=harness();const good=await h.deps.publicGet();let reads=0;
 h.deps.publicReadbackDelays=[0,0,0];h.deps.publicGet=async()=>++reads===1?'stale':good;
 await verifyRevisionPublicReadback(h.input,h.deps,'https://camp-gear-lab.com/articles/firepit-beginner-guide');
 assert.equal(reads,2);assert.deepEqual(h.state.writes,[]);
 reads=0;h.deps.publicGet=async()=>{reads++;return 'stale'};
 await assert.rejects(verifyRevisionPublicReadback(h.input,h.deps,'https://camp-gear-lab.com/articles/firepit-beginner-guide'),/HTML mismatch/);
 assert.equal(reads,3);assert.deepEqual(h.state.writes,[]);
});
test('publication unknown retains failing phase without exposing raw errors',async()=>{
 const h=harness();h.deps.revalidate=async()=>{throw Error('secret transport body')};
 await assert.rejects(execute(h.input,h.deps),error=>{
  assert.deepEqual(error.diagnostic,{phase:'cache_revalidation'});
  assert.ok(!error.message.includes('secret'));return true;
 });
});

function isukaHarness() {
 const h=harness({patched:false});
 const b=h.input.bundle,c=b.revisionContext;
 const cover={url:'https://db.example/storage/v1/object/public/editorial-social-cards/aa/'+'a'.repeat(64)+'.png',sha256:'a'.repeat(64),size:12,contentType:'image/png',verified:true,role:'eyecatch'};
 const specText='イスカ エアドライト670 タン（151614）の最大長は肩幅80cm・全長213cm、収納サイズはφ20×34cm、羽毛量は670gです。';
 const bodyPhoto={url:'https://hbb.afl.rakuten.co.jp/hgb/1e234e61.1b3d0d92.1e234e62.a786b838/?me_id=1196403&item_id=17515346&pc=https%3A%2F%2Fthumbnail.image.rakuten.co.jp%2F%400_mall%2Fnaturum%2Fcabinet%2Fgoods%2F030614%2F39_1.jpg%3F_ex%3D240x240&s=240x240&t=pict',sha256:'b'.repeat(64),size:21,contentType:'image/jpeg',verified:true,role:'product'};
 const product={...c.baseProducts[0],id:'sb-isuka-151614',name:'イスカ エアドライト670 タン（151614）',brand:'イスカ',
  categoryId:'sleeping-bag',specs:{model:'151614',カラー:'タン',最大長:'80×213cm',収納サイズ:'φ20×34cm',羽毛量:'670g'},imageUrl:bodyPhoto.url,
  affiliateUrl:'https://hb.afl.rakuten.co.jp/ichiba/camp-fixture/?pc=https%3A%2F%2Fitem.rakuten.co.jp%2Fnaturum%2F3061439%2F',
  amazonUrl:'https://www.amazon.co.jp/dp/B08HXHNL96/?tag=camp-fixture-22',price:0,description:'',rating:0,createdAt:c.baseProducts[0].updatedAt};
 const id='e9755060-ccc7-43fe-8b60-c2563ce083da',slug='winter-sleeping-bag-ranking';
 Object.assign(c.baseArticle,{id,slug,categoryId:'sleeping-bag',productIds:[],eyecatch:'https://images.example/old-cover.png'});
 Object.assign(h.state.article,{id,slug,category_id:'sleeping-bag',product_ids:[],eyecatch:c.baseArticle.eyecatch,xmin:'12'});
 Object.assign(c,{isukaUpdate:{cover,bodyPhoto},baseProducts:[],candidateProducts:[product],targetProductIds:[product.id]});
 Object.assign(b.article,{id,slug,categoryId:'sleeping-bag',eyecatch:cover.url,productIds:[product.id],
  content:`${specText}\n\n![イスカの製品写真](${bodyPhoto.url})\n\n写真提供：楽天市場の掲載商品ページ\n\n[楽天市場で確認する](${product.affiliateUrl}) / [Amazonで確認する](${product.amazonUrl})\n\n{{product:sb-isuka-151614}}`});
 b.inheritedPresentationContext.slug=slug;
 b.products=c.candidateProducts;
 b.images=[{...cover},{...bodyPhoto,productId:product.id}];
 h.state.products=[];
 const seal=()=>{
  c.baseHash=bundleHash(c.baseArticle);
  h.input.approval.revision=h.input.revision=bundleHash(b);
 };
 seal();
 h.state.events=[];
 h.deps.isukaRoutes={storageOrigin:'https://db.example',rakutenAffiliateId:'camp-fixture',amazonPartnerTag:'camp-fixture-22'};
 h.deps.lock=async(fn,opts)=>{h.state.events.push(opts.readOnly?'read-lock':'write-lock');return fn();};
 h.deps.db.getProducts=async ids=>{assert.deepEqual(ids,[product.id]);return structuredClone(h.state.products);};
 h.deps.db.patchProductCAS=async(before,insert)=>{
  assert.equal(before,null);
  h.state.events.push('insert');
  if(!h.state.products.length)h.state.products.push({...structuredClone(insert),xmin:'13'});
 };
 const patchArticle=h.deps.db.patchPublishedCAS;
 h.deps.db.patchPublishedCAS=async(before,patch)=>{
  h.state.events.push('article');
  assert.equal(before.xmin,'12');
  assert.equal(patch.eyecatch,cover.url);
  return patchArticle(before,patch);
 };
 h.deps.imageDigest=async url=>{
  const proof=[cover,bodyPhoto].find(p=>p.url===url);
  assert.ok(proof);
  h.state.events.push(proof.role);
  return {sha256:proof.sha256,size:proof.size,contentType:proof.contentType};
 };
 h.deps.revalidate=async(slug,category)=>{
  assert.equal(slug,'winter-sleeping-bag-ranking');
  assert.equal(category,'sleeping-bag');
  h.state.events.push('cache');
 };
 const photoHtml=`<p>${specText}</p><p><img src="${bodyPhoto.url}" alt="イスカの製品写真"></p><p>写真提供：楽天市場の掲載商品ページ</p><p><a href="${product.affiliateUrl}">楽天</a> / <a href="${product.amazonUrl}">Amazon</a></p><div><a href="${product.affiliateUrl}">商品カード</a></div>`;
 h.deps.publicGet=async()=>`<main><article data-review-content-sha256="${createHash('sha256').update(b.article.content).digest('hex')}"><h1>${b.article.title}</h1><img src="${cover.url}"><div id="article-reading-content">${photoHtml}${h.state.adviceHtml}</div></article></main>`;
 return {...h,b,c,cover,bodyPhoto,product,seal};
}

test('ISUKA stage accepts absent and exact catalog rows with reads only',async()=>{
 for(const exists of [false,true]){
  const h=isukaHarness();
  if(exists)h.state.products.push({...productRow(h.product),xmin:'13'});
  const result=await execute({...h.input,action:'stage-revision'},h.deps);
  assert.equal(result.status,'private_revision');
  assert.deepEqual(h.state.events,['read-lock','eyecatch','product']);
  assert.equal(h.state.products.length,Number(exists));
 }
});

test('ISUKA pre-approval staging rejects drift in the public advice or approved image bytes',async()=>{
 const advice=isukaHarness();
 advice.deps.publicGet=async()=>'<main></main>';
 await assert.rejects(execute({...advice.input,action:'stage-revision'},advice.deps),/inherited_template_context_changed_or_unavailable/);
 assert.deepEqual(advice.state.events,['read-lock']);
 const image=isukaHarness();
 image.deps.imageDigest=async()=>({sha256:'f'.repeat(64),size:image.cover.size,contentType:'image/png'});
 await assert.rejects(execute({...image.input,action:'stage-revision'},image.deps),/image bytes mismatch/);
 assert.deepEqual(image.state.events,['read-lock']);
});

test('ISUKA stage refuses catalog conflicts',async()=>{
 const h=isukaHarness();
 h.state.products.push({...productRow(h.product),description:'different',xmin:'13'});
 await assert.rejects(execute({...h.input,action:'stage-revision'},h.deps),/ISUKA product row differs/);
 assert.deepEqual(h.state.events,['read-lock']);
});

test('ISUKA publication inserts only if absent and applies the approved cover by article CAS',async()=>{
 for(const exists of [false,true]){
  const h=isukaHarness();
  if(exists)h.state.products.push({...productRow(h.product),xmin:'13'});
  assert.equal((await execute(h.input,h.deps)).verified,true);
  assert.deepEqual(h.state.events,['write-lock','eyecatch','product',...(exists?[]:['insert']),'article','cache','eyecatch','product']);
  assert.deepEqual(h.state.products,[{...productRow(h.product),xmin:'13'}]);
  assert.equal(h.state.article.eyecatch,h.cover.url);
 }
});

test('ISUKA rejects unbound identities, image proofs and inline markup before DB reads',async()=>{
 for(const mutate of [
  h=>{h.b.article.slug=h.c.baseArticle.slug=h.b.inheritedPresentationContext.slug='firepit-beginner-guide';h.b.article.id=h.c.baseArticle.id='article-024';},
  h=>{h.c.baseArticle.productIds=['sb-isuka-151614'];},
  h=>{h.c.baseProducts=[h.product];},
  h=>{h.c.productPatches=[{id:h.product.id}];},
  h=>{h.product.name+=' alternate';},
  h=>{h.product.specs.model='151615';},
  h=>{h.product.specs.羽毛量='860g';},
  h=>{h.product.categoryId='tent';},
  h=>{h.product.affiliateUrl+='&pc=https%3A%2F%2Fitem.rakuten.co.jp%2Fother%2F1%2F';},
  h=>{h.product.affiliateUrl=h.product.affiliateUrl.replace('camp-fixture','other');},
  h=>{h.product.affiliateUrl=h.product.affiliateUrl.replace('3061439','3061440');},
  h=>{h.product.amazonUrl=h.product.amazonUrl.replace('camp-fixture','other');},
  h=>{h.product.amazonUrl=h.product.amazonUrl.replace('/?tag=','?tag=');},
  h=>{h.product.yahooUrl='https://store.shopping.yahoo.co.jp/other/item.html';},
  h=>{h.b.article.eyecatch=h.bodyPhoto.url;},
  h=>{h.b.images[0].contentType='image/webp';},
  h=>{h.cover.url=h.b.article.eyecatch=h.b.images[0].url=h.cover.url.replace('/aa/','/bb/');},
  h=>{h.b.images[1].productId='different';},
  h=>{h.bodyPhoto.verified=false;},
  h=>{h.b.article.content=h.b.article.content.replace(h.bodyPhoto.url,h.bodyPhoto.url+'?_ex=800x800');},
  h=>{h.b.article.content='~~~\n'+h.b.article.content+'\n~~~';},
  h=>{h.b.article.content=h.b.article.content.replace('写真提供：楽天市場の掲載商品ページ','出典なし');},
  h=>{h.b.article.content=h.b.article.content.replace('羽毛量は670g','羽毛量は860g');},
  h=>{h.b.article.content=h.b.article.content.replace(h.product.affiliateUrl,h.product.amazonUrl);},
  h=>{h.b.article.content+='\n\n[別の商品](https://www.amazon.co.jp./dp/B000000001)';},
 ]){
  const h=isukaHarness();mutate(h);h.seal();
  h.deps.db.findArticles=async()=>assert.fail('invalid scope reached DB');
  await assert.rejects(execute({...h.input,action:'stage-revision'},h.deps),/ISUKA/);
  assert.deepEqual(h.state.events,[]);
 }
});

test('ISUKA requires exact approval and matches fetched image types before mutation',async()=>{
 const unapproved=isukaHarness();
 unapproved.input.approval.revision='old';
 await assert.rejects(execute(unapproved.input,unapproved.deps),/exact revision owner approval/);
 assert.deepEqual(unapproved.state.events,[]);
 const h=isukaHarness(),digest=h.deps.imageDigest;
 h.deps.imageDigest=async url=>({...await digest(url),contentType:'image/webp'});
 await assert.rejects(execute(h.input,h.deps),/image.*mismatch/);
 assert.deepEqual(h.state.events,['write-lock','eyecatch']);
 assert.equal(h.state.products.length,0);
});

test('ISUKA uncertain inserts and article CAS conflicts after insert are reconciliation cases',async()=>{
 for(const loseInsertResponse of [false,true]){
  const h=isukaHarness();
  const insert=h.deps.db.patchProductCAS;
  if(loseInsertResponse)h.deps.db.patchProductCAS=async(...args)=>{await insert(...args);throw Error('lost DB response');};
  else h.deps.db.patchPublishedCAS=async()=>[];
  const boundary=trackDatabaseMutationBoundary(h.deps);
  await assert.rejects(execute(h.input,h.deps),/requires reconciliation/);
  assert.equal(boundary.failureCode(),'publication_result_unknown');
  assert.equal(h.state.products.length,1);
  assert.equal(h.state.article.eyecatch,h.c.baseArticle.eyecatch);
  assert.ok(!h.state.events.includes('cache'));
 }
});

test('ISUKA public readback requires the original paired product photo in the reading body',async()=>{
 const h=isukaHarness(),get=h.deps.publicGet;
 h.deps.publicGet=async()=> (await get()).replace(
  `<img src="${h.bodyPhoto.url}" alt="イスカの製品写真">`,'').replace('</article>',`<img src="${h.bodyPhoto.url}"></article>`);
 await assert.rejects(execute(h.input,h.deps),error=>error.diagnostic?.phase==='public_readback');
});

test('ISUKA transport requests insert-on-absence without merging a conflicting row',async t=>{
 const {revisionDependencies}=await import('./revision-publisher.mjs');
 const h=isukaHarness(), calls=[];
 t.mock.method(globalThis,'fetch',async(url,options)=>{
  calls.push({url:new URL(url),options});
  return new Response(null,{status:201});
 });
 const deps=revisionDependencies({SUPABASE_URL:'https://db.example',SUPABASE_SERVICE_ROLE_KEY:'test-only',
  RAKUTEN_AFFILIATE_ID:'camp-fixture',AMAZON_PARTNER_TAG:'camp-fixture-22'});
 const approved=productRow(h.product);
 assert.throws(()=>deps.db.patchProductCAS(null,{...approved,id:'different'}),/ISUKA insert identity/);
 await deps.db.patchProductCAS(null,approved);
 assert.equal(calls.length,1);
 const [{url,options}]=calls;
 assert.equal(url.pathname,'/rest/v1/products');
 assert.equal(url.searchParams.get('on_conflict'),'id');
 assert.equal(options.method,'POST');
 assert.match(options.headers.Prefer,/(?:^|,)resolution=ignore-duplicates(?:,|$)/);
 assert.deepEqual(JSON.parse(options.body),approved);
});

test('ISUKA reads back a racing insert and requires the complete approved row before article CAS',async()=>{
 for(const matching of [true,false]){
  const h=isukaHarness(), insert=h.deps.db.patchProductCAS;
  h.deps.db.patchProductCAS=async(before,row)=>{
   h.state.products.push({...row,description:matching?row.description:'concurrent revision',xmin:'14'});
   return insert(before,row);
  };
  if(matching)assert.equal((await execute(h.input,h.deps)).verified,true);
  else{
   await assert.rejects(execute(h.input,h.deps),error=>error.diagnostic?.phase==='product_updates');
   assert.equal(h.state.products[0].description,'concurrent revision');
   assert.equal(h.state.article.eyecatch,h.c.baseArticle.eyecatch);
   assert.ok(!h.state.events.includes('article'));
  }
 }
});

test('ISUKA checks the persisted cover after article CAS, before cache invalidation',async()=>{
 const h=isukaHarness(), patch=h.deps.db.patchPublishedCAS;
 h.deps.db.patchPublishedCAS=async(...args)=>{
  const result=await patch(...args);
  h.state.article.eyecatch=h.c.baseArticle.eyecatch;
  return result;
 };
 await assert.rejects(execute(h.input,h.deps),error=>error.diagnostic?.phase==='article_readback');
 assert.ok(!h.state.events.includes('cache'));
});
