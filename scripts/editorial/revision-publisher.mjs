/** Targeted, revision-bound updates. Importing never performs network or writes. */
import { articleFields, productFields, normalizeTimestamps, selectedRow, equal, requireValue as check,
  bundleHash, productRow, secureImageDigest, verifyApprovedImages, verifyPublicHTML, sha, timestamp, productionDependencies } from './publish.mjs';
import { withPublicationLock, seoRoot } from '../seo/article-guard.mjs';
import { detectMedicalRisks } from '../../src/lib/medical-review-gate.mjs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import htmlParser from 'next/dist/compiled/node-html-parser/index.js';
import { unified } from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import {templateHashes,validatePresentation,assertTemplateFiles,assertPublicAdvice,medicalAdviceKind} from './template-context.mjs';
const REPO=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');

const WINTER_BAG_TARGET='e9755060-ccc7-43fe-8b60-c2563ce083da';
const WINTER_BAG_PRODUCTS=['sb-nanga-002','sb-nanga-003'];
const ISUKA_ID='sb-isuka-151614';
const ISUKA_NAME='イスカ エアドライト670 タン（151614）';
const ISUKA_SPECS={model:'151614',カラー:'タン',最大長:'80×213cm',収納サイズ:'φ20×34cm',羽毛量:'670g'};
const ISUKA_PHOTO='https://hbb.afl.rakuten.co.jp/hgb/1e234e61.1b3d0d92.1e234e62.a786b838/?me_id=1196403&item_id=17515346&pc=https%3A%2F%2Fthumbnail.image.rakuten.co.jp%2F%400_mall%2Fnaturum%2Fcabinet%2Fgoods%2F030614%2F39_1.jpg%3F_ex%3D240x240&s=240x240&t=pict';
const ISUKA_RAKUTEN_ITEM='https://item.rakuten.co.jp/naturum/3061439/';
const ISUKA_CAPTION='写真提供：楽天市場の掲載商品ページ';
const ISUKA_SPEC_TEXT=ISUKA_NAME+'の最大長は肩幅80cm・全長213cm、収納サイズはφ20×34cm、羽毛量は670gです。';
const TARGETS = { 'article-024':'firepit-beginner-guide', 'article-005':'single-burner-ranking', 'article-002':'landlock-vs-landnest-shelter',
  '3082b43c-a612-4ae0-926e-8bd86c6ab84e':'autumn-camp-classic-fleece-comparison',
  'winter-camp-heating-comparison-p1':'winter-camp-heating-comparison',
  'camp-kerosene-stove-8xzl2p':'camp-kerosene-stove-comparison',
  'article-010':'rainwear-ranking',
  'article-043':'autumn-camp-clothing-layering-guide',
  'article-42e59288744a55545f896d2d':'montbell-light-alpine-down-parka-1101606-guide',
  'article-8f054533b5f8f9b202caeb03':'montbell-plasma1000-vs-light-alpine-down-comparison',
  'f8d6310b-ed5b-476c-b493-41db04b908cf':'tent-setup-tips-spring',
  [WINTER_BAG_TARGET]:'winter-sleeping-bag-ranking' };
const EDIT = new Set(['title','content','excerpt','metaDescription','faqs','tags','productIds','author','generationMeta']);
const PRODUCT_EDIT = new Set(['name','brand','specs','imageUrl','affiliateUrl','amazonUrl','price','description','rating','availability','updatedAt','yahooUrl']);
const INTENT_FACETS = {
  garments:new Set(['down','fleece','active_insulation','base_layer','hard_shell','soft_shell','jacket']),
  brands:new Set(['montbell','the_north_face','patagonia','arcteryx','mammut','marmot','millet','finetrack','icebreaker','smartwool','workman','uniqlo','columbia','nanga','taion','montane','rab','karrimor','snow_peak','coleman','thermos','soto','iwatani','msr','nemo','dod','ogawa','logos','helinox']),
  problems:new Set(['cold','layering','moisture','sweat_cold','breathability','quick_dry','condensation','rain','wind','washing','care','fit','compatibility','packing']),
  seasons:new Set(['winter','autumn','spring','summer']),
  intents:new Set(['comparison','selection','care','parts_lookup']),
  gearTypes:new Set(['apparel','tent','sleeping_bag','sleeping_pad','stove','cookware','bottle','tumbler','chair','table','lantern','backpack']),
};
const record = v => v && typeof v === 'object' && !Array.isArray(v);
const row = article => normalizeTimestamps(Object.fromEntries(Object.entries(articleFields).map(([k,v])=>[v,article[k] ?? null])));
const atHash = (input,deps,...keys)=>bundleHash(input.bundle,{rawRequest:deps.rawRequest,fieldPath:['bundle','revisionContext',...keys]});

