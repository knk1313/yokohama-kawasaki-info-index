import pytest

from info_pipeline.event_categories import classify_event, for_children
from info_pipeline.reconcile import plan_update


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("おはなし会", "kids"),
        ("親子クッキング 可愛いぶたさん肉まん", "kids"),
        ("人形劇団プーク「三匹のやぎのがらがらどん」", "kids"),
        ("はじめての生成AI講座～暮らしに役立つ使い方を3回で身につけよう！～", "it-business"),
        ("令和8年度「元気かながわ就職フェア in 川崎」開催のご案内", "it-business"),
        ("確定申告をスマホでやってみよう！", "it-business"),
        ("令和8年度みなとクローバーフェスティバルを開催します！", "festival"),
        ("冬の駅前忘年会2026 背徳グルメフェス", "festival"),
        ("みんなのほっと！ 駅前イルミネーション2026", "festival"),
        ("第43回 市民ハーフマラソン", "sports"),
        ("コミュニティスポーツ体験講座～モルック＆カーレット～", "sports"),
        ("令和9年春巡業「大相撲川崎場所」", "sports"),
        ("本郷JAZZコンサート2027", "music-culture"),
        ("新春お好み演芸会～ものまねショー～", "music-culture"),
        ("第19回みなとで第九", "music-culture"),
        ("新春DVD鑑賞会", "music-culture"),
        ("第42回美術作家展", "exhibition-workshop"),
        ("茅刈りワークショップin学園の森【1月10日・11日・16日】", "exhibition-workshop"),
        ("市民大学東京大学EMP特別講座「原子を見る」", "exhibition-workshop"),
        ("令和9年川崎市二十歳の記念式典（旧・成人式）", "community"),
        ("街頭献血（駅前広場）", "community"),
        ("市長と話そう！タウンミーティング", "community"),
    ],
)
def test_an_event_is_put_in_the_category_its_name_points_to(name, category):
    assert classify_event(name) == category


def test_a_name_for_children_wins_over_what_the_event_does_so_family_events_are_found_under_children():
    assert classify_event("親子で楽しむプログラミング教室") == "kids"
    assert classify_event("こどもスポーツフェスティバル") == "kids"


def test_a_name_that_points_nowhere_gets_no_category_rather_than_a_guess():
    assert classify_event("季節を味わう紅茶時間～美味しい淹れ方と楽しみ方～冬の紅茶") is None
    assert classify_event("") is None


def test_a_wrestling_song_is_music_and_not_a_match():
    assert classify_event("相撲甚句を聴く会") is None
    assert classify_event("相撲甚句コンサート") == "music-culture"


def test_a_library_is_not_taken_for_a_live_show():
    assert classify_event("ライブラリーツアー") is None
    assert classify_event("新春ライブ") == "music-culture"


@pytest.mark.parametrize(
    "name",
    [
        "フードドライブ",
        "葬祭説明会のご案内",
        "祭礼に伴う通行止め",
        "発展途上国支援バザー",
        "展望台ライトアップ",
        "クラスター対策のお願い",
        "市民交流センターの利用について",
        "ごみ袋の無料配布",
    ],
)
def test_a_word_inside_another_word_does_not_give_a_category(name):
    assert classify_event(name) is None


@pytest.mark.parametrize(
    "name",
    [
        "1歳6か月児健康診査",
        "児童手当現況届の受付",
        "市民税・県民税の申告相談",
        "パブリックコメント募集",
        "子どもの学び 見守り塾 学生ボランティア募集",
        "民生委員児童委員協議会 定例会",
    ],
)
def test_procedures_notices_and_recruitment_get_no_category_even_when_a_word_in_them_would_match(name):
    assert classify_event(name) is None


def test_e_sports_is_not_filed_under_sports_and_more_sports_are_known():
    assert classify_event("eスポーツ体験会") == "exhibition-workshop"
    assert classify_event("市民卓球大会") == "sports"


def test_letters_match_whatever_their_case():
    assert classify_event("MUSIC FESTA") == "music-culture"
    assert classify_event("jazz night") == "music-culture"


