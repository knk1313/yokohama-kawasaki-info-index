# 設計の文書

「横浜・川崎について」の設計の文書の索引と、文書で使う用語をまとめる。

## 文書

| 文書 | 中身 |
| --- | --- |
| [areas.md](areas.md) | 複数の地域を1つのリポジトリに並べる設計と、つくばのサイトとの関係 |
| [new-area.md](new-area.md) | 新しい地域を足す手順 |
| [product-spec.md](product-spec.md) | 目的、対象、画面、データの状態 |
| [architecture.md](architecture.md) | 全体の構成、技術の選定、環境変数 |
| [data-sources.md](data-sources.md) | 使う情報源と使わない情報源 |
| [event-picks.md](event-picks.md) | 市の行事を手で入れる決まり |
| [data-pipeline.md](data-pipeline.md) | 取得から公開までの処理 |
| [database-schema.md](database-schema.md) | テーブル、権限、関数 |
| [seo-strategy.md](seo-strategy.md) | 検索エンジンに載せるページとメタデータ |
| [improvement-log/](improvement-log/README.md) | データを見て直した記録、KPI、仮説 |
| [site-copy.md](site-copy.md) | 公開ページの文の書き方 |
| [operations.md](operations.md) | 公開に要るもの、管理者の作り方、毎日の取り込み |

## 用語

| 用語 | 意味 |
| --- | --- |
| 運営者 | このサイトを作り、運営する`knk1313` |
| 閲覧者 | サイトを見て情報を探す人 |
| テンプレート | 運営者のリポジトリ`knk1313/blog-ui-template`。Reactの部品集で、画面の部品はここで作ってから取り込む |
| 地域 | 1つのサイトが扱う市町村のまとまり。IDは`areas/`の下のフォルダの名前 |
| 情報源 | データを読みに行く先。オープンデータのファイル、API、公式サイトのページ |
| アダプター | 情報源1つに合わせた、取得と変換の処理 |
| オープンデータ | 自治体などが、二次利用を許すライセンスで公開したデータ |
| CC BY | 出典を示せば、商用を含めて自由に使えるライセンス。4.0と2.1 JPの2つの版を使う |
| ODbL | OpenStreetMapのライセンス。出典の表示と、改変したデータベースを同じライセンスで公開することを求める |
| RLS | PostgreSQLの行単位の権限。公開用の鍵で読める行を、公開済みのデータに限る |
| PostGIS | PostgreSQLで位置と範囲を扱う拡張 |
| PGroonga | PostgreSQLで日本語の全文検索をする拡張 |
| `noindex` | 検索エンジンにページを載せないよう求める指定 |