// A routine target is accepted only with the same typed analysis binding as the
// private revision request. This is provenance, never owner approval.
function routineBinding(input,deps,c) {
  const v=c.analysisBinding, base=c.baseArticle;
  const keys=(value,expected)=>record(value)&&equal(Object.keys(value).sort(),expected.sort());
  const hex=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
  const aware=value=>typeof value==='string'&&/(?:Z|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value));
  check(keys(v,['kind','period','targetUrl','rank','metricsReceipt','sourceProof','baseArticleHash','baseProductsHash','constraints']), 'routine analysis binding required');
  check(v.kind==='routine_existing_improvement_v1'&&/^\d{4}-\d{2}-\d{2}$/.test(v.period)
    &&Number.isInteger(v.rank)&&v.rank>=1&&v.rank<=3&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(base.slug)
    &&v.targetUrl==='https://camp-gear-lab.com/articles/'+base.slug,'routine target binding invalid');
  check(v.baseArticleHash===atHash(input,deps,'baseArticle')&&v.baseProductsHash===atHash(input,deps,'baseProducts'), 'routine baseline proof changed');
  const m=v.metricsReceipt,p=v.sourceProof;
  const metricFields=['sourceId','collectedAt','currentPeriod','ga4Period','opportunityHash','candidateSetHash','protectedWinnerUrlsHash','gsc','ga4','intentEvidence'];
  check((keys(m,metricFields)||keys(m,[...metricFields,'observationScope']))
    &&/^analytics:[a-f0-9]{64}$/.test(m.sourceId)&&aware(m.collectedAt)
    &&['opportunityHash','candidateSetHash','protectedWinnerUrlsHash'].every(k=>hex(m[k])), 'routine metrics proof invalid');
  for(const period of [m.currentPeriod,m.ga4Period])check(keys(period,['startDate','endDate','dateBasis'])
    &&Object.values(period).every(s=>typeof s==='string'&&s),'routine metric period invalid');
  if(m.observationScope!==undefined)check(equal(m.observationScope,
    {siteUrl:'https://camp-gear-lab.com/',country:'jpn',searchType:'web'}),
    'routine observation scope invalid');
  check(keys(m.gsc,['clicks','impressions','ctr','position','metricScope'])&&keys(m.ga4,['sessions','engagedSessions','keyEvents'])
    &&typeof m.gsc.impressions==='number'&&m.gsc.impressions>=30&&typeof m.gsc.position==='number'
    &&m.gsc.position>3&&m.gsc.position<=20, 'routine metric threshold invalid');
  const legacyIntent={status:'unconnected',reason:'page_bound_private_query_classification_not_implemented',
    rawQueriesExposed:false,serpEvidence:'unconnected'};
  if(!equal(m.intentEvidence,legacyIntent)) {
    const e=m.intentEvidence, facetKeys=Object.keys(INTENT_FACETS);
    check(keys(e,['schemaVersion','status','targetUrl','period','signals','coverage','rawQueriesExposed','diagnosis',
      'marketDemand','dominantQuery','causalGuarantee','serpEvidence','projectionHash'])
      &&e.schemaVersion===1&&e.status==='observed_sample'&&e.targetUrl===v.targetUrl
      &&equal(e.period,m.currentPeriod)&&hex(e.projectionHash)&&Array.isArray(e.signals)
      &&e.signals.length>=1&&e.signals.length<=5,'routine page intent binding invalid');
    let signalRows=0;const signalIds=[];
    for(const signal of e.signals) {
      check(keys(signal,['id','facets','observedRowCount'])&&keys(signal.facets,facetKeys)
        &&Number.isInteger(signal.observedRowCount)&&signal.observedRowCount>0,'routine page intent signal invalid');
      for(const key of facetKeys) {
        const values=signal.facets[key];
        check(Array.isArray(values)&&equal(values,[...new Set(values)].sort())
          &&values.every(value=>typeof value==='string'&&INTENT_FACETS[key].has(value)),
          'routine page intent controlled facet invalid');
      }
      check(signal.id==='page-intent:'+bundleHash(signal.facets),'routine page intent signal proof invalid');
      signalRows+=signal.observedRowCount;signalIds.push(signal.id);
    }
    const coverage=e.coverage;
    check(new Set(signalIds).size===signalIds.length
      &&keys(coverage,['observedRowCount','classifiedRowCount','signalsTruncated','inputTruncated'])
      &&Number.isInteger(coverage.observedRowCount)&&Number.isInteger(coverage.classifiedRowCount)
      &&coverage.observedRowCount>=0&&coverage.observedRowCount<=10000
      &&coverage.classifiedRowCount>=0&&coverage.classifiedRowCount<=coverage.observedRowCount
      &&signalRows<=coverage.classifiedRowCount&&typeof coverage.signalsTruncated==='boolean'
      &&typeof coverage.inputTruncated==='boolean','routine page intent coverage invalid');
    check(e.rawQueriesExposed===false&&e.diagnosis===false&&e.marketDemand===false
      &&e.dominantQuery===false&&e.causalGuarantee===false
      &&equal(e.serpEvidence,{status:'unconnected',reason:'serp_collection_not_implemented'}),
      'routine page intent interpretation boundary changed');
    const projection=structuredClone(e);delete projection.projectionHash;
    check(e.projectionHash===bundleHash(projection),'routine page intent projection changed');
  }
  check(keys(p,['sourceId','receiptHash','checkedAt','productIds','checks'])&&/^catalog-gather:[a-f0-9]{64}$/.test(p.sourceId)
    &&hex(p.receiptHash)&&p.sourceId==='catalog-gather:'+p.receiptHash&&aware(p.checkedAt)
    &&equal(p.productIds,base.productIds)&&equal(p.checks,{facts:true,images:true,affiliate:true}), 'routine source proof invalid');
  check(equal(v.constraints,{allOriginalProductsKept:true,productChangesAllowed:false,newFactsAllowed:false,ownerExperienceAllowed:false,
    ctrIntentCheckRequired:true,causalGuarantee:false,winnerProtection:{topPosition:3,topClicks:3},maxGrowthCandidates:3,
    manualOwnerApprovalRequired:true,independentAstraReviewRequired:true}), 'routine constraints changed');
  check(equal(c.targetProductIds,base.productIds)&&equal(c.productRemovalReasons,{})&&equal(c.baseProducts,c.candidateProducts)
    &&equal(c.productPatches,[])&&equal(c.verifiedAuthorFacts,[]),'routine products or author facts changed');
}