def test_wide_and_narrow_letters_are_read_the_same():
    assert classify_event("本郷ＪＡＺＺコンサート") == "music-culture"
    assert classify_event("生成ＡＩ講座") == "it-business"


def test_a_source_that_gives_no_category_does_not_erase_the_one_an_event_already_has():
    plan = plan_update(
        {"category_slug": "kids", "name": "おはなし会"}, {"category_slug": None, "name": "おはなし会"}, {}
    )
    assert plan.unchanged


def test_a_source_that_gives_a_category_still_replaces_the_stored_one_unless_a_human_set_it():
    plan = plan_update({"category_slug": "kids"}, {"category_slug": "sports"}, {})
    assert plan.updates == {"category_slug": "sports"}
    kept = plan_update({"category_slug": "kids"}, {"category_slug": "sports"}, {"category_slug": {"by": "human"}})
    assert kept.updates == {} and len(kept.human_conflicts) == 1


@pytest.mark.parametrize(
    "audiences",
    [
        ["市内児童生徒とその保護者及び市民"],
        ["市内在住の小・中学生", "保護者"],
        ["川崎市在住の小学生とその保護者"],
        ["小学校5・6年生の親子"],
        ["市内在住の年中・年長児"],
        ["未就学児"],
        ["市内在住の3歳から小学3年生までの子ども（保護者同伴必須）"],
        ["小学生 保護者同伴"],
        ["横浜市在住の生後1か月～就学前の子どもとその保護者"],
        ["小学生以上中学生以下"],
        ["小学生、保護者同伴"],
        ["3歳以上の未就学児とその保護者"],
        ["0歳以上3歳以下の子ども"],
        ["赤ちゃんとその保護者"],
        ["0歳児とその保護者"],
        ["小中高生"],
        ["小・中・高校生"],
        ["子ども1名と大人1名のペア"],
        ["小学生とその保護者 大人1名につき子ども2名まで"],
        ["年中児"],
        ["小学校低学年"],
    ],
)
def test_an_event_held_for_children_or_for_parents_with_them_is_for_children(audiences):
    assert for_children(audiences)
    assert classify_event("冬の催し", audiences) == "kids"


@pytest.mark.parametrize(
    "audiences",
    [
        [],
        ["市民"],
        ["未就学児はご入場いただけません"],
        ["小学生以下は入場できません"],
        ["お子様の入場はお断りします"],
        ["未就学児入場可"],
        ["5歳以上どなたでも"],
        ["5歳以上 （注記）小学3年生以下は保護者同伴"],
        ["小学3年生以上（小学生以下は保護者同伴） 募集人数50名"],
        ["小学生以上"],
        ["小さい子どもや大人"],
        ["どなたでもお気軽にお立ち寄りください。 お子様、小中高生の来場も大歓迎です。"],
        ["どなたでも", "小学生"],
        ["市内在住のかた（お子さん連れ可）"],
        ["市民 ※未就学児入場不可"],
        ["市民。未就学児はご遠慮ください"],
        ["市内在住・在学の高校生以上の学生"],
        ["認知症の方、そのご家族"],
        ["子ども会の指導者"],
        ["全国子ども安全共済加入者"],
        ["小学生以上 先着20名まで"],
        ["小学生以上60歳以下"],
        ["子どもから高齢者まで"],
        ["誰でも 小学生は無料"],
        ["年長以上"],
        ["年長児以上"],
        ["小学校区にお住まいの方"],
        ["小学校教諭"],
        ["生後91日以上の犬の飼い主"],
        ["市民 年中無休"],
        ["子どもの支援に関心のある方"],
        ["小学生（一般も可）"],
        ["小学生（大人の参加も可）"],
        ["小学生の部（ほかにも条件あり）"],
        ["中学生の保護者"],
        ["不登校の児童生徒の保護者"],
        ["小学生のお子さんをもつ保護者"],
    ],
)
def test_an_event_that_adults_attend_by_themselves_is_not_for_children_even_if_children_are_mentioned(audiences):
    assert not for_children(audiences)
    assert classify_event("季節を味わう紅茶時間", audiences) is None


