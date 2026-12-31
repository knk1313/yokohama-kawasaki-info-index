# 運用

公開に要るもの、管理者の作り方、毎日の取り込みをまとめる。開発のコマンドは[AGENTS.md](../AGENTS.md)にある。

サイトは`https://yokohama-kawasaki-about.com`で公開している。DBはSupabase、置き場所はVercelで、どちらも無料枠を使う。ドメインはVercelで買った。自動の更新は切ってあるため、期限（2027年12月31日）の前に手で更新する。

## 最初に出すとき

次の順に進める。Vercelのビルドは、DBの中身を読んでページを作るので、取り込みより後にする。

1. SupabaseにTokyoの新しいプロジェクトを作り、下の表のシークレットをGitHubに入れる
2. `main`にマージしてから、Actionsの`database`を手で動かす。マイグレーションと初期データを入れ、続けて全部の情報源を取り込む。もう一度動かしても、入れ直しにはならない
3. Supabaseの**Authentication**で、新規登録（Allow new users to sign up）を切る。`supabase/config.jsonc`はローカルのための設定で、新規登録を許している
4. Vercelに出す（下の「Vercelに出す」）
5. リポジトリの変数`PIPELINE_ENABLED`を`true`にし、毎日の取り込みを始める

2026年5月30日より後に作ったSupabaseのプロジェクトは、新しい表をAPIに自動では見せない。必要な権限はマイグレーションに書いてあり、ローカルも同じ設定にしてある。表を足したら、権限も同じマイグレーションに書く。

全件を入れたDBは168MBで、無料枠の上限は500MBである。無料のプロジェクトは1週間使わないと止まるが、毎日の取り込みが動いていれば止まらない。

## Vercelに出す

つくば版と同じチームに、別のプロジェクトとして作る。2つ目からの地域は[new-area.md](new-area.md)に従う。

1. **Add New > Project**で、このリポジトリを選ぶ
2. **Root Directory**を`web`にする。Framework PresetはNext.jsのまま変えない
3. **Environment Variables**に次の2つを入れて**Create Project**を押し、次の画面で**Deploy**を押す

| 名前 | 値 |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | SupabaseのProject URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabaseの**Settings > API Keys**のpublishable key。secret keyは入れない |

- `SITE_URL`は入れなくてよい。Vercelが教える本番のアドレスを使う
- ページの処理は東京で動かす。設定は`web/vercel.json`にある。Root Directoryの外に置くと読まれず、アメリカで動く
- `.vercel.app`のアドレスの間は、全ての応答に`X-Robots-Tag: noindex`が付き、検索に載らない。独自のドメインを付けて出し直すと外れる。`.vercel.app`で開いた人は、独自のドメインへ移す（`web/src/lib/seo/canonical-host.ts`）
- 詳細ページは、種類ごとに100件だけビルドで作り、残りは最初に開かれたときに作る。公園が約4,000件あり、全部を作るとビルドの出力が800MBを超えるためである
- 無料枠の使用量は、同じチームのつくば版と共有する。無料枠は商用に使えないので、広告などを入れる前に有料のプランへ移る
- `GA_MEASUREMENT_ID`は本番だけに入れる（2026-12-31に設定した）。確認用の環境を外から見えなくするには、`BASIC_AUTH_USER`と`BASIC_AUTH_PASSWORD`を入れる

## 自動の検査

PRのたびと、`main`へのpushのたびに、`.github/workflows/ci.yml`がweb、pipeline、DBのテストを動かす。DBを使うテストは、空のSupabaseのDBを起動して動かす。

## 毎日の取り込み

`.github/workflows/pipeline.yml`が、毎日1回、次の順に動かす。対象は、`area.json`の`dailyImport`が`true`の地域で、1つずつ順番に動かす。手動の実行では、地域を`area`で選ぶ。

1. `pipeline run --all`
2. `pipeline dedupe`
3. `pipeline expire-events`
4. `pipeline classify-events`

2から4は、取り込みが失敗した日にも動かす。

毎日の予定は、リポジトリの変数`PIPELINE_ENABLED`が`true`のときだけ動く。2026年12月31日に`true`にした。止めるときは、変数を消す。手動の実行は、この変数に関わらず動く。

次のどちらかの情報源があると、ほかの情報源を読み終えてから、実行をエラーで終わらせる。

- 1件も取れなかった
- 失敗が、取得した件数と記録した件数の多いほうの1割を超えた

エラーで終わると、GitHubが`pipeline.yml`の予定を最後に変えた人にメールを送る（GitHubの**Settings > Notifications > Actions**でメールを受け取る設定のとき）。どの情報源が読めなかったかは、実行のページの注釈に出る。1割までの失敗は次の回に読み直すので、知らせない。