const parseURL=(value,base)=>typeof value==='string' && URL.canParse(value,base) ? new URL(value,base) : null;

function isukaMarketLink(href) {
  const url=parseURL(href,'https://camp-gear-lab.com');
  if(!url)return false;
  const host=url.hostname.replace(/\.$/,'');
  return (/(?:^|\.)(?:rakuten\.co\.jp|amazon\.co\.jp|amazon\.com|shopping\.yahoo\.co\.jp|valuecommerce\.com)$/.test(host)
    || ['amzn.to','amzn.asia','a.r10.to','r10.to'].includes(host)
    || /(?:^|[.-])(?:affiliate|tracking|track|click)(?:[.-]|$)/i.test(host)
    || /\/(?:affiliate|tracking|track-click|click)(?:\/|$)/i.test(url.pathname));
}

function validateIsukaBody(content, product) {
  check(typeof content==='string','ISUKA body required');
  // Match the visible Markdown paragraphs. Code, comments and unused link
  // definitions cannot supply an approved photo or its purchase links.
  const source=unified().use(remarkParse).use(remarkGfm).parse(content);
  const {affiliateUrl,amazonUrl}=product;
  const links=[affiliateUrl,amazonUrl];
  const isPhoto=node=>node?.type==='image' && node.url===ISUKA_PHOTO && node.alt==='イスカの製品写真';
  const paragraphText=(node,value)=>node?.type==='paragraph' && node.children.length===1
    && node.children[0].type==='text' && node.children[0].value===value;
  const paragraphs=source.children;
  const blocks=paragraphs.filter((node,index)=>{
    const caption=paragraphs[index+1], merchants=paragraphs[index+2];
    return paragraphText(paragraphs[index-1],ISUKA_SPEC_TEXT)
      && node.type==='paragraph' && node.children.length===1 && isPhoto(node.children[0])
      && paragraphText(caption,ISUKA_CAPTION)
      && merchants?.type==='paragraph' && equal(merchants.children.filter(n=>n.type==='link').map(n=>n.url),links);
  });
  check(blocks.length===1,'ISUKA inline photo, caption or purchase routes changed');
  let photos=0;
  const purchases=[];
  for(const node of paragraphs) {
    const remaining=[node];
    while(remaining.length) {
      const child=remaining.pop();
      check(child.type!=='imageReference' && !(child.type==='html' && /<\s*(?:a|img|picture)\b/i.test(child.value)),
        'ISUKA unsupported inline markup');
      if(child.type==='image') {
        check(isPhoto(child),'ISUKA unsupported inline photo');
        photos++;
      }
      if(['link','definition'].includes(child.type) && isukaMarketLink(child.url)) {
        check(child.type==='link' && links.includes(child.url),'ISUKA unsupported purchase route');
        purchases.push(child.url);
      }
      if(child.children)for(const nested of child.children)remaining.push(nested);
    }
  }
  check(photos===1 && equal(purchases.sort(),links.sort()),'ISUKA duplicate image or purchase route');
}

