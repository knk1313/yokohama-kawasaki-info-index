"use client";

import { useEffect } from "react";

type Find = (id: string) => Pick<Element, "scrollIntoView"> | null;

function decoded(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

export function goToHash({ hash, scrollY }: { hash: string; scrollY: number }, find: Find) {
  if (hash.length < 2 || scrollY > 0) return;
  find(decoded(hash.slice(1)))?.scrollIntoView();
}

export function placeLeft({ type, documentPath, path }: { type: string; documentPath: string; path: string }, kept: string | null): number | null {
  if ((type !== "back_forward" && type !== "reload") || documentPath !== path || !kept) return null;
  const place = Number(kept);
  return Number.isFinite(place) ? place : null;
}

type Seen = { scrollY: number; innerHeight: number };

export function stoppedShort({ scrollY, innerHeight }: Seen, left: number): boolean {
  return scrollY < left && scrollY < innerHeight;
}

export function startPlace({ left, hash, ...seen }: { left: number | null; hash: string } & Seen, find: Find, scrollTo: (x: number, y: number) => void) {
  if (left === null) goToHash({ hash, scrollY: seen.scrollY }, find);
  else if (stoppedShort(seen, left)) scrollTo(0, left);
}

function read(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function keep(key: string, place: number) {
  try {
    window.sessionStorage.setItem(key, String(place));
  } catch {
    return;
  }
}

function openedAs(): { type: string; documentPath: string } {
  const [entry] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  if (!entry) return { type: "", documentPath: "" };
  const { pathname, search } = new URL(entry.name);
  return { type: entry.type, documentPath: pathname + search };
}

function address(): string {
  return window.location.pathname + window.location.search;
}

type NamesVisits = { navigation?: { currentEntry: { key: string } | null } };

function placeKey(): string {
  const entry = (window as NamesVisits).navigation?.currentEntry?.key;
  return entry ? `place:${address()}:${entry}` : `place:${address()}`;
}

function kept(): number | null {
  return placeLeft({ ...openedAs(), path: address() }, read(placeKey()));
}

let usedKept = false;

export function GoToHash() {
  useEffect(() => {
    const left = usedKept ? null : kept();
    usedKept = true;
    startPlace(
      { left, hash: window.location.hash, scrollY: window.scrollY, innerHeight: window.innerHeight },
      (id) => document.getElementById(id),
      (x, y) => window.scrollTo(x, y),
    );
  }, []);
  return null;
}

const READER_MOVES = ["wheel", "touchstart", "pointerdown", "keydown", "popstate"];

function followTo(left: number): { stop: () => void; place: () => number } {
  let putAt = window.scrollY;
  const growth = new ResizeObserver(() => {
    window.scrollTo(0, left);
    putAt = window.scrollY;
    if (putAt > left - 1) stop();
  });
  const stop = () => {
    growth.disconnect();
    for (const name of READER_MOVES) window.removeEventListener(name, stop);
  };
  for (const name of READER_MOVES) window.addEventListener(name, stop, { passive: true });
  growth.observe(document.body);
  return { stop, place: () => (window.scrollY === putAt ? left : window.scrollY) };
}

export function KeepPlace() {
  useEffect(() => {
    const opened = placeKey();
    const left = kept();
    const follow = left !== null && stoppedShort(window, left) ? followTo(left) : null;
    const leave = () => keep(placeKey(), follow && placeKey() === opened ? follow.place() : window.scrollY);
    const hide = () => {
      if (document.visibilityState === "hidden") leave();
    };
    window.addEventListener("pagehide", leave);
    document.addEventListener("visibilitychange", hide);
    return () => {
      follow?.stop();
      window.removeEventListener("pagehide", leave);
      document.removeEventListener("visibilitychange", hide);
    };
  }, []);
  return null;
}
