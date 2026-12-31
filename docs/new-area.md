# 新しい地域を足す手順

新しい地域のサイトを、設定と情報源の一覧を書いて公開するまでの手順である。設計と理由は[areas.md](areas.md)にある。例では、`sapporo`というIDの地域を足す。

「本人」と書いた作業は、ログインや支払いが要るので運営者がする。ほかはAIのエージェントに任せられる。

## 足す前に確かめること

- **情報源**: 市が標準の形のCSVを公開していれば、読み取りのコードは要らない（[data-pipeline.md](data-pipeline.md#標準の形のcsv)）。なければ、市ごとにアダプターを書く。使ってよい情報源の条件は[data-sources.md](data-sources.md)にある
- **DBの空き**: Supabaseの**Database > Database Size**を見る。全ての地域を合わせて500MBまでで、4,000件の公園と1日数百件のイベントを持つ横浜・川崎が168MBを使う

## 1. ひな形を作る

`pipeline/`で動かす。鍵もDBも要らない。

```bash
uv run pipeline area-new sapporo --around 札幌周辺 --prefecture 北海道 --bounds 42.7,43.3,140.9,141.8 \
  --city sapporo=札幌市:01100 --ward sapporo-chuo=中央区:01101 --ward sapporo-kita=北区:01102 \
  --city ebetsu=江別市:01217
```

`area.json`、`seed.sql`、情報源の一覧（`pipeline/src/info_pipeline/areas/sapporo.py`）ができる。コードは、総務省の全国地方公共団体コードの上5桁である。

## 2. 設定と情報源を書く

1. `area.json`の`words`の文を、その地域に合わせて直す。書き方は[site-copy.md](site-copy.md)に従う
2. `tile`の`row`と`col`を、地図に近い並びに直す。長い名前は、折り返す所に`|`を入れた`label`を足す
3. 市と区を変えたときは、`AREA=sapporo uv run pipeline area-seed --write`で`seed.sql`を作り直す
4. `url`のアドレスを開き、ほかの人のサイトが出ないことを確かめる。取り込みの間、情報源のサイトにこのアドレスを名乗るためである。出たときは、Vercelのプロジェクトに付ける別の名前に変える
5. 情報源の一覧を書く
6. `AREA=sapporo uv run pipeline check --all`で、読み取った件数と例を確かめる。市のサイトを開けない環境では、PRを出した後にActionsの`check-sources`を動かす
7. `web/`で`AREA=sapporo npm run build:compile`と`npm test`を動かす

共有の画像とトップの絵は、なければ共通のものを使う。その地域のものを作るときは、`areas/sapporo/images/`に`icon.svg`と`share-scene.svg`を、`areas/sapporo/`に`scene.json`を置く。画像は、`web/`で`AREA=sapporo node scripts/build-brand-images.mjs`を動かすとできる。

## 3. DBに入れる

1. PRを`main`に入れ、Actionsの`database`を、`area`に`sapporo`を選んで動かす。スキーマと市の行ができ、続けて取り込みが動く
2. 本人が、Supabaseの**Project Settings > Data API**の**Exposed schemas**に`sapporo`を足す。足すまで、webはこの地域のデータを読めない

2の操作の前に、実行の結果でエラーがないことを確かめる。GitHubのシークレットは今あるものを使うので、足すものはない。

## 4. 公開する

1. 本人が、Vercelの**Add New > Project**で、このリポジトリをもう一度選ぶ。名前は、`area.json`の`url`と同じ`sapporo-info-index`にする。**Root Directory**は`web`にし、下の表の環境変数を3つ入れて**Deploy**を押す
2. 画面を開いて確かめる。横浜・川崎の画面が出たときは、`AREA`が入っていない。`.vercel.app`のアドレスの間は検索に載らない
3. 本人が、ドメインを買ってつなぐ。`area.json`の`url`をそのドメインに直す
4. `area.json`の`dailyImport`を`true`にする。次の日から、毎日の取り込みに入る
5. Search ConsoleとGA4に登録する。`GOOGLE_SITE_VERIFICATION`と`GA_MEASUREMENT_ID`は、この地域のVercelのプロジェクトに入れる

| 名前 | 値 |
| --- | --- |
| `AREA` | `sapporo` |
| `NEXT_PUBLIC_SUPABASE_URL` | 横浜・川崎のプロジェクトと同じ値 |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | 横浜・川崎のプロジェクトと同じ値 |

## 手元で見るとき

手元のDBでは、公開するスキーマを次のSQLで足す。`area-db`を先に動かす。

```sql
alter role authenticator set pgrst.db_schemas = 'public,graphql_public,sapporo';
notify pgrst, 'reload config';
```

## 地域をやめるとき

`dailyImport`を`false`にし、Vercelのプロジェクトを消してから、DBのスキーマ（`sapporo`と`sapporo_private`）と`areas/sapporo/`を消す。スキーマを消すと元に戻せないので、先に`pg_dump`で書き出す。
