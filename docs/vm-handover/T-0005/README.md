# Camp Gear Lab 画像照合とMac runner組み込み仕様

本番閾値は未採用。ローカルファイル専用で、通信・台帳更新機能はない。Python 3.12.3 と requirements.txt の組合せで検証した。Macでは専用環境で以下を実行する。

```sh
python3 -m pip install -r requirements.txt
python3 -B test_verify.py
python3 verify.py measure approved.png delivered.jpg
```

## 送信前の必須条件

runnerは承認時に保存したSHA-256、承認PNGの実バイト列、Bufferに渡すファイルまたはURLから送信直前に取得した実バイト列のSHA-256を比較する。3値一致のみ送信前検査を通す。欠損・不一致は送信停止。URLは内容を固定し、送信前の検査記録を投稿単位で保存する。過去分は当時の証跡を使う。現在の再取得値や承認SHAを送信前SHAに代入しない。BufferからXへの個別送信ハッシュは取得不能。

## 較正と採用判断

Mac側で保留3投稿の対応を台帳・目視で独立に確認し、各承認PNGとX配信の原寸JPEGを正例とする。別の内容を持つ同寸法の画像を取り違えた負例を最低3組用意する。同寸法なら全交差6組を使い、同じテンプレートで別商品・別文言の例も追加する。ペアの意味や出所はツールでは検証できない。画像やラベルの根拠が不確かなら採用不可。

pairs.json の例。相対パスはJSONのあるディレクトリ基準。

```json
{
  "positive": [["a.png","a.jpg"],["b.png","b.jpg"],["c.png","c.jpg"]],
  "negative": [["a.png","b.jpg"],["a.png","c.jpg"],["b.png","a.jpg"],
               ["b.png","c.jpg"],["c.png","a.jpg"],["c.png","b.jpg"]]
}
```

```sh
python3 verify.py calibrate pairs.json > candidate.json
```

- cgl-rgb-ssim8-v1 はデコードしたRGBをリサイズせず、重ならない8×8画素単位で各色のSSIMを計算する。端は端画素を複製。母分散・母共分散、C1=2.55²、C2=7.65²。全ブロック・全色の平均を小数9桁に丸める。上限1。透明画素、複数フレーム、要回転、2000万画素超は対象外。
- 正例は各側でファイルSHAが異なる3組。全ペアのSHAの組が一意で、各ペアが同寸法であること。出力の positive / negative は入力順の測定記録。positive_min を P、negative_max を N、gap を P−N とする。
- P≥0.95 かつ gap≥0.10 のときだけ CANDIDATE。threshold = max(0.95, (P+N)/2) を小数9桁に丸める。0.10は中点の両側に0.05の余裕を設ける設計値。0.95は低類似度での合格を防ぐ仮の下限。どちらも実配信での精度保証はない。REJECT は採用不可で threshold は null。異常終了時も採用不可。現行基準と保留を維持し、合格のために例を除外しない。
- 正例3件は独立した精度評価には使えない。局所的な文字差を見逃す可能性がある。類似構図や訂正文は目視も行う。採用時は実データの候補JSONとペア対応表を保存し、確認済みJSONの生バイトSHA-256をrunner設定に別途固定する。テスト結果の転用は禁止。判定時に候補から固定値を作り直さない。方式・定数変更時は版を更新し、環境変更時も再較正する。

## 送信後の呼び出しと記録

```sh
python3 verify.py verify approved.png delivered.jpg "$BUFFER_PRE_SHA256" candidate.json "$PINNED_POLICY_SHA256"
```

SHAは小文字16進64桁。標準出力はJSON 1件。終了0の MEASURED は計測のみ、CANDIDATE は較正候補のみ。verify の終了0かつ IMAGE_PASS の場合に限り画像条件を満たす。終了1は HOLD または REJECT、終了2は入力・処理エラー。JSON欠落、未知の状態、異常終了も保留。runnerは投稿アカウント・本文・記事リンク返信・全添付の順序と件数の一致も別途必須とする。自動再送や予約変更は行わない。

runnerは投稿ID、添付順、時刻、承認時SHA、送信前証跡、他条件の結果とともに以下を保存する。欠損項目はnullとし、理由を残す。認証情報や署名付きURLは記録しない。

| JSONキー | 内容 |
|---|---|
| approved.sha256 / buffer_pre_sha256 / pre_match | 承認PNG実測値、Buffer送信前記録値、一致判定 |
| approved.size / x.size / dimensions_match | 幅・高さの順の画素数と一致判定 |
| approved.format / x.format / x.sha256 | 実形式と配信ファイルの識別用SHA |
| score / threshold | 実測値と合格下限。寸法差があればスコアはnull |
| version / policy_sha256 | 判定基準版と使用した較正JSONのSHA |
| status / reason | 結果と理由。失敗時は終了コードも記録 |
