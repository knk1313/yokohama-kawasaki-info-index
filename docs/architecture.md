# アーキテクチャ

Webアプリと、データを集めて整える仕組み（パイプライン）を分け、両者はPostgreSQLのデータベースだけでつなぐ。公開ページは公開済みのデータだけを読む。管理画面だけが、確認の結果と手での修正を書き込む。

## 構成

```text
.
├── web/        Next.js。公開ページと管理画面
├── pipeline/   Python。取得、変換、照合、重複の検出
├── supabase/   マイグレーション、初期データ（市と区、カテゴリ）、DBのテスト
└── docs/       設計の文書
```

データは次の順に流れる。各段階の決まりは[data-pipeline.md](data-pipeline.md)に、テーブルは[database-schema.md](database-schema.md)に書く。

```text
情報源 ─取得→ Storage（取得した中身） ─変換→ extractions ─照合→ entities / events / places
   ─（必須の項目が空のときだけ、人の確認）→ 公開 ─読み取り→ web
```

- 取得した中身は公開しない。変換のためだけに、非公開の場所に置く
- AIは使わず、費用のかかるAPIも呼ばない。値は全て、情報源ごとに決めた変換で作る
- 情報源に出てこない市の行事は、JSONに手で入れる（[event-picks.md](event-picks.md)）
- AIでの抽出、施設の手での登録、季節のページの仕組みは、姉妹リポジトリ`knk1313/tsukuba-info-index`にあり、要るときに移せる

## 技術の選定

| 用途 | 使うもの | 選んだ理由 | 選ばなかった案 |
| --- | --- | --- | --- |
| Web | Next.js（App Router）、TypeScript | サーバーで描画でき、ページごとにメタデータを出せる | Vite：検索エンジン向けの描画を自前で作ることになる |
| UI | テンプレートの部品、素のCSSとCSS変数 | 部品と見た目をテンプレートにそろえる | Tailwind、shadcn/ui：部品の作り方が二重になる |
| DB | Supabase（PostgreSQL、PostGIS、PGroonga） | 認証、ファイルの保存、RLSが1つにまとまる | 自前のPostgreSQL：運用が増える |
| 日本語の検索 | PGroonga | 「公園」のような2文字の語も検索できる | pg_trgm：3文字に満たない語を検索できない |
| 認証 | Supabase Auth | 管理者だけがログインし、DBの権限と同じ仕組みで制御できる | なし |
| パイプライン | Python 3.13（uvで管理） | CSVとHTMLを扱う部品がそろっている | Node.js：表形式のファイルの扱いが弱い |
| HTMLの読み取り | httpx、BeautifulSoup | 今の情報源は、HTMLにそのまま中身がある | Playwright：JavaScriptで描く情報源を足すまで要らない |
| 定期実行 | GitHub Actions | リポジトリがGitHubにあり、追加のサービスが要らない | Supabaseの定期実行：Pythonを動かせない |

## 市と区の持ち方

- 市と区は、どちらも`cities`の行である。区は`parent_id`で市を指す
- イベントと場所は区に付ける。市の全域が会場の催しのように、区が決まらないものだけ市に付ける
- 市で絞り込むと、その市の区にあるものも全て含む（DBの関数`private.city_ids`）
- 市と区の並び、図の形、サイト名、画面の文は、地域の設定（`areas/<ID>/area.json`）にある。画面のコードは`web/src/site/`を通して受け取る（[areas.md](areas.md)）

## Web（`web/`）

- 一覧の検索条件はURLのクエリパラメーターから読む。絞り込みのフォームは、JavaScriptがなくても送信できる
- 全てのリクエストは、ページを作る前に`web/src/proxy.ts`を通る。Basic認証、正規のホストへの転送、存在しないページの`404`、管理画面のログインの確認をここでする
- 公開済みのデータの読み取りは、使う量と読まれ方で置き場所を分ける。5分たつと読み直し、管理画面で値を直すと捨てる。メモリの写しは、直した画面を動かしたサーバーのものだけが捨てられる
  - 一覧や地域の件数のように、多くのページが同じ結果を使うものは、全てのサーバーで共有するキャッシュに置く。同じサーバーの中では、メモリに置いた写しを先に使う
  - 1件の詳細も、共有のキャッシュに置く。管理画面で直した値が、どのサーバーからもすぐ出るようにするためである
  - 近くの公園、区や言葉で絞った一覧、一覧の2ページ目からのように、同じ結果を使うページが少ないものは、サーバーのメモリにだけ置く