| 種類 | 名前 |
| --- | --- |
| シークレット | `DATABASE_URL`（Connectの**Session pooler**の文字列。直接の接続先には、GitHubからつながらない。パスワードの記号は、そのまま入れてよい）、`SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`（secret key） |
| 変数 | `PIPELINE_ENABLED` |

予定の時刻は日本時間の1時17分である。GitHubの都合で数時間遅れることがあるため、朝のうちに終わるように早めにしてある。

読み取り方を変えたときは、マイグレーション、`main`へのマージの順に出す。その後、変えた情報源を手動の実行で選び、`force`を付けて動かす。付けないと、中身が前回と同じものは変換し直さない。

`source_documents`には、読むたびに1件ずつ記録が増える。横浜市のイベントは1日に数百件を読むので、毎日の取り込みの最後に`pipeline prune-documents`を動かし、中身が変わらなかった回の30日より古い記録を消す。

## 管理者を作る

管理画面（`/admin`）には、メールで届くログインのリンクで入る。パスワードは使わない。`app_metadata.role`が`admin`のユーザーだけが使え、この値はユーザー自身では書き換えられない。

ユーザーを作ってから、次のSQLで管理者にする。

```sql
update auth.users
set raw_app_meta_data = raw_app_meta_data || '{"role": "admin"}'
where email = '<管理者のメールアドレス>';
```

ローカルで送ったログインのリンクは、Mailpit（`http://127.0.0.1:54324`）で読める。

## 住所からの位置

座標のない場所には、国土交通省の街区レベル位置参照情報から、おおよその位置を付ける。神奈川県の公園データ一覧とこども文化センターには座標がないため、地図に出すにはこの作業が要る。

1. 利用約款を読み、神奈川県のCSVを手元に置く。大きいので、リポジトリには入れない
2. `pipeline/`で`uv run --env-file .env.local pipeline locate-places --points <CSV>`を実行する

- 番地まで当たった場所だけに付ける。基準と理由は`pipeline/tests/test_address_points.py`にある
- 取り込みで住所が変わると、その場所の位置は外れる。場所が増えたときと、CSVが年に1回更新されたときに動かす
- 新しい年度のCSVを使ったら、`web/src/app/_site/credits.ts`の出典の年も直す

## 運営者のアクセスを集計から除く

GA4の数字に、運営者と、運営者が指示したAIのブラウザの閲覧を混ぜないための仕組みである。

- 運営者の端末では、ブラウザごとに1回`/count/off`を開く。戻すときは`/count/on`を開く。今の状態は`/count`に出る
- AIのブラウザでは、毎回、最初のページを`/count/off?to=/facilities`のように開く。印を付けてから、`to`のページへ移る
- 印はCookie（`visit_count=off`）で、400日残る。印のあるブラウザからはGA4へ送らない
- 印を付ける前の閲覧と、シークレットウィンドウのように印のないブラウザの閲覧は除けない

IPアドレスで見分けるGA4のフィルタは、回線の変わるスマートフォンに合わないため使わない。

## テンプレートの取り込み

画面の部品はテンプレート（`knk1313/blog-ui-template`）が持ち、このリポジトリにはコピーを置く。部品の直し方は、テンプレートの[area-parts.md](https://github.com/knk1313/blog-ui-template/blob/main/docs/area-parts.md)に書く。

`.github/workflows/template-sync.yml`が、6時間ごとに元のリポジトリの`main`を見る。違うファイルがあれば、丸ごとコピーしたPRを作る。手で動かすこともできる。

- 元のリポジトリとコピーする範囲は`web/template-sources.json`にある
- テスト、lint、型チェック、ビルドがすべて通れば、PRを自動でマージする。落ちたときと、使うパッケージが足りないときは、PRを開いたまま残し、次の回に調べ直す
- コピーをここで直すと、`web/template-files.json`のハッシュと合わなくなり、`npm test`が落ちる
- 一覧のファイルが元のリポジトリから消えたときは、ここのファイルを消さず、実行を失敗にして知らせる
- 新しい取り込みのPRを作るときは、前の取り込みのPRを閉じる
- リポジトリの設定で「Allow GitHub Actions to create and approve pull requests」を有効にしておく

つくばのサイト（`knk1313/tsukuba-info-index`）は、同じ仕組みで、このリポジトリの`web/`のファイルを取り込む。範囲は、つくばの側の`web/template-sources.json`にある。そこにあるファイルを直すと、つくばにも届く。地名やサイトごとの違いは書かず、`web/src/site/`から受け取る。
