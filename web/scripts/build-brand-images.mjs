import { mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { ImageResponse } from "next/dist/compiled/@vercel/og/index.node.js";
import { AREAS, FALLBACK, areaFile, chosenArea, readArea } from "./area.mts";

const id = process.env.AREA === FALLBACK ? FALLBACK : chosenArea(AREAS, process.env.AREA);
const { name, words } = id === FALLBACK ? { name: "", words: { shareImage: [] } } : readArea(AREAS, id);
const files = new URL("../node_modules/@fontsource/noto-sans-jp/files/", import.meta.url);
const fonts = readdirSync(files)
  .filter((file) => /-700-normal\.woff$/.test(file))
  .map((file) => ({ name: "Noto Sans JP", weight: 700, style: "normal", data: readFileSync(new URL(file, files)) }));
const element = (type, style, children, props = {}) => ({ type, key: null, props: { ...props, style, children } });
const image = (svg, width, height) => element("img", { width, height }, undefined, { width, height, src: `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}` });
const drawing = (file) => readFileSync(areaFile(AREAS, id, `images/${file}`), "utf8");
const save = async (file, node, width, height) => {
  const path = join(AREAS, id, "images", file);
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, Buffer.from(await new ImageResponse(node, { width, height, fonts }).arrayBuffer()));
};

const icon = drawing("icon.svg").replace("<svg ", '<svg width="180" height="180" ').replace(' rx="14"', "");
await save("apple-icon.png", element("div", { display: "flex" }, image(icon, 180, 180)), 180, 180);

await save(
  "og.png",
  element("div", { display: "flex", flexDirection: "column", justifyContent: "space-between", width: 1200, height: 630, background: "#f8e0c9", color: "#08131a", fontFamily: "Noto Sans JP" }, [
    element("div", { display: "flex", flexDirection: "column", padding: "72px 80px 0" }, [
      element("div", { display: "flex", fontSize: 92, lineHeight: 1.2 }, name),
      ...words.shareImage.map((line, index) => element("div", { display: "flex", fontSize: 44, lineHeight: 1.5, marginTop: index === 0 ? 28 : 0 }, line)),
    ]),
    image(drawing("share-scene.svg"), 1200, 260),
  ]),
  1200,
  630,
);