function validateIsukaBinding(bundle,deps) {
  const {article,revisionContext:c}=bundle;
  const base=c.baseArticle, ids=[ISUKA_ID];
  check(!('analysisBinding' in c) && base.id===WINTER_BAG_TARGET && base.slug===TARGETS[WINTER_BAG_TARGET]
    && base.categoryId==='sleeping-bag' && equal(base.productIds,[]) && equal(c.baseProducts,[])
    && equal(c.productRemovalReasons,{}) && equal(c.productPatches,[]) && equal(c.targetProductIds,ids)
    && equal(article.productIds,ids),'ISUKA revision scope invalid');
  check(Array.isArray(c.candidateProducts) && c.candidateProducts.length===1 && equal(bundle.products,c.candidateProducts),
    'ISUKA candidate product required');
  const [p]=c.candidateProducts;
  check(record(p) && p.id===ISUKA_ID && p.name===ISUKA_NAME && p.brand==='イスカ' && p.categoryId==='sleeping-bag'
    && equal(p.specs,ISUKA_SPECS) && p.imageUrl===ISUKA_PHOTO && [undefined,null,''].includes(p.yahooUrl),
    'ISUKA product identity changed');
  const desired=productRow(p);
  check(desired.updated_at && desired.created_at && Number.isInteger(desired.price)
    && typeof desired.description==='string' && Number.isFinite(desired.rating),
    'ISUKA complete insert snapshot required');

  const config=deps.isukaRoutes;
  const rakuten=parseURL(p.affiliateUrl);
  check(config?.rakutenAffiliateId && /^[A-Za-z0-9_-]+-22$/.test(config.amazonPartnerTag || '')
    && rakuten?.origin==='https://hb.afl.rakuten.co.jp' && !rakuten.username && !rakuten.password && !rakuten.hash
    && p.affiliateUrl.startsWith('https://hb.afl.rakuten.co.jp/')
    && rakuten.pathname==='/ichiba/'+config.rakutenAffiliateId+'/'
    && equal([...rakuten.searchParams],[['pc',ISUKA_RAKUTEN_ITEM]])
    && p.amazonUrl==='https://www.amazon.co.jp/dp/B08HXHNL96/?tag='+config.amazonPartnerTag,
    'ISUKA merchant route changed');

  const manifest=c.isukaUpdate;
  check(record(manifest) && equal(Object.keys(manifest).sort(),['bodyPhoto','cover']),'ISUKA image manifest required');
  const {cover,bodyPhoto}=manifest;
  const fields=['contentType','role','sha256','size','url','verified'];
  for(const proof of [cover,bodyPhoto])
    check(record(proof) && equal(Object.keys(proof).sort(),fields) && proof.verified===true
      && typeof proof.sha256==='string' && /^[a-f0-9]{64}$/.test(proof.sha256)
      && Number.isSafeInteger(proof.size) && proof.size>0 && proof.size<=8*1024*1024,'ISUKA image proof invalid');
  check(config.storageOrigin && cover.url===config.storageOrigin+'/storage/v1/object/public/editorial-social-cards/'
    +cover.sha256.slice(0,2)+'/'+cover.sha256+'.png' && cover.role==='eyecatch' && cover.contentType==='image/png'
    && article.eyecatch===cover.url && bodyPhoto.url===ISUKA_PHOTO && bodyPhoto.role==='product'
    && bodyPhoto.contentType==='image/jpeg' && !Object.hasOwn(article.generationMeta??{},'socialCard'),
    'ISUKA cover or product photo binding changed');
  check(Array.isArray(bundle.images) && bundle.images.length===2 && bundle.images.some(i=>equal(i,cover))
    && bundle.images.some(i=>equal(i,{...bodyPhoto,productId:ISUKA_ID})),'ISUKA approved image proofs changed');
  validateIsukaBody(article.content,p);
}

