export interface CityTile {
  slug: string;
  label: string;
  row: number;
  col: number;
  rows?: number;
  cols?: number;
}

export interface CityTileGroup {
  slug: string;
  name: string;
  tiles: readonly CityTile[];
}

export const TILE_COLUMNS = 5;

export const CITY_TILE_GROUPS: readonly CityTileGroup[] = [
  {
    slug: "yokohama",
    name: "横浜市",
    tiles: [
      { slug: "yokohama-aoba", label: "青葉区", row: 1, col: 2 },
      { slug: "yokohama-tsuzuki", label: "都筑区", row: 1, col: 3 },
      { slug: "yokohama-kohoku", label: "港北区", row: 1, col: 4 },
      { slug: "yokohama-tsurumi", label: "鶴見区", row: 1, col: 5, rows: 2 },
      { slug: "yokohama-midori", label: "緑区", row: 2, col: 2, cols: 2 },
      { slug: "yokohama-kanagawa", label: "神奈|川区", row: 2, col: 4 },
      { slug: "yokohama-seya", label: "瀬谷区", row: 3, col: 1 },
      { slug: "yokohama-asahi", label: "旭区", row: 3, col: 2 },
      { slug: "yokohama-hodogaya", label: "保土|ケ谷区", row: 3, col: 3 },
      { slug: "yokohama-nishi", label: "西区", row: 3, col: 4 },
      { slug: "yokohama-naka", label: "中区", row: 3, col: 5 },
      { slug: "yokohama-izumi", label: "泉区", row: 4, col: 1 },
      { slug: "yokohama-totsuka", label: "戸塚区", row: 4, col: 2, rows: 2 },
      { slug: "yokohama-minami", label: "南区", row: 4, col: 3, cols: 2 },
      { slug: "yokohama-konan", label: "港南区", row: 5, col: 3 },
      { slug: "yokohama-isogo", label: "磯子区", row: 5, col: 4 },
      { slug: "yokohama-sakae", label: "栄区", row: 6, col: 3 },
      { slug: "yokohama-kanazawa", label: "金沢区", row: 6, col: 4 },
    ],
  },
  {
    slug: "kawasaki",
    name: "川崎市",
    tiles: [
      { slug: "kawasaki-asao", label: "麻生区", row: 1, col: 1 },
      { slug: "kawasaki-tama", label: "多摩区", row: 1, col: 2 },
      { slug: "kawasaki-miyamae", label: "宮前区", row: 2, col: 2 },
      { slug: "kawasaki-takatsu", label: "高津区", row: 2, col: 3 },
      { slug: "kawasaki-nakahara", label: "中原区", row: 2, col: 4 },
      { slug: "kawasaki-saiwai", label: "幸区", row: 3, col: 4 },
      { slug: "kawasaki-kawasaki", label: "川崎区", row: 3, col: 5 },
    ],
  },
];

export const CITY_STEPS = [1, 10, 20, 50] as const;
