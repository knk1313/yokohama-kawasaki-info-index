import { absoluteUrl, SITE_NAME } from "./config";
import { SITE } from "@/site";
import { PARK_MAP_LABEL } from "../parks/parks";

export function llmsText(): string {
  return [
    `# ${SITE_NAME}`,
    "",
    `> ${SITE.prefecture}の${SITE.covered}のイベント、${SITE.facilityExamples}、公園と博物館を、${SITE.regionWord}ごとに、出典と最終確認日時つきでまとめたデータベースです。`,
    "",
    "各ページは自治体や施設の公式サイトなどの公開情報をもとに作り、出典のリンクと、内容を最後に確かめた日時（最終確認日時）を載せています。開催日や利用時間は変わることがあるため、出かける前に公式サイトで確かめてください。",
    "",
    "## 探す",
    "",
    `- [イベント](${absoluteUrl("/events")}): これから開かれるイベントの一覧。日時、場所、料金、対象を載せています`,
    `- [イベントカレンダー](${absoluteUrl("/calendar")}): 今月と来月のイベントを日ごとに並べたもの`,
    `- [公共施設](${absoluteUrl("/facilities")}): ${SITE.facilityKinds}の一覧。住所、利用時間、休み、料金を載せています`,
    `- [公共施設の一覧（${SITE.regionWord}別）](${absoluteUrl("/facilities/all")}): すべての公共施設の名称を、${SITE.regionWord}と種類ごとに並べたもの`,
    `- [スポット](${absoluteUrl("/spots")}): 公園と博物館・美術館の一覧。駐車場などの設備を載せています`,
    `- [${PARK_MAP_LABEL}](${absoluteUrl("/spots/map")}): ${SITE.regionWord}ごとの公園の一覧。遊具、砂場、駐車場の有無を載せています`,
    `- [地域から探す](${absoluteUrl("/areas")}): ${SITE.regionWord}ごとのまとめ`,
    "",
    "## すべてのページ",
    "",
    `- [サイトマップ](${absoluteUrl("/sitemap.xml")}): 検索エンジン向けに公開している全ページの一覧と、詳細ページの更新日`,
    "",
  ].join("\n");
}