def test_the_audience_wins_over_the_name_but_a_checkup_or_a_call_for_volunteers_is_still_not_an_event():
    assert classify_event("家族で楽しむ節分クッキング", ["小学生とその保護者"]) == "kids"
    assert classify_event("第42回美術作家展", ["どなたでも"]) == "exhibition-workshop"
    assert classify_event("3歳5か月児健康診査", ["満3歳5か月の幼児"]) is None
    assert classify_event("見守り塾 学生ボランティア募集", ["中学生"]) is None


def test_a_smartphone_is_the_same_topic_whether_its_name_is_shortened_or_not():
    assert classify_event("スマートフォン申告についての相談会") == classify_event("スマホ申告研修会") == "it-business"


@pytest.mark.parametrize(
    "name",
    [
        "コンサルからサッカークラブ経営へ。「自分らしく生きる、働く。」",
        "野球クラブ経営講座",
        "スポーツクラブ経営講演会",
        "テニスクラブ経営",
    ],
)
def test_a_talk_about_running_a_club_of_any_sport_is_a_talk_and_not_a_match(name):
    assert classify_event(name) == "exhibition-workshop"


@pytest.mark.parametrize("name", ["少年サッカークラブ体験会", "野球クラブ体験会", "スポーツクラブ見学会"])
def test_a_club_that_people_come_to_play_in_is_still_sports(name):
    assert classify_event(name) == "sports"


@pytest.mark.parametrize(
    "name",
    [
        "令和8年度男女共同参画推進講演会『子どもとジェンダーを考える～子育て・保育を見つめ直すヒント～』",
        "子育て講演会",
        "講演会「こどもの睡眠」",
    ],
)
def test_a_lecture_about_children_is_a_lecture_because_its_listeners_are_adults(name):
    assert classify_event(name) == "exhibition-workshop"


@pytest.mark.parametrize(
    "name",
    ["親子で聞く宇宙の講演会", "子ども向け講演会", "こどものための科学講演会", "キッズ講演会"],
)
def test_a_lecture_that_says_children_come_to_it_is_still_for_children(name):
    assert classify_event(name) == "kids"


@pytest.mark.parametrize(
    "name", ["子どもと楽しむ講演会", "こどもと一緒に聞く講演会", "子供とつくる講演会", "赤ちゃん講演会"]
)
def test_a_lecture_people_bring_their_children_or_babies_to_is_still_for_children(name):
    assert classify_event(name) == "kids"


@pytest.mark.parametrize(
    "name",
    [
        "こどもまつり 講演・工作",
        "子育てフェスタ（講演あり）",
        "絵本作家講演会&おはなし会",
        "絵本作家講演会＆おはなし会",
        "こども工作と講演の日",
        "子育てひろば 講演会",
    ],
)
def test_a_childrens_event_that_has_a_lecture_among_other_things_is_still_for_children(name):
    assert classify_event(name) == "kids"


def test_a_lecture_about_children_that_children_are_invited_to_follows_the_audience():
    assert classify_event("子育て講演会", ["小学生とその保護者"]) == "kids"


def test_a_performance_titled_as_a_festival_is_music_and_culture_but_a_festival_with_performances_stays_a_festival():
    assert classify_event("大学応援部単独公演「第十五回桐華祭」") == "music-culture"
    assert classify_event("桐華祭") == "festival"
    assert classify_event("秋まつり ステージ公演") == "festival"
    assert classify_event("公演「冬の旅」と門前の縁日祭") == "festival"


@pytest.mark.parametrize("name", ["第32回市民体操フェスティバル", "市民スポーツフェスタ", "ヨガ祭"])
def test_a_festival_of_one_sport_is_sports(name):
    assert classify_event(name) == "sports"


