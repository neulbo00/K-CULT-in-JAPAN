import json, os, subprocess, sys, urllib.request
from datetime import date, datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parent
ENV=ROOT/".env"
DB="efd10c5f-8d59-4491-b3a7-ff2d177c269e"
SCHEDULE_DB="4883289c-aa60-4f6b-a57d-ad480820f7e0"
VENUE_DB="4287137a-5ca9-81d7-8e08-000bb520e584"
FIELDS={"name":"이벤트명","type":"이벤트 유형","date":"공연 날짜","category":"한류 카테고리","promoter":"프로모터","source":"공식 출처","artist":"관련 아티스트"}

def load_env():
    if not ENV.exists(): raise RuntimeError(".env 파일이 없습니다.")
    for line in ENV.read_text(encoding="utf-8-sig").splitlines():
        line=line.strip()
        if line and not line.startswith("#") and "=" in line:
            k,v=line.split("=",1); os.environ.setdefault(k.strip(),v.strip().strip('"').strip("'"))

def value(p):
    t=p.get("type","")
    if t in ("title","rich_text"): return "".join(x.get("plain_text","") for x in p.get(t,[]))
    if t in ("select","status"): return (p.get(t) or {}).get("name","")
    if t=="url": return p.get("url") or ""
    if t=="number": return p.get("number")
    if t=="date": return p.get("date") or {}
    if t=="checkbox": return bool(p.get("checkbox"))
    if t=="formula":
        f=p.get("formula") or {}
        return f.get(f.get("type"))
    if t=="relation": return [x.get("id","") for x in p.get("relation",[])]
    if t=="multi_select": return ", ".join(x.get("name","") for x in p.get(t,[]))
    return ""

def post(url,token,payload):
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+token,"Notion-Version":"2025-09-03","Content-Type":"application/json"},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=45) as r: return json.loads(r.read())
    except Exception as e: raise RuntimeError("Notion API request failed: "+str(e))

def fetch(token,db):
    urls=["https://api.notion.com/v1/data_sources/"+db+"/query","https://api.notion.com/v1/databases/"+db+"/query"]
    url=urls[0]; rows=[]; cursor=None
    while True:
        body={"page_size":100}
        if cursor: body["start_cursor"]=cursor
        try: result=post(url,token,body)
        except RuntimeError:
            if url!=urls[0]: raise
            url=urls[1]; result=post(url,token,body)
        rows.extend(result.get("results",[]))
        if not result.get("has_more"): return rows
        cursor=result.get("next_cursor")
        if not cursor: raise RuntimeError("Notion pagination cursor missing")

def notion_url(page_id):
    return "https://www.notion.so/"+page_id.replace("-","") if page_id else ""

def notion_page_key(url):
    segment=str(url or "").split("?",1)[0].rstrip("/").rsplit("/",1)[-1]
    candidate=segment[-32:]
    return candidate.lower() if len(candidate)==32 and all(c in "0123456789abcdefABCDEF" for c in candidate) else segment.replace("-","").lower()

def require_properties(properties, names, label):
    missing=[name for name in names if name not in properties]
    if missing:
        raise RuntimeError(label+" DB properties missing: "+", ".join(missing)+" (Notion property names may have changed)")

def unique_page_ids(rows, label):
    seen=set()
    for row in rows:
        key=notion_page_key(row.get("pageUrl"))
        if not key:
            raise RuntimeError(label+" record has no Notion page ID: "+str(row.get("name","")))
        if key in seen:
            raise RuntimeError(label+" duplicate Notion page ID: "+key)
        seen.add(key)
    return seen

def git(*args):
    p=subprocess.run(["git",*args],cwd=ROOT,text=True,capture_output=True)
    if p.returncode: raise RuntimeError("git "+" ".join(args)+" failed: "+p.stderr.strip())
    return p.stdout.strip()

def validate_staged_paths(staged_paths, allowed_paths):
    """Allow any changed subset of generated files, but never unrelated paths."""
    unexpected=sorted(set(staged_paths)-set(allowed_paths))
    if unexpected:
        raise RuntimeError("Safety stop: unexpected staged paths: "+", ".join(unexpected))
    return sorted(set(staged_paths))

def should_publish(content_changed, generated_worktree_changed):
    """Publish changed Notion content or generated files pending from an earlier run."""
    return bool(content_changed or generated_worktree_changed)