function binding(input,deps) {
  const {bundle:b,revision} = input; const c=b?.revisionContext, base=c?.baseArticle, a=b?.article;
  check(record(c) && c.kind==='article_revision' && record(base) && record(a), 'revision binding required');
  validatePresentation(b.inheritedPresentationContext,a.slug);
  if(c.analysisBinding!==undefined)routineBinding(input,deps,c);
  else check(TARGETS[base.id]===base.slug,'fixed revision target required');
  check(typeof base.id==='string'&&base.id&&a.id===base.id&&a.slug===base.slug&&base.status==='published','revision target required');
  check(revision===bundleHash(b,{rawRequest:deps.rawRequest}) && /^[a-f0-9]{64}$/.test(revision||''), 'revision fingerprint changed');
  check(c.baseHash===atHash(input,deps,'baseArticle'), 'revision baseline hash changed');
  check(typeof c.changeSummary==='string' && c.changeSummary.trim() && typeof c.editorialCorrectionInstructions==='string'
    && c.editorialCorrectionInstructions.trim(), 'revision specification required');
  check(Array.isArray(c.verifiedAuthorFacts) && c.verifiedAuthorFacts.every(f=>typeof f==='string' && f.trim() && a.content.includes(f)), 'author fact missing');
  const isuka=Object.hasOwn(c,'isukaUpdate');
  if(isuka)validateIsukaBinding(b,deps);
  for (const key of new Set([...Object.keys(base),...Object.keys(a)]))
    if(!EDIT.has(key) && !(isuka && key==='eyecatch')) check(equal(base[key]??null,a[key]??null),'protected revision article field changed');
  check(Object.keys(a).every(k=>k in articleFields || k==='author'),'unsupported revision article field');
  const oldMeta={...(base.generationMeta||{})}, nextMeta={...(a.generationMeta||{})};
  delete oldMeta.socialCard;delete nextMeta.socialCard;
  check(equal(oldMeta,nextMeta),'unrelated generation metadata changed');
  check(a.author===(base.author || base.generationMeta?.editorialRuntime?.author || 'ギア男'),'revision author changed');
  check(detectMedicalRisks([a.title,a.content,JSON.stringify(a.faqs||[])].join('\n')).length===0,'medical-risk revision requires separate review');
  check(!('productOverrides' in b) && !('productPatches' in b) && !(isuka && 'baseProductRows' in b),'unbound product patches refused');
  if(isuka)return c;
  const ids=c.targetProductIds;
  const addWinterProducts=c.analysisBinding===undefined&&base.id===WINTER_BAG_TARGET&&
    base.categoryId==='sleeping-bag'&&equal(base.productIds,[])&&equal(ids,WINTER_BAG_PRODUCTS);
  check(Array.isArray(base.productIds) && Array.isArray(ids) && ids.length>0 && ids.length<=20 && new Set(ids).size===ids.length
    && ids.every(id=>typeof id==='string' && (base.productIds.includes(id)||addWinterProducts)) && equal(a.productIds,ids),'revision product selection changed');
  check(record(c.productRemovalReasons) && equal(Object.keys(c.productRemovalReasons).sort(),base.productIds.filter(id=>!ids.includes(id)).sort())
    && Object.values(c.productRemovalReasons).every(s=>typeof s==='string' && s.trim()),'removed product reasons required');
  check(Array.isArray(c.baseProducts) && Array.isArray(c.candidateProducts) && equal(b.products,c.candidateProducts)
    && equal(c.baseProducts.map(p=>p.id),ids) && equal(c.candidateProducts.map(p=>p.id),ids),'exact product snapshots required');
  if(addWinterProducts)check(equal(c.baseProducts,c.candidateProducts)&&c.baseProducts.every(p=>p.categoryId==='sleeping-bag'),
    'winter sleeping bag catalog rows must be unchanged');
  const patches=[];
  for(let i=0;i<ids.length;i++) {
    const old=c.baseProducts[i], next=c.candidateProducts[i];productRow(old);productRow(next);
    check(equal(Object.keys(old).sort(),Object.keys(next).sort()),'product snapshot fields changed');
    const fields=Object.fromEntries(Object.keys(next).filter(k=>!equal(old[k],next[k])).map(k=>[k,next[k]]));
    check(Object.keys(fields).every(k=>PRODUCT_EDIT.has(k)),'protected product field changed');
    check(!('yahooUrl' in fields) || next.yahooUrl==='','Yahoo route changes may only remove the optional URL');
    check(typeof old.updatedAt==='string' && typeof next.updatedAt==='string','product timestamps required');
    if(Object.keys(fields).length) {
      check(old.updatedAt!==next.updatedAt,'patched product timestamp required');
      patches.push({id:old.id,baseHash:atHash(input,deps,'baseProducts',i),candidateHash:atHash(input,deps,'candidateProducts',i),fields});
    }
  }
  check(equal(c.productPatches,patches),'approved product patches changed');
  const imageProofs=b.images;
  check(Array.isArray(imageProofs) && imageProofs.length<=41 && b.products.every(p=>imageProofs.some(i=>i.productId===p.id && i.url===p.imageUrl && i.verified===true)), 'product image binding required');
  if(a.generationMeta?.socialCard){
    const card=a.generationMeta.socialCard, proofs=imageProofs.filter(i=>i.role==='social-card');
    check(proofs.length===1 && card.width===1200 && card.height===630 && ['url','sha256','size','contentType'].every(k=>card[k] && card[k]===proofs[0][k]),'revision photo card proof missing');
  }
  return c;
}

async function productsEqual(db, expected) {
  const rows=await db.getProducts(expected.map(p=>p.id));
  check(Array.isArray(rows) && rows.length===expected.length && new Set(rows.map(p=>p.id)).size===rows.length,'product baseline missing');
  for(const p of expected)check(equal(selectedRow(rows.find(r=>r.id===p.id)||{},productFields),productRow(p)),'product baseline changed');
  return rows;
}

