# fuin 日本語ガイド

fuin は Android の APK をパックし、ビルドごとの情報を保存するツールです。
Web 画面では、前回のビルドとの差分を確認したり、保管した `mapping.txt` でクラッシュログを読み解いたりできます。

![サンプルのビルド3件と保存容量を表示したWeb画面](../images/dashboard.png)

## 最初の APK を登録する

Docker と Docker Compose があれば、ホスト側に Android SDK を入れずに試せます。

```bash
git clone https://github.com/qusamulab/fuin.git
cd fuin
cp .env.example .env
```

1. `.env` の `FUIN_API_KEY` を自分で生成した長いランダムな値に置き換えます。既に設定済みの場合は既存の `.env` を使います。
2. `docker compose up --build` で起動します。
3. [Web 画面](http://localhost:8000) の右上に同じキーを入力し、**Save** を押します。**Connected** と表示されれば接続できています。
4. **Drop an APK here** に対象の `.apk` をドロップします。**Release checks** で署名、デバッグ設定、SDK、前回からの変更を確認します。
5. 対象ファイルを確認して **Pack APK** を押します。完了したら **Download packed APK** で保存します。

API キーはブラウザに保存されます。共用端末では作業後にキー欄を空にして **Save** を押してください。

!!! warning "配布する前に"

    署名設定が不足すると、fuin は一時的なデバッグ鍵を使います。
    配布用の署名は[設定一覧](../reference/configuration.md#signing)を確認してください。
    Docker ではキーストアを読み取り専用でマウントし、コンテナ内のファイルパスを指定します。
    最後に配布する APK の署名と実機での起動を確認してください。

## 前回から何が変わったか調べる

**Packed Apps** でパッケージ名を検索します。古いビルドで **Compare**、新しいビルドで **Compare to** を押します。
比較元は検索やページ移動の後も残ります。別のアプリを比較するときは **Clear** を押してください。

![入力APKのサイズ、対象API、追加権限の比較](../images/comparison.png)

この例では、バージョン 1.3.0 で入力 APK が 11.03% 大きくなり、対象 API が 34 から 35 に上がり、カメラ権限が追加されています。
カメラ権限を使う変更があったか、サイズ増加が想定内かを確認できます。

| 表示箇所 | 何を比較・集計するか |
|---|---|
| **Release checks** | アップロードした入力 APK と、同じパッケージの直近の入力 APK |
| **Compare builds** | 自分で選んだ 2 件の入力 APK。取得できなかった項目は「—」で表示 |
| **Pack Report** | 1 回の処理でのパック前後の変化 |
| **Storage** | 保存中の出力 APK とマッピングの合計。複数のビルドが同じファイルを参照していても 1 回だけ集計 |

### ビルドを整理する

- **Details** にある **Tags** に `release, QA` のようにカンマ区切りで入力し、**Note** に変更点を書いて **Save details** を押します。タグとメモは検索対象です。
- 星印を付けると **Favorites** で絞り込めます。保持期間は通常のビルドと同じです。
- 既定では起動時に 30 日を過ぎたビルドを削除します。自動削除を無効にする場合は `FUIN_CLEANUP_DAYS=0` を設定します。必要なマッピングは期限前に保存してください。

## CI でリリースを判定する

Web の診断は参考情報として表示され、エラーがあってもパックできます。CI では署名済みの配布ファイルに対して次のコマンドを実行します。
Java と Android Build Tools の `apksigner` が必要です。

```bash
fuin-pack check release.apk --baseline previous-release.apk \
  --min-target-sdk 35 --max-growth 10 --strict
```

`35` は指定例です。プロジェクトの要件に合わせてください。初回は `--baseline` を省略できます。

| 判定 | 主な条件 | 終了コード |
|---|---|---|
| エラー | 署名を検証できない、既知のデバッグ証明書、デバッグ有効または判定不能、対象 API の不足 | 1 |
| 警告 | 権限の追加、最小 API の引き上げや未取得、対象 API の引き下げ、サイズ増加が上限を超過 | 通常は 0、`--strict` では 1 |
| 比較を省略 | 比較元がないため増減を判定できない | この項目では失敗しない |

署名の検証が通っても、想定している配布用証明書かどうかは別途確認します。
[GitHub Action](github-actions.md) の `release-check: "true"` は出力 APK に対して厳格な判定を実行します。

## クラッシュログを復元する

1. クラッシュが起きたビルドをバージョン、ビルド ID、SHA-256 で特定します。
2. **Details** で、そのビルドを生成した際の R8 / ProGuard の `mapping.txt` を選び、**Upload mapping.txt** を押します。
3. **Retrace a crash** を開き、スタックトレースを貼り付けて **Retrace** を押します。
4. **Copy result** で復元した結果をコピーします。

![a.b が com.shop.Cart.checkout の41行目に復元された例](../images/retrace.png)

ログは fuin サーバー上で処理され、履歴に保存されません。入力は 65,536 文字までです。
復元できないフレームが残る場合は、対象ビルドとマッピングが一致しているか確認してください。

## Slack と Discord に完了を通知する

**Application class & notifications** を開き、**Completion webhooks** に Slack または Discord の受信 Webhook URL を入力します。
両方へ送る場合はカンマで区切ります。全ジョブに適用する場合はサーバーの `FUIN_WEBHOOK_URL` に設定します。

パック成功時にパッケージ名とビルド ID を送信します。URL には認証情報が含まれるため、公開リポジトリやスクリーンショットに含めないでください。
独自の Webhook には解析結果を含む JSON が送られます。

## 困ったとき

| 状況 | 確認すること |
|---|---|
| **Disconnected**、HTTP 401 | サーバーと画面の API キーが一致するか確認し、再度 **Save** を押します。 |
| 比較ボタンが無効 | 同じパッケージの別ビルドを選びます。パッケージ名が取得できないビルドは比較できません。 |
| Retrace が 404 / 503 | 404 はマッピングや対象ビルド、503 はサーバーの `retrace` または `FUIN_R8_JAR` と Java を確認します。 |
| 通知が届かない | 公開 HTTPS 宛ての URL とサーバーログを確認します。失敗した通知は再送されません。 |
| アップグレードしたい | Docker は起動時に移行します。Alembic 管理の環境では起動前に `uv run alembic upgrade head` を実行します。 |

[CLI の全オプション](cli.md) · [REST API の使用例](rest-api.md) · [保護の範囲と限界](../security/threat-model.md)