def read_payload(path,prefix):
    target=ROOT/path
    if not target.exists(): return None
    try: return json.loads(target.read_text(encoding="utf-8").split("=",1)[1].rsplit(";",1)[0])
    except Exception: return None

def guard_against_sharp_drop(label, current_count, previous_count, ratio, allow_large_drop=False):
    """Stop accidental bulk data loss relative to the last generated snapshot."""
    if allow_large_drop or previous_count is None or previous_count <= 0:
        return
    if current_count < previous_count * ratio:
        raise RuntimeError(
            "Safety stop: " + label + " dropped from " + str(previous_count) +
            " to " + str(current_count) + " (minimum retained ratio " +
            str(round(ratio * 100)) + "%). Review the source data; set "
            "SYNC_ALLOW_LARGE_DROP=1 only for an intentional, reviewed reduction."
        )

def main():
    load_env()
    token=next((os.getenv(k) for k in ("NOTION_API_KEY","NOTION_TOKEN","NOTION_API_TOKEN") if os.getenv(k)),None)
    if not token: raise RuntimeError(".env에 NOTION_API_KEY 또는 NOTION_TOKEN이 필요합니다.")

    generated=datetime.now().astimezone().date().isoformat()
    event_old=read_payload("data.js","window.KDATA")
    schedule_old=read_payload("schedule_data.js","window.KSCHEDULES")
    venue_old=read_payload("venue_data.js","window.KVENUES")
    events=[]
    for page in fetch(token,DB):
        if page.get("archived") or page.get("in_trash"): continue
        p=page.get("properties",{})
        require_properties(p,list(FIELDS.values()),"Event")
        v={k:value(p.get(n,{})) for k,n in FIELDS.items()}
        d=v["date"] if isinstance(v["date"],dict) else {}
        item={"name":str(v["name"] or "").strip(),"type":str(v["type"] or "").strip(),"start":(d.get("start") or "")[:10],"end":(d.get("end") or "")[:10],"category":str(v["category"] or "").strip(),"promoter":str(v["promoter"] or "").strip(),"source":str(v["source"] or "").strip(),"artist":str(v["artist"] or "").strip(),"pageUrl":notion_url(page.get("id",""))}
        if not item["name"]:
            raise RuntimeError("Event record has an empty title; refusing to publish incomplete data.")
        if item["start"]: date.fromisoformat(item["start"])
        if item["end"]: date.fromisoformat(item["end"])
        if item["end"] and (not item["start"] or item["end"]<item["start"]):
            raise RuntimeError("Event date range is invalid: "+item["name"]+" ("+item["start"]+" ~ "+item["end"]+")")
        events.append(item)
    minimum=int(os.getenv("SYNC_MIN_RECORDS","250"))
    if len(events)<minimum: raise RuntimeError("Safety stop: "+str(len(events))+" event records; minimum "+str(minimum))
    ratio=float(os.getenv("SYNC_MIN_COUNT_RATIO","0.75"))
    if not 0 < ratio <= 1:
        raise RuntimeError("SYNC_MIN_COUNT_RATIO must be greater than 0 and at most 1.")
    allow_large_drop=os.getenv("SYNC_ALLOW_LARGE_DROP","").strip().lower() in ("1","true","yes")
    guard_against_sharp_drop("event master records",len(events),len(event_old.get("events",[])) if event_old else None,ratio,allow_large_drop)
    events.sort(key=lambda x:(x["start"] or "9999-99-99",x["name"]))
    event_payload={"generatedAt":generated,"total":len(events),"events":events}
    event_output="window.KDATA="+json.dumps(event_payload,ensure_ascii=False,separators=(",",":"))+";\n"

    schedules=[]
    for page in fetch(token,SCHEDULE_DB):
        if page.get("archived") or page.get("in_trash"): continue
        p=page.get("properties",{})
        require_properties(p,["노출대상","공연일","일정명","이벤트","개최 장소"],"Schedule")
        def prop(name): return value(p.get(name,{}))
        # Match the public Notion view: expose only rows whose formula checkbox is true.
        exposure=prop("노출대상")
        if exposure is not True:
            # Diagnostic only: preserve the public filter while making excluded ME:I WAY
            # rows inspectable in the local sync log. This helps distinguish a false
            # Notion formula result from a formula/API type-handling problem.
            schedule_title=str(prop("일정명") or "").strip()
            if "ME:I WAY" in schedule_title:
                schedule_date=prop("공연일")
                schedule_date=schedule_date if isinstance(schedule_date,dict) else {}
                event_relations=prop("이벤트")
                venue_relations=prop("개최 장소")
                print(
                    "DIAGNOSTIC: excluded ME:I WAY schedule | "
                    f"title={schedule_title!r} | date={schedule_date.get('start','')!r} | "
                    f"노출대상={exposure!r} (type={type(exposure).__name__}) | "
                    f"event_relations={len(event_relations) if isinstance(event_relations,list) else 'invalid'} | "
                    f"venue_relations={len(venue_relations) if isinstance(venue_relations,list) else 'invalid'} | "
                    f"status={prop('공연 상태')!r} | certainty={prop('일정 확정도')!r} | "
                    f"connection={prop('이벤트 연결상태')!r}"
                )
            continue
        d=prop("공연일"); d=d if isinstance(d,dict) else {}
        relations=prop("이벤트"); relations=relations if isinstance(relations,list) else []
        venue_relations=prop("개최 장소"); venue_relations=venue_relations if isinstance(venue_relations,list) else []
        if len(venue_relations)>1:
            raise RuntimeError("A public schedule is linked to multiple venue master records: "+str(prop("일정명")))
        item={
            "name":str(prop("일정명") or "").strip(),
            "eventName":str(prop("원문 이벤트명") or "").strip(),
            "venue":str(prop("공연장") or "").strip(),
            "date":(d.get("start") or "")[:10],
            "dateEnd":(d.get("end") or "")[:10],
            "time":str(prop("공연 시작시간") or "").strip(),
            "region":str(prop("지역") or "").strip(),
            "category":str(prop("한류 카테고리") or "").strip(),
            "status":str(prop("공연 상태") or "").strip(),
            "certainty":str(prop("일정 확정도") or "").strip(),
            "connection":str(prop("이벤트 연결상태") or "").strip(),
            "source":str(prop("일정 출처") or "").strip(),
            "pageUrl":page.get("url") or notion_url(page.get("id","")),
            "eventUrl":notion_url(relations[0]) if relations else "",
            "venueUrl":notion_url(venue_relations[0]) if venue_relations else ""
        }
        if not item["name"] or not item["date"]:
            raise RuntimeError("Public schedule is missing its title or show date; refusing to silently omit it: "+str(item["name"]))
        date.fromisoformat(item["date"])
        if item["dateEnd"]:
            date.fromisoformat(item["dateEnd"])
            if item["dateEnd"]<item["date"]:
                raise RuntimeError("Schedule date range is invalid: "+item["name"]+" ("+item["date"]+" ~ "+item["dateEnd"]+")")
        schedules.append(item)
    min_schedules=int(os.getenv("SYNC_MIN_SCHEDULES","100"))
    if len(schedules)<min_schedules:
        raise RuntimeError("Safety stop: "+str(len(schedules))+" public schedule records; minimum "+str(min_schedules))
    guard_against_sharp_drop("public schedules",len(schedules),len(schedule_old.get("schedules",[])) if schedule_old else None,ratio,allow_large_drop)
    schedules.sort(key=lambda x:(x["date"],x["time"],x["name"]))
    schedule_payload={"generatedAt":generated,"source":"Notion 일본 한류 공연 일정 / 노출대상=true","total":len(schedules),"schedules":schedules}
    schedule_output="window.KSCHEDULES="+json.dumps(schedule_payload,ensure_ascii=False,separators=(",",":"))+";\n"

    # Build the reverse venue schedule list from the public schedule export only.
    # The Notion reverse Relation can lag or include non-public rows, so it is not
    # a safe source for public venue_data.js links.
    public_schedule_urls_by_venue={}
    for schedule in schedules:
        venue_key=notion_page_key(schedule.get("venueUrl"))
        if venue_key:
            public_schedule_urls_by_venue.setdefault(venue_key,[]).append(schedule["pageUrl"])

    venues=[]
    for page in fetch(token,VENUE_DB):
        if page.get("archived") or page.get("in_trash"): continue
        p=page.get("properties",{})
        required=["장소명","장소 유형","위치 검증 상태","지도 표시","위도","경도","개별 일정","권역","도도부현","시구정촌","공식 주소","공식 사이트","주소 출처 URL","좌표 확인 출처 URL","좌표 기준","정규화 상태","검색명·별칭","원문 표기 예시"]
        require_properties(p,required,"Venue")
        def venue_prop(name): return value(p.get(name,{}))
        linked_schedules=venue_prop("개별 일정")
        linked_schedules=linked_schedules if isinstance(linked_schedules,list) else []
        lat=venue_prop("위도"); lng=venue_prop("경도")
        map_visible=venue_prop("지도 표시") is True
        verification=str(venue_prop("위치 검증 상태") or "").strip()
        normalized=str(venue_prop("정규화 상태") or "").strip()
        address=str(venue_prop("공식 주소") or "").strip()
        coordinate_source=str(venue_prop("좌표 확인 출처 URL") or "").strip()
        if map_visible and (verification!="검증 완료" or normalized!="정규화 완료" or not address or not coordinate_source or not isinstance(lat,(int,float)) or not isinstance(lng,(int,float))):
            raise RuntimeError("Venue map visibility requires a normalized venue, verified address, coordinate source and valid coordinates: "+str(venue_prop("장소명")))
        item={
            "name":str(venue_prop("장소명") or "").strip(),
            "type":str(venue_prop("장소 유형") or "").strip(),
            "region":str(venue_prop("권역") or "").strip(),
            "prefecture":str(venue_prop("도도부현") or "").strip(),
            "city":str(venue_prop("시구정촌") or "").strip(),
            "address":address,
            "lat":lat if isinstance(lat,(int,float)) else None,
            "lng":lng if isinstance(lng,(int,float)) else None,
            "officialSite":str(venue_prop("공식 사이트") or "").strip(),
            "addressSource":str(venue_prop("주소 출처 URL") or "").strip(),
            "coordinateSource":coordinate_source,
            "coordinateBasis":str(venue_prop("좌표 기준") or "").strip(),
            "verification":verification,
            "normalized":normalized,
            "mapVisible":map_visible,
            "aliases":str(venue_prop("검색명·별칭") or "").strip(),
            "rawLabel":str(venue_prop("원문 표기 예시") or "").strip(),
            "scheduleUrls":public_schedule_urls_by_venue.get(notion_page_key(notion_url(page.get("id",""))),[]),
            "pageUrl":notion_url(page.get("id",""))
        }
        if not item["name"]:
            raise RuntimeError("Venue record has an empty title; refusing to publish incomplete data.")
        if item["lat"] is not None and not -90<=item["lat"]<=90:
            raise RuntimeError("Venue latitude is outside valid bounds: "+item["name"])
        if item["lng"] is not None and not -180<=item["lng"]<=180:
            raise RuntimeError("Venue longitude is outside valid bounds: "+item["name"])
        venues.append(item)

    minimum_venues=int(os.getenv("SYNC_MIN_VENUES","100"))
    if len(venues)<minimum_venues:
        raise RuntimeError("Safety stop: "+str(len(venues))+" venue master records; minimum "+str(minimum_venues))
    guard_against_sharp_drop("venue master records",len(venues),len(venue_old.get("venues",[])) if venue_old else None,ratio,allow_large_drop)
    venue_ids=unique_page_ids(venues,"Venue")
    schedule_by_key={notion_page_key(x["pageUrl"]):x for x in schedules}
    venue_relation_errors=[]
    for venue in venues:
        venue_key=notion_page_key(venue["pageUrl"])
        for schedule_url in venue["scheduleUrls"]:
            schedule_key=notion_page_key(schedule_url)
            schedule=schedule_by_key.get(schedule_key)
            if schedule and notion_page_key(schedule.get("venueUrl"))!=venue_key:
                venue_relation_errors.append(schedule.get("name",""))
    if venue_relation_errors:
        raise RuntimeError("Venue ↔ schedule Relation mismatch: "+", ".join(venue_relation_errors[:5]))
    missing_venue_relations=[x for x in schedules if not x.get("venueUrl")]
    previous_linked_venues=sum(1 for x in (schedule_old or {}).get("schedules",[]) if x.get("venueUrl"))
    current_linked_venues=len(schedules)-len(missing_venue_relations)
    guard_against_sharp_drop("schedules linked to venue masters",current_linked_venues,previous_linked_venues if schedule_old else None,ratio,allow_large_drop)
    orphan_venue_relations=[x for x in schedules if x.get("venueUrl") and notion_page_key(x["venueUrl"]) not in venue_ids]
    if orphan_venue_relations:
        raise RuntimeError("Public schedules contain "+str(len(orphan_venue_relations))+" venue Relation(s) that do not resolve to an exported venue master.")
    if missing_venue_relations:
        print("WARNING:",len(missing_venue_relations),"public schedule(s) have no venue master Relation; these will not appear as venue map points.")
    venue_payload={"generatedAt":generated,"source":"Notion 일본 한류 개최 장소","total":len(venues),"venues":venues}
    venue_output="window.KVENUES="+json.dumps(venue_payload,ensure_ascii=False,separators=(",",":"))+";\n"

    event_ids=unique_page_ids(events,"Event")
    unique_page_ids(schedules,"Schedule")
    orphan_relations=[x for x in schedules if x.get("eventUrl") and notion_page_key(x["eventUrl"]) not in event_ids]
    if orphan_relations:
        examples=", ".join(x.get("name","") for x in orphan_relations[:5])
        raise RuntimeError("Public schedules contain "+str(len(orphan_relations))+" Relation(s) that do not resolve to an exported event master: "+examples)
    missing_relations=sum(1 for x in schedules if not x.get("eventUrl"))
    if missing_relations:
        print("WARNING:",missing_relations,"public schedule(s) have no event Relation; standalone schedule records will remain public.")

    event_changed=not event_old or event_old.get("events")!=events
    schedule_changed=not schedule_old or schedule_old.get("schedules")!=schedules
    venue_changed=not venue_old or venue_old.get("venues")!=venues
    content_changed=event_changed or schedule_changed or venue_changed

    # Never absorb unrelated staged work into the automated data commit.
    staged=subprocess.run(["git","diff","--cached","--quiet"],cwd=ROOT)
    if staged.returncode==1:
        raise RuntimeError("Safety stop: staged changes already exist. Commit or unstage them before running sync.")
    if staged.returncode!=0:
        raise RuntimeError("Could not inspect the Git staging area.")

    paths=["data.js","schedule_data.js","venue_data.js"]
    worktree=subprocess.run(["git","diff","--quiet","HEAD","--",*paths],cwd=ROOT)
    if worktree.returncode==0:
        generated_worktree_changed=False
    elif worktree.returncode==1:
        generated_worktree_changed=True
    else:
        raise RuntimeError("Could not inspect generated-file changes against HEAD.")

    if not should_publish(content_changed,generated_worktree_changed):
        print("No event, schedule or venue content changes; GitHub update skipped."); return

    current_branch=git("branch","--show-current").strip()
    allow_non_main=os.getenv("SYNC_ALLOW_NON_MAIN","").strip().lower() in ("1","true","yes")
    if current_branch!="main" and not allow_non_main:
        raise RuntimeError("Safety stop: current branch must be main. Set SYNC_ALLOW_NON_MAIN=1 only for an intentional feature-branch test.")
    if not current_branch:
        raise RuntimeError("Safety stop: could not determine the current Git branch.")
    # Keep all generated data files on the same successful sync date.
    (ROOT/"data.js").write_text(event_output,encoding="utf-8",newline="\n")
    (ROOT/"schedule_data.js").write_text(schedule_output,encoding="utf-8",newline="\n")
    (ROOT/"venue_data.js").write_text(venue_output,encoding="utf-8",newline="\n")
    git("add","--",*paths)
    staged_paths=git("diff","--cached","--name-only").splitlines()
    staged_paths=validate_staged_paths(staged_paths,paths)
    if not staged_paths:
        print("No generated file changes to commit; GitHub update skipped.")
        return
    git("commit","-m","data: sync Notion events, schedules and venues "+generated)
    git("push","origin",current_branch)
    print("Synced",len(events),"events,",len(schedules),"public schedules and",len(venues),"venue master records on branch",current_branch+".")
    if current_branch=="main": print("GitHub Pages deployment will follow.")
    else: print("Feature-branch sync only. GitHub Pages is unchanged.")

if __name__=="__main__":
    try: main()
    except Exception as e: print("SYNC ERROR:",e,file=sys.stderr); sys.exit(1)
