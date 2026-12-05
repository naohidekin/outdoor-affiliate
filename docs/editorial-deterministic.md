# Camp編集の通常進行と工程復旧

## 目標とする全体フロー

下図は再開後の目標。停止中には実行しない。Pはプログラム、AIは内容判断、本人は対象版の承認を示す。

```mermaid
flowchart TD
  A["P: 金曜9時JST・単一runner起動<br/>金〜木の制作期、週3候補・未公開3件上限"] --> B["P: GA4・GSC・購入クリック等の取得済み実績を集計"]
  B --> C["AI: 記事企画・既存記事の改善判断<br/>根拠・ペルソナ・禁止事項を執筆仕様に固定"]
  C --> D["P: 公式情報・型番・商品写真・購入先を照合"]
  D --> E["AI: Claudeで本文作成"]
  E --> F["AI: Gemini 3.8 Flashで校正<br/>確定事実・数値・リンクは変更しない"]
  F --> G["P: 公式商品写真を保存・SHA確認<br/>アイキャッチ／SNS画像を合成"]
  G --> H["P: 本文構造・広告表現・画像表示<br/>PC／スマホ・購入先・非表示導線を検査"]
  H --> I["AI: Claude最終審査<br/>必要な改訂・例外は独立Astra審査"]
  I --> J["P: 本文・画像・購入先をSlack配信<br/>対象版hashと送達を確認"]
  J --> K{"本人: 記事の対象版を承認"}
  K -->|承認| L["P: 承認版だけ公開<br/>CAS・排他・キャッシュ更新・公開readback"]
  L --> M["P: 公開後の最終照合<br/>可視本文・画像SHA・OG・PC／スマホ・購入先"]
  M --> N["P: サイトマップのURL／更新日時<br/>GSC URL検査・未確認なら翌日／7日後"]
  M --> O["AI: 公開記事に基づくSNS本文案<br/>SNS生成の個別有効化が必要"]
  O --> P["P: SNS画像・文字数・URL・記事版を検査しSlack配信"]
  P --> Q{"本人: SNSの本文・画像を別承認"}
  Q -->|承認| R["P: 投稿対象と重複を確認<br/>有効期間では承認版をBufferの次の空き枠へ予約"]
  R --> S["P: X投稿の個別有効化後のみ<br/>承認本文・画像を投稿、記事URLを返信"]
  S --> T["P: account・本文・画像SHA／mediaKey<br/>返信の親ID・記事URLを読み戻し照合"]
  N --> U["P: 週次／月次の実績・欠測・利用量を集計"]
  U --> V["AI: 定期枠または必要な例外だけ改善判断"]
  V -. 次の制作期へ .-> C
  D -. 不一致・確認不能 .-> Z["P: 該当工程を停止しSlackへ<br/>必要時だけAstra／本人へ確認"]
  H -. 不合格 .-> Z
  I -. 不合格 .-> Z
  M -. 不一致・確認不能 .-> Z
  K -->|保留・修正| Z
  Q -->|保留・修正| Z
  classDef program fill:#e4f3e8,stroke:#28734b,color:#153e2a;
  classDef ai fill:#e6efff,stroke:#426ab2,color:#20385e;
  classDef owner fill:#fff0d6,stroke:#b37a20,color:#624110;
  class A,B,D,G,H,J,L,M,N,P,R,S,T,U,Z program;
  class C,E,F,I,O,V ai;
  class K,Q owner;
```

SNSの待機は、公開済み記事の次の制作期を止めない。未公開記事の本人承認待ちと件数上限は維持する。
画像の基本は実商品の公式写真とプログラムによる合成。AIによる商品外観や未確認仕様の創作で置き換えない。
待機・同一状態・件数判定・旧記録照合にはAIを呼ばない。成功結果の再利用は依存入力hashが一致する場合だけ。
Buffer経路は別のSNS対象版承認、接続確認、期間・共有API枠を満たす場合だけ使う。空キューを推定せず、
直接X投稿の停止とBuffer経由の予約を混同しない。未接続・対象期間外では予約しない。

WISEの説明artifactだけが変わり、owner原文hash・6軸・floorが不変な場合も、新しいSNS審査は
常に現policyへ束縛する。例外は固定された旧policy IDで既に本人承認済みの同一SNS revisionに限り、
投稿・Buffer予約・手動handoffでだけ互換確認できる。proposal、review、approval、revision、queueを
書き換えず、記事審査、未承認SNS、未知policy ID、本文・画像変更へ互換性を広げない。

## 記事ごとのSlackスレッド

新規記事・既存記事の改稿は、Camp Gear Labチャンネルで記事ごとに親投稿を1件作る。
準備状況、本文、画像、購入先、対象版の承認案内はその返信へ集約し、修正版でも同じ親投稿を使う。
週次・月次報告は既存の報告先へ送る。記事公開とSNS予約の承認はそれぞれのカードで受ける。

12月11日制作分は次の親投稿を使う。

