import argparse
import logging
import sys
from pathlib import Path

import httpx

from info_pipeline.adapters.base import Adapter
from info_pipeline.address_points import load_address_points
from info_pipeline.area import AREAS, current_area
from info_pipeline.area_new import area_facts, create_area
from info_pipeline.area_schema import migrate
from info_pipeline.area_schema import seed as seed_area
from info_pipeline.area_seed import seed_path, seed_sql
from info_pipeline.clock import japan_today, utcnow
from info_pipeline.config import load_settings, site_url, user_agent
from info_pipeline.db import Repository, connect
from info_pipeline.http import PoliteFetcher
from info_pipeline.runner import (
    Runner,
    RunSummary,
    classify_events,
    expire_events,
    is_due,
    link_venues,
    locate_places,
    prune_documents,
    scan_duplicates,
)
from info_pipeline.source_check import check_source
from info_pipeline.storage import SupabaseStore


def _sources() -> dict[str, Adapter]:
    from info_pipeline.registry import ADAPTERS

    return ADAPTERS


def _source(slug: str) -> str:
    if slug not in _sources():
        raise argparse.ArgumentTypeError(f"知らない情報源です: {slug}（ある情報源: {', '.join(sorted(_sources()))}）")
    return slug


def select_adapters(adapters: dict, run_all: bool, source: str | None, exclude: list[str]) -> list:
    unknown = [slug for slug in exclude if slug not in adapters]
    if unknown:
        raise SystemExit(f"--exclude に知らない情報源があります: {', '.join(unknown)}")
    if not run_all:
        return [adapters[source]]
    return [adapter for slug, adapter in adapters.items() if slug not in exclude]


def exit_code(summaries: list[RunSummary]) -> int:
    broken = [summary for summary in summaries if summary.needs_attention]
    for summary in broken:
        print(
            f"::error::{summary.source}: うまく読めていない"
            f"（取得{summary.fetched}件、記録{summary.records}件、失敗{summary.errors}件）"
        )
    return 1 if broken else 0


def _print_check(adapter: Adapter, fetcher: PoliteFetcher, show_all: bool) -> bool:
    passed, lines = check_source(adapter, fetcher, japan_today(), show_all)
    print("\n".join(lines), flush=True)
    return passed


