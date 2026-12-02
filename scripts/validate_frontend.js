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
if (!html.includes('fetch("japan_prefectures.geojson")') ||
    !html.includes('src="venue_data.js"') ||
    !html.includes('id="venue-map-canvas"')) {
  throw new Error("Venue map data or canvas is missing");
}
if (!html.includes("function initVenueMap()") ||
    !html.includes("function transformNationalPoint") ||
    !html.includes("function trimTokyoRemoteIslands(geo)")) {
  throw new Error("Venue map initialization or national schematic transforms are missing");
}
if (!html.includes("고유 이벤트 수") || !html.includes('verification==="검증 완료"') ||
    !html.includes("v.mapVisible===true") ||
    !html.includes("function venueUnlinkedEventCount(venue)") ||
    !html.includes("이벤트 연결 미확인") ||
    !html.includes("지도 대상 일정") ||
    !html.includes("function venueSessionColor(count)") ||
    !html.includes("공연 회차 수") ||
    !html.includes("11회 이상")) {
  throw new Error("Venue map eligibility, relation transparency or unique-event marker sizing is missing");
}
if (!html.includes("var inRange=regionRows.filter(function(v){return venueSchedules(v).length>0;});") ||
    !html.includes("선택 기간에 공개 일정이 있는 장소가 없습니다.")) {
  throw new Error("Venue map must hide zero-schedule locations for the selected period and explain an empty result");
}
console.log("Frontend validation passed: inline JavaScript syntax and DOM references.");
