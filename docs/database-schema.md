# データベース設計

PostgreSQL（Supabase）に、公開するデータと、収集の記録を分けて持つ。実際の定義は`supabase/migrations/`が正であり、この文書は考え方と主な列だけを書く。初期データは、カテゴリが`supabase/seed.sql`に、市と区が`areas/<ID>/seed.sql`にある。2つ目からの地域は、同じ定義を地域のスキーマに作る（[areas.md](areas.md#dbの共有)）。

## 設計の方針

- イベント、施設、スポットは、共通の親テーブル`entities`を持つ。出典、変更の履歴、確認待ちは、全て`entities.id`を参照する
- 施設とスポットは項目の大半が共通するため、1つの`places`にまとめ、`kind`で見分ける
- 情報源から変換した値（`extractions`）と、公開している値（`events`、`places`）を分ける。公開している値には、項目ごとに、情報源の値か人が決めた値かを記録する
- 公開するデータの行は消さない。公開を終えるときは`archived`にする

選ばなかった案は次の2つである。

- 種類ごとに独立したテーブル：出典や履歴のテーブルが、種類ごとに要る
- 全ての項目をJSONBに入れる：絞り込みに使う列に索引を張りにくい

## 地域

| テーブル | 主な列 | 補足 |
| --- | --- | --- |
| `cities` | `slug`、`name`、`city_code`（全国地方公共団体コード）、`parent_id`、`sort_order` | 市と区を同じテーブルに持つ。区の`parent_id`は市を指し、市は空にする |
| `areas` | `slug`、`name`、`boundary`（範囲）、`towns`（町名の一覧） | 区より細かいまとまり。まだ1件も入れていない |
| `area_cities`、`entity_areas` | エリアと市区、データとエリアの対応 | `entity_areas`は、住所か位置が変わるとトリガーが決め直す |

- 市と区の関係は`parent_id`だけで決める。`slug`の形（`yokohama-naka`）は読みやすさのためで、検索には使わない。`name`は「横浜市中区」のように市の名前から書く
- 市の`slug`を渡すと、関数`private.city_ids`が市と全ての区のIDを返す。検索と件数の関数は、全てこれを使う
- 市区の範囲（`boundary`）は持たず、住所の文字で決める

## 公開するデータ

`entities`は、種類によらない列を持つ。

| 列 | 中身 |
| --- | --- |
| `public_id` | URLに使う短いID。16進数10文字で、一度決めたら変えない |
| `kind` | `event`、`facility`、`spot` |
| `status` | 公開の状態（[product-spec.md](product-spec.md)の「データの状態」） |
| `verification` | 行全体の確認の状態。`open_data`（オープンデータの値）、`rule_extracted`（公式サイトから変換した値）、`human_verified`（人が確かめた） |
| `name`、`summary` | 名称と概要。概要は、公園にある設備の名前だけを入れる |
| `city_id`、`category_id` | 市か区と、カテゴリ |
| `last_fetched_at`、`last_verified_at` | 最後に取得した日時と、最後に確かめた日時 |
| `field_origins` | 項目ごとの出どころ。`by`が`open_data`、`rule`、`human`のどれか。住所から求めた位置には`matched`に`address`を入れる |
| `search_text` | 名称、概要、住所、会場をつないだ検索用の文 |

`events`はイベントだけの列を持つ。

| 列 | 中身 |
| --- | --- |
| `starts_at`、`ends_at`、`all_day` | 最初の開催の開始と、最後の開催の終了。1日だけの開催で終わりの時刻が始まりより早いときは、翌日に終わるとみなす |
| `event_status` | 情報源の記載から決めた、開催、中止、延期、不明 |
| `place_id` | 会場の場所。結び付けられないときは空 |
| `venue_name`、`address`、`location` | 会場の名前、住所、位置 |
| `is_free`、`fee_text` | 無料かどうか（分からなければ空）と、料金の記載 |
| `audiences` | 対象者の配列 |
| `official_url`、`application_url` | 公式ページと、申込みのページ |

`event_occurrences`は、開催の日と時刻を1行ずつ持つ。日付での絞り込みは、このテーブルを使う。

| 列 | 中身 |
| --- | --- |
| `starts_on`、`ends_on` | 開催の初日と最終日（日本時間） |
| `start_time`、`end_time` | 開始と終了の時刻。書かれていなければ空 |
| `days_known` | 実際に開かれる日が分かっているか。偽なら、初日から最終日までのどこかで開かれることだけが分かる（[data-pipeline.md](data-pipeline.md)の「イベントの日の決め方」） |

`places`は施設とスポットの列を持つ。

| 列 | 中身 |
| --- | --- |
| `address`、`location` | 住所と位置 |
| `hours_text`、`closed_days_text` | 利用時間と休み |
| `is_free`、`fee_text` | 無料かどうかと、料金の記載 |
| `reservation_text`、`conditions_text`、`access_text` | 予約、利用の条件、行き方 |
| `official_url` | 公式サイト |

`place_amenities`は設備を1行ずつ持つ。値は`yes`、`no`、`unknown`の3つで、今の情報源が入れるのは`parking`、`playground`、`sandbox`、`food_allowed`である。

## 収集の記録

| テーブル | 中身 |
| --- | --- |
| `sources` | 情報源。ライセンス、出典の表示、商用可否、許諾の要否、取得の間隔、使うかどうか（`enabled`） |
| `ingestion_jobs` | 取得の1回ごとの状態と件数 |
| `source_documents` | 読んだ中身のURL、日時、ハッシュ、Storageのパス、前回から変わったか |
| `extractions` | 変換の結果 |
| `entity_sources` | 公開データと情報源の対応。最後に見た日時と、続けて見つからなかった回数 |
| `review_queue` | 確認待ちと、自動で承認した記録 |
| `duplicate_candidates` | 重複の候補と、似ている度合い |
| `entity_revisions` | 変更の履歴。変更前と後、変えた主体、理由 |
| `job_errors` | 取得、保存、変換、照合のエラー |

許諾が要る、または商用で使えるか分からない情報源は、`enabled`を真にできない（CHECK制約で止める）。

`tags`、`organizations`などのテーブルは、定義だけがあり、今は使っていない。

## 権限（RLS）

- 公開用の鍵（anon）は、`status`が`published`か`stale`のデータと、それに付く地域、カテゴリ、出典だけを読める
- 管理者（`app_metadata.role`が`admin`のユーザー）は、全ての行を読み書きできる
- パイプラインは、RLSを越える接続で書き込む
- 権限の判定や集計の部品になる関数は、APIから呼べない`private`スキーマに置く
- 一覧で読むテーブルのポリシーは、行ごとに関数を呼ばず、`entities`を見る条件を直接書く。関数だと、公園が約4,000件のときに、anonの制限時間（3秒）を超えた

## 関数

| 関数 | 使う人 | 中身 |
| --- | --- | --- |
| `search_events` | 誰でも | イベントの検索。並び順と期間の扱いは下に書く |
| `search_places`、`get_entity` | 誰でも | 場所の検索と、データ1件の詳細。`get_entity`は、住所から求めたおおよその位置を返さない |
| `nearby_places` | 誰でも | 2km以内にある、指定したカテゴリの場所を近い順に返す |
| `list_regions`、`region_counts` | 誰でも | 市、区、エリアの一覧（区は`parent_slug`つき）と、種類やカテゴリごとの件数。市の件数は全ての区を含む |
| `all_region_counts` | 誰でも | `region_counts`の、全ての地域の分をまとめて返す。`region_slug`が空の行は、地域を問わない件数。画面は区ごとに聞かず、これを1回だけ読む |
| `entity_content_changes` | 誰でも | ページに見える値が、最後に変わった日時 |
| `admin_list_reviews`、`admin_approve_review`、`admin_reject_review` | 管理者 | 確認待ちの一覧、承認、却下。却下した新規のデータは`archived`にする |
| `admin_update_entity`、`admin_set_status` | 管理者 | 値と状態の変更。変えた項目の出どころを`human`にし、履歴に残す |
| `admin_create_entity` | 管理者 | 手で新しいデータを入れる。承認するまで公開しない |

履歴に書く項目を増やしたら、`private.shown_value`にも足す。足さないと、`entity_content_changes`がその変更に気付かない。

`search_events`は、開催日の近い順に並べる。

- すでに始まっている催しは、終わりの日の位置に置く。1週間より先まで続くものは、1週間先の位置に置く
- 今日のうちに終わった催しは、これから行ける催しの後ろに置く
- `p_known_days`を真にすると、`days_known`が偽の催しは、期間が指定の範囲の中で始まるものだけを出す。webは「今日」と「今週末」で真にし、「今月」では偽にする。今週末の一覧に、開かれるか分からない催しを並べないためである