- [冬用寝袋の選び方](https://w1791287674-z4l840078.slack.com/archives/C0C7LG1TQUC/p1796455071568439)
- [冬キャンプのマット](https://w1791287674-z4l840078.slack.com/archives/C0C7LG1TQUC/p1796455072584489)

macproで記事別配信を有効化し、両記事の親投稿を本番のSlackアプリで読み戻して登録した。
以降の新規カードはスラッグに対応するスレッドへ送る。初めてのスラッグでは親投稿を作成して読み戻す。
送達結果が不明な場合は親投稿を重ねて送らず、送信記録を照合する。
記事別スレッドのボタン受付は、確認済み配信記録のチャンネル・親投稿・カード・ボタンに一致する操作に限る。
台帳では本人、対象版、承認区分、期限も確認する。既存カードは送信時のスレッドで受付を継続する。

12月5日時点で両記事は承認待ちの手前にある。マットは12月11日09時（JST）の通常企画で扱う。
本人指定の候補は一次資料・検索需要・重複検査を通った場合だけ通常3枠の中で優先する。
関連するコット比較ページの集計は代理指標として扱う。新規テーマ自体の検索実績にはしない。
企画は重ね敷きと高断熱マット1枚を比較し、R値・収納・幅・ズレを扱う。一次資料は
[Therm-a-Restのマットガイド](https://cascadedesigns.com/en-ca/blogs/thermarest-gear/ultimate-guide-sleeping-pads)。
図解は自社制作とし、本文の出典と既存関連記事へのリンクを検査する。商品を選ばないノウハウ案のため購入リンクは対象外。
寝袋は公開済みの選び方ガイドを更新する。NANGA 600DX・750DXの既存楽天リンクは実測で購入不可画面へ遷移したため、
今回の改稿候補から外す。Amazonでは各グレー・レギュラーの商品ページへ到達した。
600DXの既存画像は通常品と直営店限定品の区別、750DXの既存画像は販売先の型番との一致が未確定。
[NANGAの製品カタログ](https://nanga.jp/-/wp-content/uploads/2026/03/NANGA26SS.pdf#page=45)は世代の識別に使う。
差し替えはイスカ エアドライト670 タン（151614）を第一候補として記録した。
[公式仕様](https://www.isuka.co.jp/products/lineup/product.php?seq=234)と
[楽天](https://item.rakuten.co.jp/reweb/isu151614/)・[Amazon](https://www.amazon.co.jp/dp/B08HXHNL96)を照合した。
メーカー公式の主画像を照合し、楽天アフィリエイトの商品リンク作成画面に同型番用の提供画像も確認した。
リンク作成画面の紹介先IDと稼働中のCamp購入経路は異なるため、発行コードは採用せず、共通商品台帳も更新していない。
エアドライト860は楽天・Amazonの購入可能性を確認できず保留。購入確認、画像の利用条件、記事専用の商品登録を満たしてから通常改稿へ渡す。

## 2026-11-20以降の通常企画

通常制作期の調査は既存Claude callを1回だけ使い、`product`、`seasonal_problem`、`knowhow` を最大9案まで提案する。
AIへ渡す既存記事はtitle/slug/known query/excerpt/headingsの要約だけで、全既存記事indexによる重複判定はローカルで行う。
GSC/GA4はquery本文を渡さないown-site実績IDであり、市場需要やGoogle Trendsとは呼ばない。比較期が一致するGSCだけを
期間比較として扱い、ゼロ基準を無限成長へ変換しない。外部trendは未接続なら未確認のままにする。

決定論gateは最大3案を選び、ジャンルのquotaを強制しない。重複または曖昧な案は
新記事にせずprivateな既存記事更新案またはholdへ送る。3枠を満たす確認済み案がない場合は全体をholdし、追加AI callや
無限補充を行わない。共有未公開枠に空きがあれば選定3候補を保存し、空き分だけ通常jobを作成する。

### 2026-11-22の需要・重複選定改修

`search_demand.py`は保存済みGSC検索語別集計をローカルで読み、ウェア種別・ブランド・季節・悩み・意図など
管理された分類と観測数値へ投影する。検索語原文をAIへ渡さず、Google APIやAIの追加呼出しも行わない。
最大40分類、最大60商品の企画入力に抑える。検索分類は最大20件を季節・ウェア・複数ブランド比較の実測群から確保し、
残りを全体の実績上位から補う。商品入力もウェア・ブランドの選択肢が先頭件数で切り落とされるのを防ぐ。
どちらも入力の代表性を守る措置で、記事のジャンルquotaではない。
自サイトの検索表示回数と市場全体の検索ボリュームを区別し、前期の分類が欠ける場合はゼロ増加と解釈しない。

候補の対象と対応する需要根拠、季節の悩み・ウェア・ブランド比較への適合をプログラムで評価し、AIのpriorityを
最上位の選定根拠にしない。根拠の強さが同じ候補では、需要分類が裏付ける季節・ウェア・ブランド比較を優先する。
同じブランド名や無関係な人気URLだけで検索需要を裏付けたことにしない。
全既存記事の見出し・本文区間・結論・FAQはローカルで照合する。AIへは従来同等の短い要約だけを渡す。
狭い部品手入れ、洗濯表示や適合部品の確認だけで新規長文を作らず、適切な既存記事更新候補へ振り分ける。
更新先を特定できなければholdとし、対象を創作しない。

選定理由は`period-receipts`、更新候補とベース版hashは`existing-update-proposals/<period>.json`に保存する。
後者は更新企画の待ち行列であり、汎用の自動改稿consumerではない。更新本文はfresh sourceと既存revision工程を
改めて通し、本人の対象版承認後に公開する。新規週3本、予算、記事／SNS別承認、保存済み選定履歴は変更しない。

`produce`の補充は `regular_backfill.py` を使う。選定済みtheme（非商品記事の出典bindingを含む）は
`production-attempts/<period>.json` に保存し、SQLiteの `regular_selection:v1:<period>` へ固定する。
同一期の未消費候補だけを使い、job作成とslot消費を同一transactionで確定する。補充のための再調査・AI再選定はしない。
通常jobは失敗・却下済みも含め制作期3件まで。共有未公開3件には追加制作も含め、未確認のpublicationは空きと数えない。
旧失敗jobの差替え、消費済みslotの再作成、選定内容の変更は行わず、期替わりで前期の未消費候補を持ち越さない。
未照合のin_flight/unknown effectがある場合は補充を止める。旧混合receiptの復元は保存済み選定・一次情報だけを使い、不整合は照合待ちとする。
開始日時・停止flag・対象版承認・既存の工程試行数・記事／制作期予算は引き続き適用する。

期間証跡は `period-receipts/<period>.json`、既存記事更新案は
`existing-update-proposals/<period>.json`、一次情報取得証跡は `public-sources/<period>.json` にprivate保存する。
receiptは全提案のselected/rejected/update/hold理由、source ID、ジャンル別の提案・適格・選定件数と不足理由を保持する。

`productIds: []` は単独では許可にならない。非商品記事は固定一次情報URLの実取得excerpt、receipt hash、所有図解の実PNG
bytes/hash/readback、desktop/mobile表示、スポンサーCTA 0件、`generationMeta.editorialContext` とtyped
`commerceApplicability: not_applicable` が完全に束縛された場合だけ進む。merchant検査はPASSではなく
`not_applicable/not_measured` と記録する。商品を使う記事は従来の商品・画像・購入先検証を変更しない。

この変更は隔離ブランチで検証する。既存の本番設定・launchd・承認台帳を切り替える手順ではない。
停止中のCodex確認用automationを、この変更の導入やテストを理由に再開しない。

## 分担

deterministic構成では `socialGenerationEnabled`（SNS案生成）、`socialReviewEnabled`（SNS承認配信・取込）、
`socialPostingEnabled`（X投稿）を分ける。新しい前二者は未指定なら無効とし、再開範囲を明示する。
記事だけを再開する場合は三つともfalseを維持する。記事承認・公開フラグの有効化だけでSNSを進めない。

通常の開始日・件数・次工程・待機・送達・承認照合はプログラムで扱う。
企画、執筆、Gemini校正、Claude内容審査は従来のモデルと品質基準を維持する。
独立Astra審査が必要な訂正・改訂について、その審査を工程キャッシュで代用しない。
判断が必要な例外は人がCodexへ依頼する。定期的なAI診断ループは新設しない。

`executionPolicy` は明示導入する構成とし、導入準備時には停止状態を指定する。

```json
{
  "executionPolicy": {
    "mode": "deterministic",
    "suspended": true,
    "exceptions": {"autoAI": false}
  }
}
```

この断片を本番へ自動反映しない。設定がない旧構成との互換動作と、停止設定を別に扱う。
特に旧managerを無効化するだけでは従来の自動生成分岐へ戻るため、移行手順として使わない。

## 繰り返す確認の入口

[運用スキル](../skills/camp-editorial-operations/SKILL.md) を使う。
運用CLIのstatus/planは読取専用で、モデル、Slack、公開、商品サイトへ接続しない。
コマンドの詳細は `python3 scripts/editorial/operations.py --help` で確認する。
次のコマンドは状態を読むだけで、Runtimeを生成せず認証ファイルも読まない。

```bash
python3 scripts/editorial/operations.py --state-root /absolute/path/to/state status
python3 scripts/editorial/operations.py --state-root /absolute/path/to/state --config /absolute/path/to/config.json plan
```

停止した工程の再試行案は、statusの対象記事・工程・入力キーを指定して確認する。
`--execute` を付けなければ実行しない。停止設定の場合は `--execute` を付けても実行しない。

```bash
python3 scripts/editorial/operations.py --state-root /absolute/path/to/state --config /absolute/path/to/config.json --job-id ARTICLE_ID --stage polish --input-key EXACT_STAGE_KEY retry-stage
```

実行は対象と失敗根拠を確認し、停止していないことと復旧権限を確認した運用時に限る。
工程記録だけを確認するときは、既存SQLiteを指定する。

11/16追加3記事のdraft内部リンク数・文字数エラーを修正版で直す場合は、同じ引数で
`retry-corrected-stage`を使う。dry-runで旧失敗キーを確認し、本人の修正指示の範囲だけ
`--execute`する。旧失敗・usageを残したまま旧キーと新入力キーを原子的に結び、
初回＋修正1回の残り1試行だけを引き継ぐ。未知結果、既使用の修正枠、別記事・別batchは拒否する。
既存のsource/画像/購入先/表示/Gemini/Claude審査と同じ記事・週・batch予算を通す。
Slack送達は承認ではなく、公開とSNS予約はそれぞれ本人の対象版承認を待つ。

11/17のプラズマ1000には、本人が今回だけ本文修正→Gemini校正→Claude審査を追加許可した。
`supplemental_review_recovery.prepare/execute`は対象job・旧artifact・schema拒否記録・許可参照・
manifestを固定し、新namespaceで各工程1試行だけ実行する。旧試行数・失敗・利用量・総予算を
保持し、未公開draft保存とSlack配信だけを許可する。中断・失敗・送達不明は照合待ちで止まり、
他の記事や通常自動化の追加リトライ権限にはしない。

```bash
python3 scripts/editorial/stage_journal.py /absolute/path/to/ledger.sqlite3
python3 scripts/editorial/stage_journal.py /absolute/path/to/ledger.sqlite3 --job-id ARTICLE_ID
```

原稿・APIキー・認証設定・Slackのnonceは表示しない。欠測を成功やゼロに置き換えない。
診断のためにRuntime.tick、produce、外部モデルや投稿コマンドを実行しない。

## 工程記録と再利用

SQLiteの既存meta/eventsへ、記事・工程・入力と依存資料のハッシュ・状態を記録する。
成功出力は同じprivate台帳へ保存し、読取用statusでは本文を出さない。
AI呼出し前に予約を保存し、正常完了後に出力ハッシュを保存する。

- 同じ入力・依存資料・モデル経路・スキーマの成功結果だけを再利用する。
- 公式情報・画像・購入先の現在確認と、PC/スマホの表示検査は再利用で省略しない。
- 本文、商品条件、画像、リンク、品質基準などが変われば、影響する工程を再実施する。
- 表示内容が変わった版に旧本人承認を移さない。記事とSNSの承認は引き続き別々。
- 過去の原稿から工程成功を推定して埋めない。既存の失敗・承認・予算・送達記録を保持する。

## 失敗と再試行

文字数不足の補正は、Claudeから挿入位置と追加文だけを受け取り、プログラムで元本文へ
適用する。元の文・数字・リンク・見出しを言い換えず、追加文にも保護対象を増やさない。
挿入後は従来の文字数・構造・根拠・保存検査をすべて通し、失敗しても第3の自動要求は行わない。
保存済みの不合格出力を使った限定復旧は、本人指定の対象と工程だけに固定する。
元の不合格を合格へ書き換えず、今回の許可・修正内容・依存hashを別receiptへ残す。

既存記事改訂の既知のdraft文字数違反にも、運用CLIの`retry-corrected-stage`を使える。
対象job・旧失敗keyを明示し、残り1回を継承する。新規の試行枠は作らず、公開中の記事と
商品のベース版、改訂context、最新の公式情報・画像・購入先を再照合する。
モデル呼出し前の停止と、実際の未知結果・試行消費を区別して受領情報を保存する。

焚き火台改訂`revision-752f932fa6927ba5852ada4e`のAmazon NA証拠欠落だけは、
`operations.py resume-revision-review-after-purchase-na`でmetadata-onlyの最終審査を一度だけ継続できる。
`--job-id`、型付きNA配列の`--purchase-na-json`、今回の指示参照`--operator-reference`を指定し、
既定はdry-run、実行は`--execute`でruntime.flock内に限定する。固定source／成功済みdraft2/2・polish1/2の
キーとpayload SHA、旧失敗lineage、未開始final、fresh sourceと公開ベースCASを再照合する。
本文・brief・商品・画像・出典は保持し、明示NAだけを検証して別receiptへ旧成功とfresh proofを結ぶ。
NAは「今回の検証済みAmazonリンクなし」を示し、欠品・販売終了の証拠にはしない。
writer／polishの再呼出し、旧キャッシュ依存の偽装、試行・32calls/記事・128calls/期間予算の初期化は禁止。
通常の構造・表示・医療表現・Claude最終審査・独立レビューを通し、記事／SNS承認は別途本人が行う。
claim後の失敗・unknownは再開せず照合待ち。今後の必要販路欠落は既存display gate後、writer前に
型付きNAの対象・代替販路・理由・確認者・6時間以内の鮮度を検査し、不足ならモデルを呼ばず保留する。

2026-11-23のMontbell中心への再選定は`supplemental_reselection.prepare/apply`の限定operator APIを使う。
`prepare(runtime, new_manifest_path, actor, evidence)`は読取専用で、本人指示と既存
`research/winter-depth-20261123-reselection/owner-skin-hold.json`、新旧manifestのSHAを固定する。
同じwinter-depth batch・notBefore・3slot・batch96を維持し、新3テーマ確定と差替slot2のsource-readyを必須とする。
未制作slot1／3は証拠待ちを許し、通常producerが各枠のfresh sourceを確認してから進める。
`apply(runtime, plan)`はruntime.flock内で再照合し、旧skinをrejected／decidedのまま別IDのslot2候補を作る。
Supabaseの旧不可視draft・旧job・決定・usageを変更せず、今回のskin ID／batch／slot2に束縛したreceiptだけを
現行3slot集計へ反映する。他のrejectedを一般除外しない。holdは旧版の制作・再承認・送達・公開・SNSを拒否する。
新slot2は旧skin予算IDを継承し、article32・batch96・period128・pending3を保持する。
実API量／費用のreportは新job帰属を保ち、共有article32残量は旧消費込みと明示する。累積・増分を混同しない。
候補未確定の適用・有料制作・公開／SNSの本人承認の代行には使わない。

明示した`selectionReason`の`/articles/slug`は最大3件を実在published・同category・非自己参照へ厳密照合し、
既存記事要約5件の中で優先する。対象欠落・曖昧・非canonicalはwriter前に保留し、writerの未知リンク検査は維持する。
今回の置換slot2の既知リンク違反は、reselection receiptのexact新job・draft失敗1/2だけcorrected retry対象にできる。
保存済みOpus出力がある`article-42e59288744a55545f896d2d`は`operations.py retry-saved-reselection-draft`を優先する。
対象job・draft・旧input keyを明示し、既定dry-run、実行は`--execute`。固定response／artifact SHAと旧sourceを保存し、
fresh sourceの差分はnavigation要約と既知確認時刻だけに限定して現validatorを全適用する。
article／briefは変更せず、子stage2/2へ`savedOutputLocalRevalidation`のusage_referenceを残す。
writer APIは呼ばず、旧paid usageを新呼出しとして複製しない。Gemini／Claude最終審査と共有予算・本人承認は通常経路。
source drift・未知結果・上限到達は保留し、receiptの削除や新キーでの枠作成は行わない。

同じ入力で失敗した工程を通常のtickで繰り返さない。既知の失敗のみ、対象を限定した
明示的な再試行を初回に加えて1回まで許す。上限到達後は停止理由を報告する。
途中停止・結果不明・壊れた記録は照合待ちとし、入力変更でも迂回しない。

この上限は工程の実行回数であり、providerへのHTTP要求数ではない。
既存の執筆内の文字数補修、通信エラー処理がある場合、その実測応答を別に数える。
応答が得られず利用量が取得できなかった呼出しを「AI呼出しなし」と報告しない。

公開・X投稿・Slack送達には従来のeffect/delivery記録を使う。
工程記録のretryやキャッシュを使って、それらを再投稿・再送しない。
記録の削除や直接SQL更新で復旧せず、結果不明の実行は根拠を確認して照合する。

## オフライン検証

```bash
python3 -m unittest discover -s scripts/editorial -p 'test_stage_journal.py'
python3 -m unittest discover -s scripts/editorial -p 'test_dispatcher.py'
python3 -m unittest discover -s scripts/editorial -p 'test_*.py'
```

実モデル・実Slack送信・実公開は使わず、合成台帳と偽の接続先で確認する。
変化なし/承認待ち/停止時の外部呼出しゼロ、表示失敗からの再開、入力変更による無効化、
旧版承認の拒否、結果不明の公開・投稿の重複防止を確認する。
公開後の検査とインデックス追跡は、既存テストと版別受領情報の契約を維持する。

## 再開前の作業

1. 未コミットの安全訂正・表示制御・承認処理との統合を確認し、組合せテストを通す。
2. 対象Macの隔離コピーで同じ検証を行い、本番未反映とコード同期を区別する。
3. 本番の停止/有効フラグ、既存の結果不明effect、単一runner、モデル設定を限定確認する。
4. 本人が再開を指示した範囲だけ設定を切り替える。確認用heartbeatの復活は前提にしない。
5. 最初の実制作は従来の全品質ゲートを通し、記事公開・SNS投稿はそれぞれ本人承認を待つ。

オフラインテスト成功は、実認証・実モデル・実送達・実公開の成功証明ではない。

## 2026-11-14 停止配備

実行ブランチは `codex/camp-editorial-slack-20261103`。両Macの既存変更を保存コミットし、
その両方と deterministic 実装を統合する。Webサイト main の配備とは別。

停止時は executionPolicy.suspended=true、exceptions.autoAI=false、editorialManager.enabled=false。
generation/publication/socialPosting/reports/postPublicationAudit/indexTracking/
catalogCorrectionsPublication の各Enabledはfalse。launchdとCodex確認automationも再開しない。

再開時は本人が指定した範囲の認証と未解決記録を確認する。公開を許可する前に
postPublicationAuditEnabled と indexTrackingEnabled を必ず復元し、制作・公開・SNS・報告の
各フラグは許可範囲だけ戻す。旧AI managerは無効を保ち、単一runnerの停止を最後に解除する。
公開後検査の停止中を「品質確認の成功」とは扱わない。通常進行のAI削減量は実稼働前には未測定。

記録棚卸しは `operations.py --state-root <absolute-root> records`。SQLiteは読取専用、
既知の構造化受領情報だけを使い、モデル・環境ファイル・外部APIを呼ばない。
出力で成功判定できないものは照合待ちとし、履歴や予算を初期化しない。

停止後も、停止前に発動済みのモデル応答と利用量の受領証跡は保存する。
結果保全は新規実行の許可ではなく、次のモデル呼出し・公開・送信は停止判定で拒否する。

## 2026-11-14 監査と商品同一性の限定修正

本人指定により今回の実装はCodexと独立レビューで行う。既存の制作・校正・審査モデルは変更しない。
公開GETは同一監査内で最大4並列、取得応答の保持は合計64MiBまで。150秒の内部期限と
180秒の親プロセス上限を維持する。期限到達時には確認済みの失敗・成功を保持し、
残りをunverifiedとして記録する。結果はstdoutへ即時flushし、子の終了待ちで失わない。

制作前と公開後はmerchant_identityの共通判定を使用する。誤型番・付属品だけの購入先は
failed、情報不足・型式やサイズの競合はunverifiedとして停止する。ブランドの明示aliasと
区切りだけを正規化し、店舗名内の英字部分一致やアクセサリーセットを本体根拠にしない。
既存固定商品のprimary-node検証を公開後にも適用するが、誤型番・付属品の拒否は上書きしない。
公式情報・画像SHA・紹介先・遷移先・PC/スマホ表示の検査は省略しない。

新しい読取専用の実測結果はprivate deployments受領情報へ保存する。過去の監査失敗・
自動再確認3回の履歴や予算は消去しない。未確定なリンクを別候補へ自動交換せず、
内容や購入先が変わる場合は新しい対象版として審査し本人の記事承認を受ける。
SNS変更には別の本人承認を必要とする。実行設定の停止は維持する。
楽天の中継は観測済みtransition.afl.rakuten.co.jpだけをexact-hostで追加する。
紹介先ID、HTTPS、DNS固定、最終itemのhost/path/pc一致は維持し、サブドメインへ広げない。

## 本人指定の限定手動修正（2026-11-15）

本人が対象記事の修正・Slack配信を明示した場合に限り、manual_review.ManualReviewを使う。
通常Runtimeの停止は維持し、設定・スケジュール・常駐runnerを変更しない。
対象はarticle-005/article-024の再改訂と、既存M-8249/UK-4004のSNS確認だけ。
元configのdigestをguardごとに確認し、publisher・tick・consume・SNS投稿は拒否する。
操作側はruntime.flockを保持し、既存_make_articleのsource・画像・Gemini・最終審査を通す。
改訂の配信は独立Astra審査後、本人の対象版承認を待つ。承認記録の作成には使わない。

購入先のNA証跡引き渡しだけで構造検査が停止した対象改訂は、complete_reviewで
成功済みwriter/Geminiの入力キー・出力hash・保存artifactを照合して最終QAへ渡せる。
現在のlive baseline/product CAS、6時間以内のsource/NA証拠、本文保全を再確認し、
通常と同じ画像・表示・医療表現・Claude最終審査を通す。旧モデル記録を書き換えず、
未知の実行結果や旧承認を再利用しない。呼出側はruntime.flockを保持する。

過去の改訂が本人承認済み・公開readback確認済み・未知effectなしの場合だけ、
現在のlive baseを照合して次の改訂jobを別IDで作成できる。版順は公開更新日時で一意に決める。
古いjob・審査・承認・配信・失敗履歴を消去せず、新jobの本人承認は空から始める。

### 2026-11-20の追加ウェア2件の限定復旧
本人がジオライン・シャミースの追加修正と再審査を許可した場合だけ、`supplemental_pair_recovery.py`の固定2件のprepare/executeを使う。
対象版・旧失敗・新しい一次証拠・執筆仕様・本人許可をmanifestで固定し、記事別の永続claimと各工程1試行で通常の本文修正→Gemini→Claude審査→Slack配信を行う。
旧失敗・試行数・使用量・プラズマの許可記録は保持し、記事32回・週128回・追加3件96回の予算を変更しない。未知結果は再実行せず照合する。
公開・SNS承認・予約には使わない。金曜9時前の予算計上は直前の有効制作週を引き継ぎ、通常制作の開始日時と未公開3件上限は変更しない。
同日の追加再構成許可は固定`source_only`枠として別claimに結び、前回の実失敗と旧artifactを照合したうえで各工程1回だけ実行する。旧本文・旧ブリーフはモデル入力に含めず、新しい一次根拠と執筆仕様だけを渡す。
モンベル1107704・1114881の追加根拠は、商品同一性を確認済みの公式ページの「詳細情報」内の許可された見出しだけから取得する。別商品・画像内文字・関連商品・価格在庫は取り込まず、出典とhashを記録し、メーカーの説明として扱う。
本文の楽天・Amazon購入リンクは商品カードと別に、選択商品の正規アフィリエイトURLとの完全一致を確認する。通常・参照形式のMarkdownリンクとGFM自動リンクを執筆直後と最終構造検査で確認し、裸の商品URL・別商品・異なる紹介タグは本文を変更せず拒否する。情報用ヘルプや出典metadata、コード・画像のURLとは区別する。

## 本人指定の限定手動公開（2026-11-15）

通常停止のまま対象版の公開を本人が明示した場合だけ、manual_publicationを使う。
対象は上記005/024の固定job・revision・Slackカード。署名検証済み受信spoolの
該当記事承認だけを既存Ledger.decideで照合し、SNS承認など別イベントは消費しない。
runtime.flockを保持し、既存publish-revisionのCAS・公開lease・画像検証・readbackを通す。
不明な公開effectは再実行せず照合する。公開後は同じ対象版の既存監査を実施し、
版別受領情報に保存する。通常config、launchd、制作・X投稿は有効化しない。

承認済みの購入先非表示は、対象版のNA証拠、公開画面の全商品表示箇所、
削除前URLと未承認購入URLの不在、別の承認済み購入先の可視クリックを両画面で照合する。
空URLやNAラベルだけでは監査成功にせず、曖昧な商品対応は確認不能とする。
公開後のNAは非表示の承認記録であり、現在の欠品・販売終了の証拠とは扱わない。

## トークン予算の実装計画（2026-11-15・停止状態で導入）

本人が承認した重複入力削減と記事／制作週の予算制限を実装する。
工程・品質基準・モデル・本人の二段階承認・制作枠は変更しない。

1. 入力の完全一致する重複を参照化する。原文・数値・URL・条件を削除せず、復元一致と通信量を検証する。
2. SQLiteにAPI送信前の予算予約を保存する。同じ公開URL・同じ制作週の記事予算と制作週全体へ呼出し・入力・出力を同時計上し、再起動や入力変更でリセットしない。翌週の更新は新しい制作週の枠で扱い、履歴は保持する。
3. 実usageがあれば予約と照合し、取得不能・結果不明は保守的な予約量を残す。推定量を実測や実請求と表示しない。
4. 75%で警告、上限前で工程を保留。記事単位32送信・入力200万／出力262,144、制作週128送信・入力800万／出力1,048,576を初期値とする。送信前入力見積りはUTF-8バイト数を保守的上界に使い、実usage取得後に照合する。1回の出力上限16,384・180秒は維持する。
5. 上限を理由に事実確認・最終審査・本人承認を省略しない。保留時の再評価は利用実績と残工程を調べてから行い、自動増枠や無限再試行をしない。
6. 上限境界・並行予約・入力変更・翌週・不明結果・Slack重複防止・停止状態をテストし、停止配備する。実運転の品質や費用改善率は再開後の確認事項とする。

### 予算到達時の再検証

通知には対象記事・制作週・上限の種類・判定量を表示する。75%の警告は処理を省略する指示ではない。
上限で保留した場合は、まず入力重複、API混雑、失敗／結果不明、工程の入力変更と残工程を確認する。
不明usageは0にせず予約量を維持し、送達不明は盲目的に再通知しない。
正当な記事の分量で枠が不足した場合は、実測と残工程を根拠に設定上限を再評価する。
カウンタ削除や別記事IDで迂回せず、既存の限定再試行と品質・本人承認ゲートを維持する。
保存された利用量はAPIの報告値、予約はUTF-8送信バイト数による保守的見積りであり、金額／実請求ではない。
記事への帰属が残っていない旧利用記録は、記事へ推測配賦せず制作週全体へ計上し、欠測を明示する。
定期監視・週次月次レポート・公開後監査・GSC確認はこの変更でもAI呼出しを増やさない。

## 記事系の再開とタスク費用報告（2026-11-15）

本人の再開指示により、記事制作・記事本人承認の取込・承認版公開・公開後監査・インデックス追跡・既存報告だけを再開する。
SNS生成、SNS承認の配信／取込、X投稿、旧manager／SEO AI監視は停止を維持する。
単一の既存 `com.naohide.camp-slack-review` をGUI launchdで5分間隔に戻し、制作枠は金曜09時JSTのまま変更しない。

次の2026-11-20制作期は、既存runner内の `production_verification` で3記事の審査・Gemini校正・対象版Slack送達を照合する。
配信partsのscopeとdeliveredイベントがrequest・記事版・カードへ結び付いた場合だけ到達報告する。
確認のための別AI監視やCodex heartbeatは作らない。送達不明は再送せず照合待ちとし、制作エラーは既存attention通知で扱う。

週次／月次と到達報告には、このCampタスクのモデル別・工程別API token、既知の実請求、実測費用、公式現行単価による概算、欠測、予算使用率・残量を区別して載せる。
サブスクAPIクレジットの適用、契約額、請求額が未取得なら実消費率を捏造しない。APIのtoken数をChatGPT枠の%へ直接換算しない。
アカウント全体の使用率は、このタスクの使用率の代用にしない。

CodexについてはAirで登録した当該チャットと、その実際の子agentの数値メタデータだけを1時間間隔で読み、macproへ集計スナップショットを渡す。
生セッションログ・認証ファイルは読まない。親子の集計重複が不明なため合算せず、ローカルcounterと課金tokenを区別する。
制作週内の初回計測をbaselineとし、以降の差分を部分期間として報告する。初回より前の週次消費を0にせず、counter減少や古いsnapshotは未確認とする。
このcollectorはAIを呼ばず、制作・公開・Slack承認・X投稿を実行しない。

再開時にAirでロードが残っていた旧 `com.outdoor-affiliate.article-daily` と `com.outdoor-affiliate.link-fix` は、
新しい本人対象版承認・購入先検査・予算制御を迂回する並行書込を避けるため停止する。元コード・データは保持する。
macproの編集runnerだけを制作・公開・訂正の実行主体とし、旧日次publisher／旧リンク自動書換えは復活させない。

## 11/20制作期の到達確認と中断報告

3記事の現行版が品質審査・Slack送達を通過した時も、このCampタスクの利用量・概算費用・予算残量を一度だけ報告する。
記事公開は記事対象版承認後、Buffer予約は別のSNS本文・画像対象版承認後とし、予約後はX実投稿・記事リンク返信まで既存runnerで照合する。
到達報告も実際の送信本文・費用・本文hashを受領情報に保持する。直接X投稿の停止と承認後のBuffer予約を混同しない。

11/20 09時JST以降、対象期の記事のsource・画像／購入先・モデル・表示検査・配信で保留した場合、
停止ゲートと観測時刻、根本原因の確定／未確定、確認する証跡と次の対応、このCampタスクの利用量・概算費用・予算残量をSlackへ報告する。
候補作成前の調査停止も対象。ただし後の制作週のjobなしエラーを11/20へ誤帰属させない。
正常な本人承認待ちは異常扱いしない。上限は自動変更せず、品質審査・本人承認を省略しない。
予算停止は既存の予算通知へ費用を添え、その他の停止は版／工程／入力を結び付けた追加receiptで一度だけ報告する。
通知した費用・対応案・本文hashと送達結果を保存し、同じ停止の再通知・送達不明時の盲目的再送をしない。
停止理由・試行回数・承認・記事本文は変更しない。

この通知は既存runnerの工程結果を扱う。macpro自体の停止、SSH／ネットワーク断、runner起動不能、Slackサービス不能を
別ホストから即時検知・通知する仕組みは未接続であり、これらを通知済み・成功とみなさない。

## GA4・GSCの日次更新と企画への接続

日次指標の取得は既存編集runnerのプログラムで行い、旧SEO supervisorやAI managerは再開しない。
`dailyMetricsEnabled: true` の場合、JSTの08時以降に当日の収集を一度実行し、金曜09時の企画より先に処理する。
GSCの確定済み直近28日と前28日、同じ日付範囲のGA4を取得する。取得日とデータ対象期間は区別し、
GSCのPT日付とGA4のプロパティのタイムゾーンの差、記事入口のみの取得、収益未接続はそのまま明記する。
Google APIの読み取りだけを使い、モデル、記事変更、公開、SNS承認、X・Buffer投稿は呼び出さない。

当日の実取得・期間・必要な両指標の検証に通った場合だけ、正本の `metrics/latest.json` を置き換える。
失敗時は最後の正常データを保持し、取得時刻だけを新しくしない。失敗・実行結果不明を自動で繰り返さず、次のJST日付で再評価する。
日次更新が有効な場合、新規の企画調査は当日の正常取得を確認してから始める。取得できなければ保留し、
制作週の調査済みマーカーやAI利用枠を消費しない。すでに制作中の記事や、本人承認済みの記事公開を巻き添えで止めない。
正常データは既存Analyticsを通して企画入力と既存記事改善候補へ渡し、クリックを購入実績として扱わない。

旧報告の送達は、対象チャンネル・スレッド・bot・本文・保存済み受領情報を照合する。
証拠不足は未確認とし、古い本文の再生成や再送、元の失敗記録の削除で解消したことにしない。
照合済みの分割送達は `report-reconciliations/<種別>/<期間>.json` に追記し、元の報告・outbound・native読取証拠のSHAを固定する。
読み取り時にも元SHA・本文SHA・対象botとスレッドを再照合する。証拠が変わった場合は未確認へ戻し、元の `in_flight` は書き換えない。
長い状況通知は送信前にUTF-16で2600単位以下に分け、各部分の送信とreadbackが全て確認できた場合だけ全体を送達済みとする。
途中の送達が不明なら後続送信を止め、既送信部分を自動で送り直さない。本文の順序と内容は保持し、本人既読を推定しない。

## Buffer経由のSNS

公開版と公開後最終チェックを確認した記事から、既存モデル・校正・審査と記事単位／制作週単位の予算でSNS案を作る。
商品写真中心の承認対象画像を再利用し、SNSのために事実・購入条件・商品画像を新たに作り変えない。
開始制作期は `bufferSocialStartPeriod`、未完了のBuffer SNS案は最大3件。旧記事の一括再生成や旧 `auto_x` の移行は行わない。

1. SNS本文・画像・記事リンク返信・Buffer送信先・「承認後の次の空き枠」の方針をひとつの版へ固定する。
2. Slackで本文と画像を表示し、記事とは別に本人のその版への承認を受ける。既読やモデル審査を本人承認にしない。
3. 対象アカウント・接続状態・リンク短縮無効・共有API枠と重複を確認する。別の既存Buffer投稿は編集・引継ぎしない。
4. 承認後にBufferへ非公開の下書きを一度だけ作り、保存された本文・スレッド・画像の順序を照合する。
5. 一致した下書きだけを同じ内容のまま次の空き枠へ予約し、返された実際の日時をJSTでSlackへ知らせる。
6. 予定時刻以降に有限回だけ状態を確認する。予約、送信中、送信失敗、Buffer送信済み、X実投稿確認済みを区別する。
7. Xからメイン本文、投稿者、添付画像、返信本文、記事URL、返信の親IDを読む。画像はバイトSHA一致、復号RGBA画素の完全一致、または承認画像を実際のX画像のJPEG量子化・サブサンプリング設定で再符号化した結果との画素完全一致で照合する。

BufferのAPI送信成功だけではX上の本文・画像・返信まで確認したことにならない。JPEG変換を再現しても完全一致を証明できなければ
実投稿IDを保持したまま未確認として通知し、再投稿しない。承認後の本文変更、別画像への置換、時刻の固定承認への読み替えは行わない。
JPEG再現は同一寸法・不透明の承認画像に限り、実JPEGの量子化表とサブサンプリングを一度だけ使う。リサイズ、切抜き、品質値探索、近似一致は行わない。
create/editの前にintentを耐久保存し、結果不明は再実行しない。通常runnerが5分ごとに起動しても、待機中はBuffer APIを呼ばない。
Buffer APIは1案あたり最大18回・制作週あたり最大60回を保守的に予約して集計し、共有枠の残量も別に確認する。
予定時刻後の確認は30分間隔・最大3回。上限や確認不能は保留・通知とし、自動増枠や再投稿をしない。
Xへの直接投稿は `socialPostingEnabled: false` を維持し、Buffer経由の予約権限と分離する。X APIはこの経路では読み取り確認だけに使う。

Bufferキーは `bufferEnvFile` が指定するリポジトリ直下 `.env.buffer.local` のみ。既存キーを新規発行・失効・上書きしない。
専用ローカル入力画面は15分間・一度限りで、macproへSSHの標準入力で直接保存する。フォームのOrigin検証を保つため
Referrer-Policyはsame-originとし、null Originを広く許可しない。本人既読、キー更新、料金プラン変更は自動化しない。

## X告知の投稿間隔（本人指定・2026-11-22、同日追訂）

対象はX告知だけ。記事の制作枠・承認後の公開タイミングは変更しない。
同日の「1日1本・09:00」指定は、最新の本人指定「朝8時前後・昼12時台・夜19〜21時、他の投稿も含め1日最大3件」へ置き換える。
3枠は投稿の機会であり、毎日3件を埋める義務ではない。本人がSNS対象版を別承認した告知だけを、空いている枠へ入れる。
本文・画像SHA・画像順序・記事URL返信・対象アカウント・`next_available_slot` 方針を維持し、記事承認をSNS承認に流用しない。
記事URL返信は同じ承認済みスレッド内に続け、別の親投稿として計数しない。

Bufferの `camp_gear_lab` の候補枠はAsia/Tokyo。曜日別に時刻をずらす（週ごとの新規乱数生成ではない）。

|曜日|朝|昼|夜|
|---|---|---|---|
|月|08:07|12:17|19:17|
|火|07:56|12:32|20:11|
|水|08:13|12:08|19:43|
|木|08:04|12:41|20:29|
|金|07:51|12:26|19:56|
|土|08:19|12:12|20:07|
|日|08:09|12:23|20:37|

通常は `addToQueue` / `schedulingType: automatic` を使う。個別時刻指定やShare Nowへ切り替えて上限を迂回しない。
`buffer.dailyRootLimit=3` の決定的な予約前確認は、Xの対象アカウントの当日親投稿と、作成日で絞らないBuffer予約を確認する。
取得が不完全・認証不明・日時不明なら成功扱いせず保留する。満杯の日は承認済み内容を変えず次の日へ繰り越す。
`minimumRootGapMinutes=120` とし、他の親投稿・予約の前後2時間に重なる候補枠を避ける。直近90秒以内の投稿枠へ予約して、検証・下書き戻し前に送信されることも避ける。
待機中は再確認予定時刻まで外部APIを呼ばず、AIによる定期監視を追加しない。18 Buffer requests/投稿・60/制作週と既存の投稿後有限確認枠を維持する。
予約後の実際のJST日も照合し、満杯の日時へ割り当てられた場合は同じ投稿IDを下書きへ戻して内容とstatusを再読取する。`saveToDraft` の意味は[Buffer公式EditPostInput](https://developers.buffer.com/types/EditPostInput.html)に従う。結果不明なら再送せず照合待ちとし、他者の投稿は変更しない。
別の人や仕組みが確認後に直接Xへ投稿・予約した場合まで排他的に制御できるとは扱わない。見えている実投稿・予約を照合した時点の容量確認である。

2026-11-22は08:40・09:56・10:43の3親投稿が既に確認され、変更開始時の未投稿Bufferキューは0件。
この日の4件目を追加せず、旧投稿の再作成・再投稿・既存内容変更を行わない。次の本人SNS承認後、実際の予約日時と承認版一致、
X本文・画像・対象アカウント・記事URL返信の親ID/URLを既存runnerで確認し、予約確認と実投稿確認を分けてSlackへ報告する。

2026-11-22 16:15 JSTの本番read-only確認で、対象アカウント・Asia/Tokyo・7日各3枠（21枠）・当日親投稿3件・未投稿キュー0件を照合した。
設定変更は `buffer.dailyRootLimit=3` と `buffer.minimumRootGapMinutes=120` だけで、記事制作・記事公開・承認・直接X停止の設定は不変。
コードは両Macで `9436dcb` を確認。AirのPython全1,550件、本番機のBuffer関連111件、X取得12件＋既存画像描画8件は成功した。
AirのNode広域試験は200件成功・6件skip・既存画像描画1ファイル未完了のため停止し、同じ画像描画試験は本番機で8件成功した。未完了を成功へ書き換えていない。
この変更で新しい投稿・承認・予約は作っておらず、次のSNS本人承認後の新方針での予約・X実投稿は未確認。
運用変更のSlack通知は `1795331844.674569` を実readbackで送達確認済み、本人既読は未確認。

## Bufferキーの本人更新手順
更新用のread-only照合・一度限り入力・原子的差替え経路は実装済み。実行は本人がキー更新を行う回だけに限り、通常運転や接続確認では起動しない。
11/28失効表示に備え11/26 JSTまでの切替を推奨する。再生成は旧キーを即失効させるため、同じキーを使う他の接続先も先に確認する。
切替前にCampの新規予約・API操作をローカルで静止し、既存Bufferキュー自体は停止・編集せず、投稿ID／日時／本文／画像順序・SHA／返信URLと承認版を控える。
本人はBuffer API設定の対象キーを再生成し、従来のaccount読取・posts読取／書込権限を維持し、新しいキーを専用ローカル更新画面にのみ入力する。
初回登録は従来どおり `buffer_connection_setup.py` の既定モードを使い、既存ファイルを上書きしない。更新時だけ
`python3 scripts/editorial/buffer_connection_setup.py --rotate --host macpro` を使う。この機能を起動しただけでは更新せず、URL表示前に
macproの `runtime.flock` を取得し、旧キーで対象organization／channel／X accountと、全draft・scheduled・sending（最大100件、次ページなし）を
read-only snapshotする。通常の単発投稿はthreadなしのまま照合し、本文・画像URL・thread・予約日時を変更しない。snapshot準備完了後に本人がBuffer UIで
同じキーを再生成し、表示された一度限りのlocalhost画面へ新キーを入力する。再生成前に画面を準備できなかった場合は旧snapshotを後から推定せず中止する。

候補キーではaccount readとposts readを再実行し、同じ投稿IDとpayload／日時を照合する。posts writeはread-only APIでは証明できないため、Buffer UIでの本人確認を
未証明の申告として記録し、APIで確認済みとは表示しない。snapshot後に状態がsendingへ変化した場合、またはscheduled／sendingがsentへ進んだ場合、同じX実投稿のnative readbackまでその場で証明できなければ
資格情報を差し替えず手動照合へ保留する。再作成・再予約・queue pauseは行わない。100件超、次ページあり、結果不明、別account、payload差分は一度で保留し、自動再試行しない。

照合成功時だけ、候補キーを同一directoryの0600 staging inodeへfsyncして `.env.buffer.local` へ原子的renameする。これは原子的差替えに必要な短命candidateであり、
旧キーbackupは作らず、失敗時はstagingを削除する。キーはlocalhost／SSHの標準入力／remote process memory／最終credential file以外へ出力せず、引数・ログへ含めない。
差替え直前に旧credential fileのdevice／inode／content SHAを再確認し、非秘密の0600 effect markerをinflightで耐久保存する。候補検証結果不明、inflight、差替え結果不明は
次の更新準備を停止して手動照合し、キー入力やAPI照合を自動再試行しない。成功時だけ同じmarkerをverifiedへ進める。
記事承認、SNS承認、ledger、Buffer journal、投稿、queue、設定flagは変更しない。キー再生成で影響するCamp以外の利用先は自動検出できないため、更新前に本人が別consumerを確認する。
更新では資格情報だけを差し替え、投稿・予約時刻・本文・画像・承認・試行／予算記録・投稿journalを変更しない。キー再生成を承認に読み替えない。
接続先と権限を確認し、同じ投稿IDの予約・本文・画像・返信URLを読取照合する。切替中に正常送信された投稿はX証跡で照合し、予約へ戻したり再作成しない。
不一致・結果不明は当該操作を保留してSlack報告し、盲目的なcreate/edit再送や予約の作り直しをしない。本人操作は認証とキー入力のみ、照合はCodexが担当する。
