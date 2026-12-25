import test from 'node:test';
import assert from 'node:assert/strict';
import {articleFields, bundleHash, productRow} from './publish.mjs';
import {executeRevision} from './revision-publisher.mjs';
import {adviceEvidence, TEMPLATE_FILES} from './template-context.mjs';

const targets = [
  ['article-024', 'firepit-beginner-guide'],
  ['article-005', 'single-burner-ranking'],
  ['article-002', 'landlock-vs-landnest-shelter'],
  ['3082b43c-a612-4ae0-926e-8bd86c6ab84e', 'autumn-camp-classic-fleece-comparison'],
  ['winter-camp-heating-comparison-p1', 'winter-camp-heating-comparison'],
  ['camp-kerosene-stove-8xzl2p', 'camp-kerosene-stove-comparison'],
  ['article-010', 'rainwear-ranking'],
  ['article-043', 'autumn-camp-clothing-layering-guide'],
  ['article-42e59288744a55545f896d2d', 'montbell-light-alpine-down-parka-1101606-guide'],
  ['article-8f054533b5f8f9b202caeb03', 'montbell-plasma1000-vs-light-alpine-down-comparison'],
  ['f8d6310b-ed5b-476c-b493-41db04b908cf', 'tent-setup-tips-spring'],
  ['e9755060-ccc7-43fe-8b60-c2563ce083da', 'winter-sleeping-bag-ranking'],
];

function fixture(id, slug) {
  const stamp = '2026-11-01T00:00:00+09:00';
  const baseArticle = {id, slug, status:'published', title:'Fixture', content:'Fixture source',
    productIds:['fixture-product'], createdAt:stamp, updatedAt:stamp, publishedAt:stamp};
  const product = {id:'fixture-product', name:'Fixture', brand:'Fixture', categoryId:'tent',
    specs:{}, imageUrl:'https://images.example/fixture.png', updatedAt:stamp};
  const html = '<aside aria-label="医師からのアドバイス"><h3>既存の注意</h3><p>既存の安全情報。</p></aside>';
  const observed = adviceEvidence(html);
  const context = {kind:'article_revision', baseArticle, baseHash:bundleHash(baseArticle),
    changeSummary:'Fixture correction', editorialCorrectionInstructions:'Fixture only', verifiedAuthorFacts:[],
    targetProductIds:[product.id], productRemovalReasons:{}, baseProducts:[product],
    candidateProducts:[structuredClone(product)], productPatches:[]};
  const bundle = {article:{...structuredClone(baseArticle), content:'Fixture correction', author:'ギア男'},
    products:context.candidateProducts, images:[{productId:product.id, url:product.imageUrl, verified:true}],
    revisionContext:context, inheritedPresentationContext:{schemaVersion:1, kind:'unchanged_medical_advice',
      slug, html, domSha256:observed.domSha256, renderedText:observed.text,
      templateFiles:Object.fromEntries(TEMPLATE_FILES.map(f=>[f,'a'.repeat(64)])),
      clinicalReverified:false, unchanged:true}};
  const state = {reads:0, article:Object.fromEntries(Object.entries(articleFields).map(([k,v])=>[v,baseArticle[k] ?? null])),
    product:{...productRow(product), xmin:'10'}};
  const deps = {lock:async fn=>fn(), db:{
    findArticles:async()=>{state.reads++;return [structuredClone(state.article)];},
    getProducts:async()=>{state.reads++;return [structuredClone(state.product)];},
    patchPublishedCAS:async()=>assert.fail('no public writes'),
    patchProductCAS:async()=>assert.fail('no product writes'),
  }};
  return {input:{action:'stage-revision', bundle, revision:bundleHash(bundle)}, deps, state};
}

test('all exact legacy and winter targets stage with fake baselines only', async()=>{
  for(const [id,slug] of targets) {
    const h=fixture(id,slug);
    assert.equal((await executeRevision(h.input,h.deps)).status,'private_revision');
    assert.equal(h.state.reads,2);
  }
});

test('empty winter sleeping bag baseline binds the unchanged pair and still needs owner approval', async()=>{
  const h=fixture(...targets.at(-1));
  const b=h.input.bundle,c=b.revisionContext,ids=['sb-nanga-002','sb-nanga-003'];
  Object.assign(c.baseArticle,{productIds:[],categoryId:'sleeping-bag'});
  Object.assign(h.state.article,{product_ids:[],category_id:'sleeping-bag'});
  c.baseHash=bundleHash(c.baseArticle);
  c.targetProductIds=ids;
  c.baseProducts=ids.map(id=>({...c.baseProducts[0],id,categoryId:'sleeping-bag'}));
  c.candidateProducts=structuredClone(c.baseProducts);
  Object.assign(b.article,{productIds:ids,categoryId:'sleeping-bag'});
  b.products=c.candidateProducts;
  b.images=ids.map(productId=>({...b.images[0],productId}));
  h.deps.db.getProducts=async()=>c.baseProducts.map(p=>({...productRow(p),xmin:'10'}));
  h.input.revision=bundleHash(b);
  assert.equal((await executeRevision(h.input,h.deps)).status,'private_revision');
  await assert.rejects(executeRevision({...h.input,action:'publish-revision'},h.deps),/exact revision owner approval/);
  c.candidateProducts[0].name='different';
  h.input.revision=bundleHash(b);
  await assert.rejects(executeRevision(h.input,h.deps),/catalog rows must be unchanged/);
});

test('swapped slugs and unlisted targets fail before baseline reads', async()=>{
  for(const [id,slug] of targets) {
    const invalid=targets.filter(([other])=>other!==id).map(([,otherSlug])=>[id,otherSlug]);
    invalid.push(['unlisted',slug],[id,slug+'-unlisted'],['unlisted','unlisted']);
    for(const [badId,badSlug] of invalid) {
      const h=fixture(badId,badSlug);
      await assert.rejects(executeRevision(h.input,h.deps),/fixed revision target/);
      assert.equal(h.state.reads,0);
    }
  }
});

test('winter targets retain approval, article/product baseline and product subset guards', async()=>{
  for(const [id,slug] of targets.slice(3)) {
    for(const mode of ['approval','stale-approval','article','product','subset']) {
      const h=fixture(id,slug);
      let error;
      if(mode==='approval' || mode==='stale-approval') {
        h.input.action='publish-revision';
        if(mode==='stale-approval') {
          h.input.approval={revision:h.input.revision, approverId:'fixture-owner', evidence:{source:'fixture'}};
          h.input.bundle.article.content+=' changed';
          h.input.revision=bundleHash(h.input.bundle);
        }
        error=/exact revision owner approval/;
      } else if(mode==='article') {h.state.article.content+=' drift';error=/article baseline changed/;
      } else if(mode==='product') {h.state.product.description='drift';error=/full product baseline or candidate changed/;
      } else {
        h.input.bundle.revisionContext.targetProductIds.push('new-product');
        h.input.bundle.article.productIds.push('new-product');
        h.input.revision=bundleHash(h.input.bundle);
        error=/revision product selection changed/;
      }
      await assert.rejects(executeRevision(h.input,h.deps),error);
    }
  }
});
