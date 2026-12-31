# 横浜・川崎について

横浜市（18区）と川崎市（7区）のイベント、公共施設、公園を、区ごとに探せる地域情報サイトである。どの情報にも、出典と最終確認日時を付ける。

https://yokohama-kawasaki-about.com で公開している。

同じコードで、ほかの地域のサイトも立てられる。地域の設定は`areas/`に置き、足し方は[docs/new-area.md](docs/new-area.md)に書く。

## 手元で動かす

Docker、[Supabase CLI](https://supabase.com/docs/guides/local-development/cli/getting-started)、Node.js 26、[uv](https://docs.astral.sh/uv/)（Pythonの環境を管理する道具）を使う。

1. ルートで`supabase start`を実行し、ローカルのDBを起動する。テーブルと、区やカテゴリの初期データも入る
2. `.env.example`のwebの欄を`web/.env.local`に写す
3. `supabase status`で確かめたURLと公開用の鍵を、`web/.env.local`に書く
4. `web/`で`npm install`と`npm run dev`を実行し、`http://localhost:3000`を開く

ここまででは、イベントや施設は1件も出ない。データを入れるには、続けて情報源を読む。

1. `.env.example`のpipelineの欄を`pipeline/.env.local`に写し、値を書く
2. `pipeline/`で`uv sync`を実行する
3. 読み取れるかを`uv run pipeline check --source kanagawa-libraries`で確かめる。DBには書かない
4. `uv run --env-file .env.local pipeline run --source kanagawa-libraries`で取り込む

`supabase db reset`でDBを作り直したら、`web/.next`を消してからビルドする。残すと、前のDBの中身がキャッシュから出る。

手順3と4は、神奈川県のサイトを実際に読みに行く。テストやlintのコマンドは[AGENTS.md](AGENTS.md)の表にある。

## 構成

| 場所 | 中身 | 主な技術 |
| --- | --- | --- |
| `web/` | 公開ページと管理画面 | Next.js、TypeScript、素のCSS |
| `pipeline/` | 情報源の取得、変換、照合 | Python 3.13、httpx、BeautifulSoup |
| `supabase/` | テーブルの定義、初期データ、DBのテスト | PostgreSQL、PostGIS、PGroonga |
| `areas/` | 地域ごとの設定、画像、市と区の初期データ | JSON、SQL |
| `docs/` | 設計の文書 | [docs/README.md](docs/README.md)が索引 |

## データの出典

神奈川県、横浜市、川崎市のオープンデータと、市の公式サイトにある事実を使う。ライセンスと出典の表示は[docs/data-sources.md](docs/data-sources.md)にまとめている。他のサイトの文章と画像は転載しない。