// Compare the complete normalized catalog row, never only the patch fields.
// Candidate-first also makes unchanged baseline==candidate rows a strict no-op.
export async function productsBaseOrCandidate(db, before, candidates) {
  const rows=await db.getProducts(before.map(p=>p.id));
  check(Array.isArray(rows) && rows.length===before.length && new Set(rows.map(p=>p.id)).size===rows.length,'product baseline missing');
  const pending=[];
  for(const base of before) {
    const current=rows.find(p=>p.id===base.id),desired=candidates.find(p=>p.id===base.id);
    check(current && desired,'product snapshot missing');
    const token=String(current.xmin??'');
    check(/^[0-9]{1,10}$/.test(token) && BigInt(token)<=4294967295n,'fresh product xmin required');
    const actual=selectedRow(current,productFields);
    if(equal(actual,productRow(desired)))continue;
    check(equal(actual,productRow(base)),'full product baseline or candidate changed');
    pending.push(base.id);
  }
  return {rows,pending};
}

async function verifyInheritedPresentation(input,deps,html) {
  const context=validatePresentation(input.bundle.inheritedPresentationContext,input.bundle.article.slug);
  const files=await (deps.currentTemplateHashes ? deps.currentTemplateHashes() : templateHashes(REPO));
  assertTemplateFiles(context,files);
  check(await medicalAdviceKind(REPO,input.bundle.article.slug)===context.kind,
    'inherited medical advice applicability changed');
  const currentHTML=html ?? await deps.publicGet('https://camp-gear-lab.com/articles/'+input.bundle.article.slug);
  assertPublicAdvice(context,currentHTML);
}

async function isukaProductExists(db,desired) {
  const rows=await db.getProducts([ISUKA_ID]);
  check(Array.isArray(rows) && rows.length<=1,'ISUKA catalog lookup invalid');
  if(!rows.length)return false;
  check(equal(selectedRow(rows[0],productFields),desired),'ISUKA product row differs from approved snapshot');
  return true;
}

async function verifyRevisionImages(input,deps) {
  const update=input.bundle.revisionContext.isukaUpdate;
  if(!update)return verifyApprovedImages(input.bundle,deps.imageDigest);
  return verifyApprovedImages(input.bundle,async url=>{
    const proof=url===update.cover.url ? update.cover : update.bodyPhoto;
    const actual=await (deps.imageDigest ?? secureImageDigest)(url);
    check(actual?.contentType===proof.contentType,'ISUKA approved image type mismatch');
    return actual;
  });
}