def main(argv: list[str] | None = None) -> int:
    area = current_area()
    parser = argparse.ArgumentParser(prog="pipeline", description=f"{area.name}: 情報源の取得と取り込み")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sources", help="登録済みのアダプターを一覧する")
    sub.add_parser(
        "dedupe",
        help="保存済みのデータ全体を見直し、重複の候補を足す",
        description="保存済みのデータ全体を見直し、重複の候補を足す",
    )
    expire_help = "終了したイベントを公開から外し、新しい開催日が入ったイベントを公開に戻す"
    sub.add_parser("expire-events", help=expire_help, description=expire_help)
    classify_help = "カテゴリのないイベントに、名前からカテゴリを付ける"
    sub.add_parser("classify-events", help=classify_help, description=classify_help)
    locate_help = "位置のない場所に、住所から求めたおおよその位置を付ける"
    locate = sub.add_parser("locate-places", help=locate_help, description=locate_help)
    locate.add_argument(
        "--points", type=Path, required=True, help=f"国土交通省の街区レベル位置参照情報（{area.prefecture}）"
    )
    new_help = "新しい地域の設定、初期データ、情報源の一覧のひな形を作る。データベースにも鍵にも触れない"
    new = sub.add_parser("area-new", help=new_help, description=new_help)
    new.add_argument("id", help="地域のID（英小文字とハイフン。フォルダとスキーマの名前になる）")
    new.add_argument("--around", required=True, help="サイトで使う地域の呼び名（例: あおぞら周辺）")
    new.add_argument("--prefecture", required=True, help="県の名前（例: 青空県）")
    new.add_argument("--bounds", required=True, metavar="南,北,西,東", help="地域を囲む緯度と経度")
    new.add_argument("--city", action="append", required=True, metavar="ID=名前:コード", help="市町村（くり返す）")
    ward_help = "区（IDは「市のID-」で始まる）"
    new.add_argument("--ward", action="append", default=[], metavar="ID=名前:コード", help=ward_help)
    seed_help = "地域の設定（area.json）から、市と区の初期データのSQLを作る。データベースにも鍵にも触れない"
    seed = sub.add_parser("area-seed", help=seed_help, description=seed_help)
    seed.add_argument("--write", action="store_true", help="画面に出す代わりに、地域のフォルダの seed.sql に書く")
    schema_help = "地域のスキーマの表をマイグレーションに合わせ、カテゴリと、市と区の行を入れる。何度動かしてもよい"
    sub.add_parser("area-db", help=schema_help, description=schema_help)
    prune_help = "中身が変わらなかった古い取得の記録を消す"
    sub.add_parser("prune-documents", help=prune_help, description=prune_help)
    check_help = "情報源を読み、件数と例を出す。データベースにも鍵にも触れない"
    check = sub.add_parser("check", help=check_help, description=check_help)
    checked = check.add_mutually_exclusive_group(required=True)
    checked.add_argument("--source", type=_source, metavar="SOURCE", help="情報源のID（一覧は pipeline sources）")
    checked.add_argument("--all", action="store_true")
    check.add_argument("--show-all", action="store_true", help="例の代わりに、読み取ったレコードを全部出す")
    run = sub.add_parser("run", help="情報源を取得して取り込む")
    target = run.add_mutually_exclusive_group(required=True)
    target.add_argument("--source", type=_source, metavar="SOURCE", help="情報源のID（一覧は pipeline sources）")
    target.add_argument("--all", action="store_true")
    run.add_argument("--force", action="store_true", help="取得の間隔を待たず、中身が前回と同じでも抽出し直す")
    run.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="SOURCE",
        help="--all のときに外す情報源（くり返して指定できる）",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.command == "area-new":
        facts = area_facts(args.id, args.around, args.prefecture, args.bounds, args.city, args.ward)
        for path in create_area(args.id, facts):
            print(path.relative_to(AREAS.parent))
        return 0

    if args.command == "area-seed":
        if args.write:
            seed_path(area).write_text(seed_sql(area), encoding="utf-8")
        else:
            sys.stdout.write(seed_sql(area))
        return 0

    if args.command == "sources":
        for slug, adapter in sorted(_sources().items()):
            print(f"{slug}\t{adapter.spec.name}")
        return 0

    if args.command == "check":
        chosen = select_adapters(_sources(), args.all, args.source, [])
        with httpx.Client(timeout=60) as client:
            fetcher = PoliteFetcher(client=client, user_agent=user_agent(site_url()))
            passed = [_print_check(adapter, fetcher, args.show_all) for adapter in chosen]
        return 0 if all(passed) else 1

    settings = load_settings()
    if args.command == "area-db":
        with connect(settings.database_url) as conn:
            added = [] if area.schema_name == "public" else migrate(conn, area)
            seed_area(conn, area)
        print(f"{area.name}: マイグレーションを{len(added)}件流し、カテゴリと、市と区の行を入れた")
        return 0

    if args.command == "dedupe":
        with connect(settings.database_url) as conn:
            added = scan_duplicates(Repository(conn))
        print(f"重複の候補を{added}件足した")
        return 0

    if args.command == "expire-events":
        now = utcnow()
        with connect(settings.database_url) as conn:
            archived, restored = expire_events(Repository(conn), japan_today(now), now)
        print(
            f"終了から30日を過ぎたイベントを{archived}件、公開から外した。公開から外していたイベントを{restored}件、公開に戻した"
        )
        return 0

    if args.command == "prune-documents":
        with connect(settings.database_url) as conn:
            pruned = prune_documents(Repository(conn), utcnow())
        print(f"取得の記録を{pruned}件消した")
        return 0

    if args.command == "locate-places":
        with args.points.open(encoding="cp932", newline="") as file:
            points = load_address_points(file)
        with connect(settings.database_url) as conn:
            located = locate_places(Repository(conn), points)
        print(f"場所を{located}件、住所から位置を付け直した")
        return 0

    if args.command == "classify-events":
        with connect(settings.database_url) as conn:
            classified = classify_events(Repository(conn))
        print(f"イベントを{classified}件、名前と対象者からカテゴリに分けた")
        return 0

    selected = select_adapters(_sources(), args.all, args.source, args.exclude)
    with httpx.Client(timeout=60) as client, connect(settings.database_url) as conn:
        runner = Runner(
            repo=Repository(conn),
            fetcher=PoliteFetcher(client=client, user_agent=settings.user_agent),
            store=SupabaseStore(client, settings.supabase_url, settings.service_role_key),
            force=args.force,
        )
        summaries = []
        for adapter in selected:
            if args.all and not args.force and not is_due(runner.repo, adapter, utcnow()):
                print(f"{adapter.spec.slug}: 取得の間隔がまだ過ぎていないので読まない")
                continue
            summary = runner.run(adapter)
            print(
                f"{summary.source}: {summary.status} fetched={summary.fetched} changed={summary.changed} "
                f"records={summary.records} created={summary.created} updated={summary.updated} "
                f"unchanged={summary.unchanged} errors={summary.errors}"
            )
            summaries.append(summary)
        print(f"イベントを{link_venues(runner.repo)}件、会場の施設に結び付け直した")
    return exit_code(summaries)


if __name__ == "__main__":
    sys.exit(main())
