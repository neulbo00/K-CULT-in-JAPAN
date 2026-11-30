#!/usr/bin/env node
"use strict";
const fs = require("node:fs");
const html = fs.readFileSync("index.html", "utf8");
const ids = new Set([...html.matchAll(/\bid=["']([^"']+)["']/g)].map(match => match[1]));
const references = [...html.matchAll(/\$\(["']([^"']+)["']\)/g)].map(match => match[1]);
const missing = [...new Set(references.filter(id => !ids.has(id)))];
if (missing.length) throw new Error("Missing DOM id(s): " + missing.join(", "));

const scripts = [...html.matchAll(/<script\b(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi)];
if (!scripts.length) throw new Error("No inline application script found");
for (const [index, match] of scripts.entries()) {
  new Function(match[1]);
}
if (!html.includes('id="period-preset"') || !html.includes('id="period-help"')) {
  throw new Error("Period controls are incomplete");
}
if (!html.includes('fetch("japan_prefectures.geojson")')) {
  throw new Error("Expected GeoJSON map source is missing");
}
if (!html.includes("function trimTokyoRemoteIslands(geo)") ||
    !html.includes("var mainlandBounds=[138.8,35.3,140.1,36.1]")) {
  throw new Error("Tokyo remote-island display filter is missing");
}
if (!html.includes("8개 권역 합계") || !html.includes("도도부현별 수치 아님")) {
  throw new Error("Map aggregation scope is not explicit");
}
console.log("Frontend validation passed: inline JavaScript syntax and DOM references.");
