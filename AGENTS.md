<!-- BEGIN:nextjs-agent-rules -->
# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code. Heed deprecation notices.
<!-- END:nextjs-agent-rules -->

## Camp編集のBuffer接続

- Bufferの資格情報はホストローカルの編集設定 `bufferEnvFile` が指定する、このリポジトリ直下の `.env.buffer.local` のみを使う。
- キー名は `BUFFER_API_KEY`。ファイルは0600・Git対象外とし、別プロジェクトの資格情報探索、チャット表示、ログ出力、同期をしない。
- 初回接続は `scripts/editorial/buffer_connection_setup.py` の一度限りのローカル入力画面を使い、既存キーを上書きしない。本人が更新を指定した場合だけ `--rotate` で更新前snapshotと新キー検証を通した原子的差替えを行う。キー再生成は本人操作とし、失効・発行・プラン変更を自動実行しない。
- Bufferの予約と実際のX投稿は区別する。記事承認とSNS対象版承認は別で、以前の直接X投稿承認をBufferに流用しない。

## Slackの本人向け通知（2026-11-28）

- 本人に判断・操作が必要なら、その種類、対象、確認リンク、操作を1〜3行（本文は原則120字以内、リンクURLを除く）で示す。制作の進捗スレッドに埋めず、判断の入口をチャンネルの新規投稿で1件だけ案内する。既に見つけやすい新規カードがある場合は別の案内を足さない。
- 記事は既存の対象版カードの「公開する」「修正を依頼」「保留」を使う。カードとボタンの置き場所・紐付け・承認方式は変更しない。案内例：『【公開するか判断】シェル比較。本文・図解を確認し、承認カードの「公開する」を押してください。』確認先は実物へのリンクにする。記事公開とSNS予約は別々の承認。
- カードを送った後、同じ承認待ちを知らせる追加の進捗報告は送らない。トークン・API呼出回数・予算残・検査数・再試行履歴は作業記録に残し、本人が求めた場合または費用判断が必要な場合にのみ短く出す。本人の対応が不要な内部処理は通知しない。

- 定期タスクのメッセージでは、内部コード、記事・工程ID、トークンと呼出回数、予算明細を表示しない。詳細は作業記録に保存する。SNSの結果照合など本人に依頼がない保留は内部記録に止め、確認前の再送はしない。費用が判断に必要なときだけ、何の判断が必要かと概算合計を短く伝える。
