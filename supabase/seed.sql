insert into public.cities (slug, name, pref_code, city_code, sort_order) values
  ('yokohama', '横浜市', '14', '14100', 100),
  ('kawasaki', '川崎市', '14', '14130', 200),
  ('yokohama-tsurumi', '横浜市鶴見区', '14', '14101', 101),
  ('yokohama-kanagawa', '横浜市神奈川区', '14', '14102', 102),
  ('yokohama-nishi', '横浜市西区', '14', '14103', 103),
  ('yokohama-naka', '横浜市中区', '14', '14104', 104),
  ('yokohama-minami', '横浜市南区', '14', '14105', 105),
  ('yokohama-hodogaya', '横浜市保土ケ谷区', '14', '14106', 106),
  ('yokohama-isogo', '横浜市磯子区', '14', '14107', 107),
  ('yokohama-kanazawa', '横浜市金沢区', '14', '14108', 108),
  ('yokohama-kohoku', '横浜市港北区', '14', '14109', 109),
  ('yokohama-totsuka', '横浜市戸塚区', '14', '14110', 110),
  ('yokohama-konan', '横浜市港南区', '14', '14111', 111),
  ('yokohama-asahi', '横浜市旭区', '14', '14112', 112),
  ('yokohama-midori', '横浜市緑区', '14', '14113', 113),
  ('yokohama-seya', '横浜市瀬谷区', '14', '14114', 114),
  ('yokohama-sakae', '横浜市栄区', '14', '14115', 115),
  ('yokohama-izumi', '横浜市泉区', '14', '14116', 116),
  ('yokohama-aoba', '横浜市青葉区', '14', '14117', 117),
  ('yokohama-tsuzuki', '横浜市都筑区', '14', '14118', 118),
  ('kawasaki-kawasaki', '川崎市川崎区', '14', '14131', 201),
  ('kawasaki-saiwai', '川崎市幸区', '14', '14132', 202),
  ('kawasaki-nakahara', '川崎市中原区', '14', '14133', 203),
  ('kawasaki-takatsu', '川崎市高津区', '14', '14134', 204),
  ('kawasaki-tama', '川崎市多摩区', '14', '14135', 205),
  ('kawasaki-miyamae', '川崎市宮前区', '14', '14136', 206),
  ('kawasaki-asao', '川崎市麻生区', '14', '14137', 207)
on conflict (slug) do update set name = excluded.name, sort_order = excluded.sort_order;

update public.cities ward set parent_id = city.id
from public.cities city
where city.slug in ('yokohama', 'kawasaki') and ward.slug like city.slug || '-%';

insert into public.categories (kind, slug, name, sort_order) values
  ('event', 'community', '地域イベント', 10),
  ('event', 'festival', '祭り・フェス', 20),
  ('event', 'music-culture', '音楽・文化', 30),
  ('event', 'sports', 'スポーツ', 40),
  ('event', 'kids', '子供向け', 50),
  ('event', 'exhibition-workshop', '展示・ワークショップ', 60),
  ('event', 'it-business', 'IT・ビジネス', 70),
  ('event', 'other', 'その他', 99),
  ('facility', 'library', '図書館', 10),
  ('facility', 'sports', '体育館・スポーツ施設', 20),
  ('facility', 'community-center', '公民館・交流センター', 30),
  ('facility', 'culture', '文化施設', 40),
  ('facility', 'study-space', '学習スペース', 50),
  ('facility', 'other', 'その他の公共施設', 99),
  ('spot', 'park', '公園', 10),
  ('spot', 'tourist', '観光スポット', 20),
  ('spot', 'viewpoint', '展望スポット', 30),
  ('spot', 'museum', '博物館・美術館', 40),
  ('spot', 'leisure', 'レジャー施設', 50),
  ('spot', 'nature', '自然スポット', 60),
  ('spot', 'other', 'その他のお出かけ先', 99)
on conflict (kind, slug) do update set name = excluded.name, sort_order = excluded.sort_order;