export async function executeRevision(input,deps) {
  const c=binding(input,deps), publishing=input.action==='publish-revision';
  if(publishing)check(record(input.approval) && input.approval.revision===input.revision && typeof input.approval.approverId==='string'
    && input.approval.approverId && record(input.approval.evidence) && Object.keys(input.approval.evidence).length,'exact revision owner approval required');
  check(deps.db && deps.lock,'revision dependencies required');
  const isuka=c.isukaUpdate;
  const newProduct=isuka ? productRow(c.candidateProducts[0]) : null;
  return deps.lock(async()=>{
    binding(input,deps);
    const found=await deps.db.findArticles(c.baseArticle.id,c.baseArticle.slug);
    check(found.length===1 && equal(selectedRow(found[0],articleFields),row(c.baseArticle)),'published article baseline changed');
    const productMissing=isuka && !await isukaProductExists(deps.db,newProduct);
    const {pending}=isuka ? {pending:[]} : await productsBaseOrCandidate(deps.db,c.baseProducts,c.candidateProducts);
    if(publishing || isuka) {
      await verifyInheritedPresentation(input,deps);
      await verifyRevisionImages(input,deps);
    }
    if(!publishing)return {status:'private_revision',articleId:c.baseArticle.id,revision:input.revision};
    const affected=c.productPatches.length ? await deps.db.findProductArticles(c.productPatches.map(p=>p.id)) : [];
    check(Array.isArray(affected) && affected.length<=500,'affected article cache scope unavailable');
    const candidate=row(input.bundle.article);
    candidate.generation_meta={...(input.bundle.article.generationMeta||{}),editorialRuntime:{revision:input.revision,author:input.bundle.article.author}};
    candidate.updated_at=(deps.now||timestamp)();
    const patch=Object.fromEntries(['title','content','excerpt','meta_description','faqs','tags','product_ids','generation_meta','updated_at'].map(k=>[k,candidate[k]]));
    if(isuka)patch.eyecatch=candidate.eyecatch;
    let phase='product_updates';
    try {
      if(productMissing && !await isukaProductExists(deps.db,newProduct)) {
        await deps.db.patchProductCAS(null,newProduct);
      }
      for(const change of c.productPatches.filter(p=>pending.includes(p.id))) {
        const base=c.baseProducts.find(p=>p.id===change.id),desired=c.candidateProducts.find(p=>p.id===change.id);
        const fresh=await productsBaseOrCandidate(deps.db,[base],[desired]);
        if(!fresh.pending.length)continue; // Another approved job installed exactly this row.
        const before=fresh.rows[0];
        const fields=Object.fromEntries(Object.entries(change.fields).map(([k,v])=>[productFields[k],v]));
        const changed=await deps.db.patchProductCAS(before,fields);
        check(Array.isArray(changed) && changed.length===1,'product CAS conflict');
        await productsEqual(deps.db,[desired]);
      }
      await productsEqual(deps.db,c.candidateProducts); // Confirm every patched row before article CAS.
      const current=await deps.db.findArticles(c.baseArticle.id,c.baseArticle.slug);
      check(current.length===1 && equal(selectedRow(current[0],articleFields),row(c.baseArticle)),'article changed during product updates');
      await verifyInheritedPresentation(input,deps);
      phase='article_update';
      const changed=await deps.db.patchPublishedCAS(current[0],patch);
      check(Array.isArray(changed) && changed.length===1,'published article CAS conflict');
      phase='article_readback';
      const readback=await deps.db.findArticles(c.baseArticle.id,c.baseArticle.slug);
      check(readback.length===1 && equal(selectedRow(readback[0],articleFields),normalizeTimestamps(candidate)),'revision DB readback mismatch');
      await productsEqual(deps.db,c.candidateProducts);
      const pages=new Map(affected.filter(p=>p.status==='published').map(p=>[p.slug,p.category_id]));
      pages.set(c.baseArticle.slug,c.baseArticle.categoryId);
      phase='cache_revalidation';
      for(const [slug,category] of pages)await deps.revalidate(slug,category);
      const url='https://camp-gear-lab.com/articles/'+c.baseArticle.slug;
      phase='public_readback';
      await verifyRevisionPublicReadback(input,deps,url);
      phase='image_readback';
      await verifyRevisionImages(input,deps);
      const inherited=input.bundle.inheritedPresentationContext;
      const inheritedReadback=inherited.kind==='unchanged_medical_advice'
        ?{inheritedAdviceDomSha256:inherited.domSha256}
        :{inheritedAdviceApplicability:'not_applicable'};
      return {verified:true,url,contentHash:sha(input.bundle.article.content),remoteUpdatedAt:readback[0].updated_at,
        readback:{verified:true,fingerprint:input.revision,...inheritedReadback,...(input.bundle.article.generationMeta?.socialCard?{socialCard:input.bundle.article.generationMeta.socialCard}:{})}};
    } catch (error) {
      const failure=Error('unknown: revision product/article publication requires reconciliation');
      failure.diagnostic={phase,...error?.diagnostic};throw failure;
    }
  },{readOnly:!publishing});
}

function verifyIsukaPublicHTML(html,bundle) {
  check(typeof html==='string','ISUKA public HTML required');
  const document=htmlParser.parse(html.replace(/<!--[\s\S]*?-->|<(script|style|template)\b[^>]*>[\s\S]*?<\/\1\s*>/gi,''));
  const markers=document.querySelectorAll('[data-review-content-sha256]');
  const articles=document.querySelectorAll('main article[data-review-content-sha256]');
  check(articles.length===1 && markers.length===1 && markers[0]===articles[0]
    && verifyPublicHTML(articles[0].outerHTML,bundle),'ISUKA public article proof mismatch');
  const bodies=articles[0].querySelectorAll('#article-reading-content');
  check(bodies.length===1,'ISUKA public article body missing');
  const body=bodies[0];
  const matches=body.querySelectorAll('p img').filter(img=>img.getAttribute('src')===ISUKA_PHOTO
    && img.getAttribute('alt')==='イスカの製品写真');
  const photo=matches[0]?.parentNode, caption=photo?.nextElementSibling, merchants=caption?.nextElementSibling;
  const links=[bundle.products[0].affiliateUrl,bundle.products[0].amazonUrl];
  check(matches.length===1 && photo.tagName==='P' && photo.previousElementSibling?.text===ISUKA_SPEC_TEXT
    && caption?.tagName==='P' && caption.text===ISUKA_CAPTION
    && merchants?.tagName==='P' && equal(merchants.querySelectorAll('a').map(a=>a.getAttribute('href')),links)
    && body.querySelectorAll('a').every(anchor=>{
      const href=anchor.getAttribute('href');
      return !isukaMarketLink(href) || links.includes(href);
    }),
    'ISUKA public inline photo or purchase routes mismatch');
}

