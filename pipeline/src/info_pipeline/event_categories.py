import re
import unicodedata
from collections.abc import Sequence

NOT_AN_EVENT = re.compile(
    "健康診査|健診|予防接種|(?:児童|扶養|障害者?|障害児|福祉|介護)手当|手当(?:の|金の)?(?:申請|受給|支給)|"
    "現況届|交通規制|休館|パブリックコメント|"
    r"協議会(?=[)」』】\s]*(?:$|第?\d+回|(?:の|を)?(?:定例会|総会|会議|委員会|部会|傍聴|"
    "開催|お知らせ|委員|会員|設立|について)))|ボランティア募集|入居者募集|指導員募集|職員募集|申告相談"
)

FOR_GROWN_UPS = re.compile(
    "(?<![とやも・])大人(?:のため|向け|限定|だけ)|保育(?:士|の?お?(?:仕事|しごと)|園?の?(?:就職|求人)|ボランティア)|"
    r"(?:保育|子育て|児童)\S{0,6}(?:支援員|支援者|サポーター|ボランティア)|(?:指導者|支援者)(?:養成|講座|研修|講習)|"
    "(?:保育|託児)(?:付|つ)き"
)
ABOUT_CHILDREN = (
    "赤ちゃん|ベビー(?!カー|シッター|ブー)|親子|おやこ|子ども|こども|子供|乳児|幼児|園児|キッズ|(?<![a-z])kids|"
    "児童館|おはなし|お話会|絵本|えほん|人形劇|離乳食|パパママ|おもちゃ|プラレール|子育て|ぴよぴよ|ひよこ(?!豆)|"
    "ちびっ[こ子]|わんぱく|未就園|歳児|小学生(?!以[上下]|の(?:保護者|親(?!子)))|"
    "小・?中学生(?!以上|の(?:保護者|親(?!子)))|"
    "ジュニア(?=クッキング|スクール|教室|クラス|クラブ|体験)|パネルシアター|"
    "(?<!大人も)(?:遊ぼう|あそぼう?|遊ぼ(?=[!」]|$))|"
    "(?<!シニア)(?<!シニアの)(?<!大人の)リトミック"
)
WITH_CHILDREN = (
    "赤ちゃん|親子|おやこ|キッズ|(?:子ども|こども|子供)"
    "(?:向け|のための|と(?:いっしょ|一緒|楽し|たのし|作る|つくる|遊ぶ|あそぶ|学ぶ|まなぶ|聞く|聴く|きく))"
)
FESTIVE = "(?<![葬司])祭(?!礼)|まつり|フェス|マルシェ|イルミネーション|花火|縁日|盆踊|もったいない市(?![民内])"
MORE_THAN_A_TALK = f"{FESTIVE}|おはなし会|人形劇|工作|ひろば|コンサート"
SPORTS = (
    "(?:(?<!e)スポーツ|マラソン|ランニング|ウォーキング|体操|ヨガ|ピラティス|サッカー|野球|テニス|卓球|"
    "バスケットボール|バレーボール|水泳|モルック|相撲(?!甚句)|ストレッチ|エクササイズ|バレエ|"
    "エアロ(?!スペース|ゾル|グラ|プレ)|"
    "(?<!ボイス)(?<!ヴォイス)(?<!脳)(?<!メンタル)(?<!スタッフ)(?<!職員)(?<!ペアレント)トレーニング|"
    "ボクシング|太極拳|気功|バ[ドト]ミントン|ピックル(?!ス)|吹き矢|インディアカ|ユニカール|体育(?!館)|骨盤|"
    "ボディ(?!ペイント|ソープ|ガード|パーカッション)|(?<![ァ-ヺー])プール|武道(?!館))(?!クラブ経営)"
)
DANCE_ON_STAGE = "バレエ.*(?:公演|鑑賞|発表会|コンサート|音楽|上映)|(?:公演|鑑賞|発表会|コンサート|音楽|上映).*バレエ"