- 共有のキャッシュは、読み取った量（8KBごと）で無料枠が減る。全件の一覧を置いて、ページごとに読むことはしない
- トップページの中身は、作った結果をサーバーのメモリに5分置く。日本時間の日付が変われば、作り直す。「開催中」の表示は最長5分ほど、取り込みで入った変更は最長15分ほど遅れて出る
- カレンダー、公共施設の一覧、公園の一覧、サイトマップは、ビルドでは作らず、開かれたときに作る。ビルドで作ると、しばらく開かれなかったときに、公開した日の中身が出る。カレンダーの中身はトップページと同じ置き方で、日付が変われば作り直す
- 詳細ページも、開かれるたびに作る。できあがったページをVercelに預けると、1時間の期限を過ぎても古い中身が出る
  - 中身は、サーバーのメモリに置いた写しを使う。イベントと、イベントがある場所は5分、ほかの場所は日本時間の0時まで置く。「開催中」や「終了」の表示は、最長5分ほど遅れて変わる
- DBの読み取りが一時的に失敗したときは、少し待って読み直す（`web/src/lib/retrying-fetch.ts`）。それでも失敗すれば、空のページを出さずにエラーにし、読み直すボタンを出す（`web/src/app/(site)/error.tsx`）
- 管理画面（`/admin`）は、ログインした管理者だけが使える。書き込みはサーバー側の処理でし、RLSでも管理者に限る
- 部品はテンプレートからコピーして`web/src/components`と`web/src/area`に置く。データを渡す薄い部品だけを`web/src/app/_site`に置く。並べて見る画面が`/canvas`にある
- セキュリティ用のHTTPヘッダーは`web/src/lib/security-headers.ts`で決める。外部の接続先を足すときは、ここにも足す
- 地図の背景は国土地理院の地理院タイルを使う

書体（Noto Sans JP）は、自分のサイトから配る。かなと漢字が行の縦の中央に来るように、書体のファイルの高さの数値を書き換えている（理由は`web/src/styles/fontMetrics.ts`のテストにある）。`npm run dev`と`npm run build`の前に自動で作られるため、書き換えたファイルはGitに入れない。`@fontsource/noto-sans-jp`を更新したら、`npm run fonts`を実行し、変わった`noto-sans-jp.css`をコミットする。

## パイプライン（`pipeline/`）

- 情報源ごとに、アダプターを`pipeline/src/info_pipeline/adapters/`に置く。使うアダプターの一覧は、地域ごとに`pipeline/src/info_pipeline/areas/`にある
- アダプターは、公開に使う事実だけをJSONにして返す。説明文、電話番号、担当者の名前は、保存する前に落とす
- 情報源の形が変わったとき（列がない、件数が読めないなど）は、0件とみなさずエラーにする

## 環境変数

ローカルでは`web/.env.local`と`pipeline/.env.local`に書く。ひな形は`.env.example`にある。

| 環境変数 | 使う所 | 中身 |
| --- | --- | --- |
| `SITE_URL` | web、pipeline | サイトの正規のURL。webではサイトマップなどの絶対URLに、pipelineでは取得のときの名乗り（User-Agent）に使う。設定しないか空のとき、webはVercelの本番のアドレスか`http://localhost:3000`、pipelineは`area.json`の`url`を使う |
| `AREA` | web、pipeline | 地域のID。空のときは`yokohama-kawasaki`になる |
| `NEXT_PUBLIC_SUPABASE_URL` | web | SupabaseのURL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | web | 公開用の鍵。読める範囲はRLSで決まる |
| `GOOGLE_SITE_VERIFICATION` | web | Google Search Consoleの所有権の確認に使う値。設定したときだけメタタグを出す |
| `GA_MEASUREMENT_ID` | web | Google アナリティクス（GA4）の測定ID。設定したときだけ、公開ページで計測する |
| `BASIC_AUTH_USER`、`BASIC_AUTH_PASSWORD` | web | 両方を設定したときだけ、全てのページにBasic認証をかける |
| `DATABASE_URL` | pipeline | PostgreSQLへの直接の接続先 |
| `SUPABASE_URL` | pipeline | SupabaseのURL |
| `SUPABASE_SERVICE_ROLE_KEY` | pipeline | RLSを越えて書き込む鍵。webには置かない |