// Retry only reads after cache invalidation, never a product/article mutation.
export async function verifyRevisionPublicReadback(input,deps,url) {
  const delays=deps.publicReadbackDelays ?? [0];
  check(Array.isArray(delays)&&delays.length>0&&delays.length<=4&&delays.every(n=>Number.isInteger(n)&&n>=0&&n<=5000),'invalid public readback delays');
  let last;
  for(const delay of delays) {
    if(delay)await new Promise(resolve=>setTimeout(resolve,delay));
    try {
      const html=await deps.publicGet(url);
      if(input.bundle.revisionContext.isukaUpdate)verifyIsukaPublicHTML(html,input.bundle);
      else check(verifyPublicHTML(html,input.bundle),'revision public HTML mismatch');
      await verifyInheritedPresentation(input,deps,html);
      return html;
    } catch(error){last=error;}
  }
  throw last;
}

export function revisionDependencies(env) {
  const base=productionDependencies(env), origin=new URL(env.SUPABASE_URL).origin;
  const headers={apikey:env.SUPABASE_SERVICE_ROLE_KEY,Authorization:'Bearer '+env.SUPABASE_SERVICE_ROLE_KEY,'Content-Type':'application/json'};
  async function request(table,query,patch,{insert=false}={}) {
    let response;
    const operation='db_'+(patch?'patch_':'read_')+table;
    try {response=await fetch(origin+'/rest/v1/'+table+'?'+new URLSearchParams(query),{
      headers:{...headers,...(patch?{Prefer:insert
        ?'return=minimal,resolution=ignore-duplicates,handling=strict':'return=representation,handling=strict'}:{})},
      ...(patch?{method:insert?'POST':'PATCH',body:JSON.stringify(patch)}:{}),redirect:'error',signal:AbortSignal.timeout(25000)});
      if(!response.ok) {
        let dbCode;try{const body=await response.json();if(/^[A-Z0-9]{5}$/.test(body?.code||''))dbCode=body.code;}catch{}
        const error=Error('revision database request failed');
        error.diagnostic={operation,httpStatus:response.status,...(dbCode?{dbCode}:{})};throw error;
      }
      if(insert)return;
      return await response.json();
    } catch(error) {
      if(error?.diagnostic)throw error;
      const failure=Error('revision database result unknown');failure.diagnostic={operation};throw failure;
    }
  }
  // xmin is fetched with these exact rows and used only for this short read/CAS window.
  // Semantic baselines remain the approved full field snapshots; version tokens are not proposal identity.
  const quoted=ids=>ids.map(id=>'"'+String(id).replace(/\\/g,'\\\\').replace(/"/g,'\\"')+'"').join(',');
  function version(before) {
    const token=String(before?.xmin ?? '');
    check(/^[0-9]{1,10}$/.test(token) && BigInt(token)<=4294967295n,'fresh database row version required');
    return token;
  }
  async function readVersioned(table,query) {
    const rows=await request(table,query);
    check(Array.isArray(rows),'versioned database rows required');
    rows.forEach(version); // Refuse a missing token before the first product mutation.
    return rows;
  }
  base.db.findArticles=(id,slug)=>readVersioned('articles',{select:[...Object.values(articleFields),'xmin'].join(','),
    or:`(id.eq.${id},slug.eq.${slug})`});
  base.db.getProducts=ids=>readVersioned('products',{select:[...Object.values(productFields),'xmin'].join(','),id:'in.('+quoted(ids)+')'});
  async function patchVersioned(table,before,query,patch) {
    return request(table,{...query,xmin:'eq.'+version(before)},patch);
  }
  base.db.patchProductCAS=(before,patch)=>{
    // Null is the expected absent version. Keep the insert in the publisher's
    // tracked product CAS boundary and never overwrite a concurrent insert.
    if(before===null) {
      check(patch.id===ISUKA_ID,'ISUKA insert identity required');
      return request('products',{on_conflict:'id'},patch,{insert:true});
    }
    return patchVersioned('products',before,{id:'eq.'+before.id,updated_at:'eq.'+before.updated_at,
      category_id:before.category_id===null?'is.null':'eq.'+before.category_id,select:Object.values(productFields).join(',')},patch);
  };
  base.isukaRoutes={storageOrigin:origin,rakutenAffiliateId:env.RAKUTEN_AFFILIATE_ID,amazonPartnerTag:env.AMAZON_PARTNER_TAG};
  base.db.patchPublishedCAS=(before,patch)=>patchVersioned('articles',before,{id:'eq.'+before.id,slug:'eq.'+before.slug,status:'eq.published',
    updated_at:'eq.'+before.updated_at,created_at:'eq.'+before.created_at,published_at:'eq.'+before.published_at,
    select:Object.values(articleFields).join(',')},patch);
  base.db.findProductArticles=ids=>request('articles',{select:'id,slug,status,category_id,product_ids,content,faqs',
    or:'('+ids.map(id=>'product_ids.cs.'+JSON.stringify([id])).join(',')+')',limit:501});
  base.publicReadbackDelays=[0,1000,3000];
  base.lock=(action,options)=>withPublicationLock(seoRoot(),action,options);
  return base;
}
