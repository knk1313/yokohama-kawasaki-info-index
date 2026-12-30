import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { ImageResponse } from "next/dist/compiled/@vercel/og/index.node.js";

const NAME = "横浜・川崎について";
const LINES = ["横浜市と川崎市の", "イベント・公共施設・公園"];
const files = new URL("../node_modules/@fontsource/noto-sans-jp/files/", import.meta.url);
const fonts = readdirSync(files)
  .filter((name) => /-700-normal\.woff$/.test(name))
  .map((name) => ({ name: "Noto Sans JP", weight: 700, style: "normal", data: readFileSync(new URL(name, files)) }));
const element = (type, style, children, props = {}) => ({ type, key: null, props: { ...props, style, children } });
const image = (svg, width, height) => element("img", { width, height }, undefined, { width, height, src: `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}` });
const save = async (path, node, width, height) =>
  writeFileSync(new URL(path, import.meta.url), Buffer.from(await new ImageResponse(node, { width, height, fonts }).arrayBuffer()));

const icon = readFileSync(new URL("../src/app/icon.svg", import.meta.url), "utf8").replace("<svg ", '<svg width="180" height="180" ').replace(' rx="14"', "");
await save("../src/app/apple-icon.png", element("div", { display: "flex" }, image(icon, 180, 180)), 180, 180);

const scene = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="260" viewBox="0 0 1200 260"><circle cx="905" cy="170" r="62" fill="#dc4f33"/><path d="M0 170h1200v90H0z" fill="#8096a6"/><path d="M80 154H760v12H80zM236 40h12v150h-12zM268 40h12v150h-12zM236 70h44v9h-44zM236 112h44v9h-44zM528 40h12v150h-12zM560 40h12v150h-12zM528 70h44v9h-44zM528 112h44v9h-44z" fill="#4f6474"/><path d="M80 152Q180 130 258 46Q404 210 550 46Q650 132 760 152M160 126v28M206 96v58M320 100v54M366 124v30M404 130v24M442 124v30M488 100v54M604 96v58M650 126v28" fill="none" stroke="#4f6474" stroke-width="4"/><path d="M0 200q30-14 60 0t60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0 60 0" fill="none" stroke="#ffffff" stroke-opacity=".5" stroke-width="5"/></svg>`;
await save(
  "../public/og.png",
  element("div", { display: "flex", flexDirection: "column", justifyContent: "space-between", width: 1200, height: 630, background: "#f8e0c9", color: "#08131a", fontFamily: "Noto Sans JP" }, [
    element("div", { display: "flex", flexDirection: "column", padding: "72px 80px 0" }, [
      element("div", { display: "flex", fontSize: 92, lineHeight: 1.2 }, NAME),
      ...LINES.map((line) => element("div", { display: "flex", fontSize: 44, lineHeight: 1.5, marginTop: line === LINES[0] ? 28 : 0 }, line)),
    ]),
    image(scene, 1200, 260),
  ]),
  1200,
  630,
);
