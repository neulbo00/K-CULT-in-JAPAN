#!/usr/bin/env node
"use strict";
const fs = require("node:fs");
const html = fs.readFileSync("index.html", "utf8");
const ids = new Set([...html.matchAll(/\\bid=["']([^"']+)["']/g)].map(match => match[1]));
const references = [...html.matchAll(/\\$\\(["']([^"']+)["']\\)/g)].map(match => match[1]);
const missing = [...new Set(references.filter(id => !ids.has(id)))];
if (missing.length) throw new Error("Missing DOM id(s): " + missing.join(", "));

const scripts = [...html.matchAll(/<script\\b(?![^>]*\\bsrc=)[^>]*>([\\s\\S]*?)<\\/script>/gi)];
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
console.log("Frontend validation passed: inline JavaScript syntax and DOM references.");