RULES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (slug, re.compile(pattern, re.IGNORECASE))
    for slug, pattern in (
        (
            "kids",
            f"^(?:(?!.*(?:講演|シンポジウム|研修|養成))|(?=.*(?:{MORE_THAN_A_TALK}))).*(?:{ABOUT_CHILDREN})|"
            f"{WITH_CHILDREN}",
        ),
        (
            "it-business",
            "生成AI|プログラミング|パソコン|スマホ|スマートフォン|就職|転職|合同説明会|起業|創業|ビジネス|"
            "スタートアップ|startup|(?:保育|看護|介護|福祉)の?お?(?:仕事|しごと)",
        ),
        ("music-culture", f"公演[「『][^」』]*祭[」』]|{DANCE_ON_STAGE}"),
        ("sports", f"{SPORTS}(?:フェス|祭(?!礼)|まつり)"),
        ("festival", FESTIVE),
        ("sports", SPORTS),
        (
            "music-culture",
            "コンサート|演奏|音楽|(?<!ド)ライ[ブヴ](?!ラリ)|合唱|第九|jazz|ジャズ|うたごえ|歌|寄席|落語|演芸|"
            "上映|映画|(?<!日の出)(?<!花)(?<!月)鑑賞会|劇|舞台|尺八|筝|踊り|ダンス|(?<![a-z])dance|hip ?hop|music|"
            "リサイタル|講談(?!社)|笛(?!吹[市川])|(?:ボ|ヴォ)イストレーニング|コーラス|(?<!世界)レコード(?!会社|大賞)|クラリネット|ドラム(?!缶|式)",
        ),
        (
            "exhibition-workshop",
            "(?<![発進])展(?!望)|ワークショップ|教室|講座|体験|講演|クッキング|セミナー|アカデミー|"
            "プログラム|クラス(?!ター|メイト)|研修|クラブ経営|英会話|英語|語学|韓国語|レッスン|入門|書道|書き?初め|"
            "料理(?!店|屋)|講習|シンポジウム|史跡|歴史|toeic|作り(?!手)|作ろう|つくろう|作る(?!会)|"
            "(?<!まち)(?<!街)(?<!町)(?<!地域)(?<!仲間)(?<!体)(?<!体力)(?<!からだ)(?<!健康)(?<!居場所)(?<!環境)づくり|"
            "水彩|イラスト|麻雀|全\\d+回|手話(?!通訳)|茶道|自然観察",
        ),
        (
            "community",
            "式典|二十歳|成人式|つどい|集い|meet ?up|(?:防災|避難|防火|消防|消火)訓練|食堂|交流会|カフェ|"
            "サロン|報告会|ミーティング|譲渡会|献血|相談|婚活|恋活|結婚|出初式",
        ),
    )
)


CHILDREN = re.compile(
    r"赤ちゃん|乳児|乳幼児|幼児|園児|児童(?!館|福祉)|未就学|就学前|小学生|小学校?\d|小学校?[低中高]学年|小・?中学生|"
    r"小・?中・?高校?生|中学生|中・?高生|(?<!一)年中(?!無休)|年長|子ども(?!会)|こども(?!会)|子供(?!会)|お子|親子|"
    r"生後\d|\d歳児|月児"
)
FOR_ADULTS_TOO = re.compile(
    "どなた|誰でも|だれでも|大人|成人|一般|高齢|お年寄り|シニア|全年齢|高校生以上|"
    "指導者|支援者|支援する|関心|従事|仕事|職員|教諭|教員|加入者|飼い主|犬|猫|ペット"
)
ACCOMPANYING_ADULT = re.compile(r"大人[\d一二](名|人)")
AT_LEAST = re.compile("(歳|生|学年|年|児|年長)以上")
CHILD_LIMIT = re.compile(
    r"[^\s、,。]*?((?<!\d)(\d|1[0-8])歳|生|学年|児)(以下|未満|まで)|の(未就学|幼児|園児|児童|小学生|子ども|"
    "こども|子供|お子)"
)
SIDE_NOTE = re.compile("同伴|不可|入場可|ません|断り|遠慮|除く|歓迎|連れ|募集人数|先着|無料")
OF_PARENTS = re.compile("(を(持|も)つ|(が|の)いる|の(保護者|親(?!子)|父母|家族))")
TOGETHER = re.compile("その(保護者|親|父母|家族)|親子|と(保護者|お子|子ども|こども|子供)")
SHORTENED = "ほかにも条件あり"


def _names_children(clause: str) -> bool:
    if SIDE_NOTE.search(clause) or (OF_PARENTS.search(clause) and not TOGETHER.search(clause)):
        return False
    return bool(CHILDREN.search(clause))


def for_children(audiences: Sequence[str]) -> bool:
    text = unicodedata.normalize("NFKC", " ".join(audiences))
    if SHORTENED in text or FOR_ADULTS_TOO.search(ACCOMPANYING_ADULT.sub("", text)):
        return False
    text = re.sub(r"\(.*?\)", " ", text)
    if any(not CHILD_LIMIT.match(text, found.end()) for found in AT_LEAST.finditer(text)):
        return False
    return any(_names_children(clause) for clause in re.split(r"[\s、,。※]+", text))


def classify_event(name: str, audiences: Sequence[str] = ()) -> str | None:
    plain = unicodedata.normalize("NFKC", name)
    if NOT_AN_EVENT.search(plain):
        return None
    grown_ups = bool(FOR_GROWN_UPS.search(plain))
    if for_children(audiences) and not grown_ups:
        return "kids"
    for slug, pattern in RULES:
        if (slug != "kids" or not grown_ups) and pattern.search(plain):
            return slug
    return None