def test_a_festival_that_only_has_a_sport_in_it_or_is_of_e_sports_stays_a_festival():
    assert classify_event("駅前フェスティバル ヨガ体験あり") == "festival"
    assert classify_event("体操とあそびのフェスティバル") == "festival"
    assert classify_event("eスポーツフェスティバル") == "festival"


def test_a_market_for_things_too_good_to_waste_is_a_festival_but_the_word_before_citizens_is_not_a_market():
    assert classify_event("SDGsもったいない市deお宝さがし") == "festival"
    assert classify_event("もったいない市民運動") is None
    assert classify_event("図書館でお宝さがし") is None


@pytest.mark.parametrize(
    "name",
    [
        "エアロ&ストレッチ",
        "女性のための骨盤エクササイズ",
        "土曜バレエ",
        "体幹トレーニング",
        "トレーニング室利用者募集!!",
        "初めてのボクシングエクササイズ",
        "太極拳教室",
        "健康気功",
        "バドミントン教室(全5回)",
        "バトミントン講座",
        "ピックルボール初心者講習会",
        "スポーツ吹き矢",
        "インディアカクラブ",
        "「ユニカール」",
        "のびのび体育ひろば",
        "かろやかボディメイキング2701",
        "プール エクササイズ",
        "武道体験",
    ],
)
def test_exercise_of_any_kind_is_sports_even_when_it_is_a_class(name):
    assert classify_event(name) == "sports"


@pytest.mark.parametrize(
    "name",
    [
        "おやこ★ベビーリトミック",
        "ひよこカフェ",
        "ぴよぴよの1・2才会 後期",
        "えほんのへや(2027.01月)",
        "おひざの上のお話会",
        "みんなでプラレール",
        "Kids Hip Hop 2701",
        "おやこ講演会",
    ],
)
def test_more_words_that_only_events_for_small_children_use_put_them_under_children(name):
    assert classify_event(name) == "kids"


@pytest.mark.parametrize(
    "name",
    [
        "トマ・オスピタル パイプオルガン・リサイタル",
        "新春 講談会",
        "都筑民家園 しの笛の朝",
        "ボイストレーニング",
        "ヴォイストレーニング",
        "ミュージカルコーラス",
        "男性のためのレコード喫茶『メモリーズ』",
        "クラリネット初級レッスン2701",
        "すげたドラム教室2701木曜S(大人)クラス",
        "Dance Dance Dance",
        "ダンス教室",
        "Hip Hop 入門",
    ],
)
def test_instruments_voices_and_dances_are_music_and_culture_even_when_they_are_taught(name):
    assert classify_event(name) == "music-culture"


@pytest.mark.parametrize(
    "name",
    [
        "初級おしゃべり英会話(全6回)",
        "大人の英会話サロン 2701",
        "英語の世界へようこそIII",
        "語学学習",
        "韓国語会話",
        "ピアノレッスン",
        "令和8年度音訳入門講習会",
        "書道を楽しむ",
        "書初めに挑戦",
        "書き初め大会",
        "DIANAさんのイタリア料理",
        "水彩画を楽しむ",
        "たのしいイラスト",
        "レディース脳トレ麻雀初級(全10回)",
        "手話を学ぶ",
        "茶道を楽しむ",
        "冬の自然観察会",
    ],
)
def test_languages_crafts_and_anything_held_as_a_course_are_classes(name):
    assert classify_event(name) == "exhibition-workshop"


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("レコード会社の社員募集", None),
        ("世界レコードに挑戦", None),
        ("講談社の新刊", None),
        ("笛吹市のぶどう販売会", None),
        ("ドラム缶でたき火", None),
        ("ピックルスを作ろう", "exhibition-workshop"),
        ("プールの休館のお知らせ", None),
        ("スプールの交換", None),
        ("日本武道館への旅", None),
        ("体育館の利用について", None),
        ("体育館コンサート", "music-culture"),
        ("職員トレーニング", None),
        ("スタッフトレーニングのご案内", None),
        ("エアロスペースの未来", None),
        ("ボディガードの仕事", None),
        ("ボディパーカッションの音楽会", "music-culture"),
        ("ベビーカーの貸出", None),
        ("ひよこ豆の煮込み", None),
        ("大人のリトミック", None),
        ("中華料理店の案内", None),
        ("式典（手話通訳あり）", "community"),
        ("Guidance for new residents", None),
    ],
)
def test_the_added_words_inside_other_words_or_with_another_meaning_do_not_give_their_category(name, category):
    assert classify_event(name) == category


@pytest.mark.parametrize(
    "name", ["バレエ公演「くるみ割り人形」", "公演「白鳥の湖」（バレエ）", "バレエ鑑賞の夕べ", "バレエ発表会"]
)
def test_a_ballet_people_go_to_watch_is_culture_while_one_they_dance_themselves_is_sports(name):
    assert classify_event(name) == "music-culture"
    assert classify_event("かんたんバレエストレッチ") == "sports"


def test_a_sports_day_is_sports_though_its_name_ends_like_a_festival():
    assert classify_event("市民体育祭") == "sports"


@pytest.mark.parametrize(
    "name", ["応急手当講習会", "手当てを学ぶ講座", "まちづくり協議会の講演会", "協議会主催 市民講座"]
)
def test_an_event_is_not_taken_for_a_notice_by_a_benefit_or_a_council_in_its_name(name):
    assert classify_event(name) == "exhibition-workshop"


@pytest.mark.parametrize(
    "name",
    [
        "特別障害者手当のご案内 相談会",
        "手当の申請 相談会",
        "まちづくり協議会",
        "地域福祉協議会の総会とつどい",
        "第2回交通協議会を開催します 講演",
        "子ども協議会 第3回定例会",
    ],
)
def test_benefits_and_the_meetings_of_a_council_are_notices(name):
    assert classify_event(name) is None


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("大人のための絵本を楽しむ集い", "community"),
        ("保育のお仕事見学会", "it-business"),
        ("保育士向けおもちゃ作り講座", "exhibition-workshop"),
        ("子育てボランティア養成講座", "exhibition-workshop"),
        ("地域活動研修「子どもの不登校」", "exhibition-workshop"),
        ("保育付き映画上映 絵本作家の一日", "music-culture"),
    ],
)
def test_what_adults_come_to_is_not_for_children_even_when_it_is_about_them(name, category):
    assert classify_event(name) == category


def test_an_event_with_child_care_for_its_audience_is_not_for_the_children_who_are_looked_after():
    assert classify_event("【1月の保育付き映画上映】", ["保護者", "幼児", "乳児"]) == "music-culture"


@pytest.mark.parametrize(
    "name",
    [
        "ちびっこ体操",
        "わんぱく書道講座",
        "ジュニアクッキング",
        "小学生のための英会話",
        "小中学生・書道教室",
        "せんたくん（1歳児と保護者）",
        "パネルシアター",
        "英語de遊ぼう",
        "英語であそぼ!",
    ],
)
def test_more_names_that_point_to_children(name):
    assert classify_event(name) == "kids"


@pytest.mark.parametrize("name", ["小学生以上の卓球大会", "ジュニアオーケストラ演奏会", "大人も遊ぼう！モルック体験"])
def test_a_name_with_a_word_for_children_that_others_come_to_as_well_is_not_for_children(name):
    assert classify_event(name) != "kids"


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("お菓子づくり", "exhibition-workshop"),
        ("今年も絶品 味噌作り", "exhibition-workshop"),
        ("防災まちづくりカフェ", "community"),
        ("健康づくりのつどい", "community"),
        ("津軽三味線ライヴ", "music-culture"),
        ("初日の出鑑賞会", None),
        ("史跡めぐり", "exhibition-workshop"),
        ("総合防災訓練", "community"),
        ("自主防火防災訓練を実施します！", "community"),
        ("津波避難訓練", "community"),
        ("防災ワークショップ", "exhibition-workshop"),
        ("わいわい食堂", "community"),
    ],
)
def test_words_that_were_unknown_or_led_to_the_wrong_category(name, category):
    assert classify_event(name) == category
