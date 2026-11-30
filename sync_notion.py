import json, os, subprocess, sys, urllib.request
from datetime import date, datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parent
ENV=ROOT/".env"
DB="efd10c5f-8d59-4491-b3a7-ff2d177c269e"
SCHEDULE_DB="4883289c-aa60-4f6b-a57d-ad480820f7e0"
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
    return str(url or "").split("?",1)[0].rstrip("/").rsplit("/",1)[-1].replace("-","").lower()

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

def read_payload(path,prefix):
    target=ROOT/path
    if not target.exists(): return None
    try: return json.loads(target.read_text(encoding="utf-8").split("=",1)[1].rsplit(";",1)[0])
    except Exception: return None

def main():
    load_env()
    token=next((os.getenv(k) for k in ("NOTION_API_KEY","NOTION_TOKEN","NOTION_API_TOKEN") if os.getenv(k)),None)
    if not token: raise RuntimeError(".env에 NOTION_API_KEY 또는 NOTION_TOKEN이 필요합니다.")

    generated=datetime.now().astimezone().date().isoformat()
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
    events.sort(key=lambda x:(x["start"] or "9999-99-99",x["name"]))
    event_payload={"generatedAt":generated,"total":len(events),"events":events}
    event_output="window.KDATA="+json.dumps(event_payload,ensure_ascii=False,separators=(",",":"))+";\n"

    schedules=[]
    for page in fetch(token,SCHEDULE_DB):
        if page.get("archived") or page.get("in_trash"): continue
        p=page.get("properties",{})
        require_properties(p,["노출대상","공연일","일정명","이벤트","공연 상태"],"Schedule")
        def prop(name): return value(p.get(name,{}))
        d=prop("공연일"); d=d if isinstance(d,dict) else {}
        schedule_start=(d.get("start") or "")[:10]
        schedule_end=(d.get("end") or "")[:10]
        schedule_status=str(prop("공연 상태") or "").strip()
        is_public=prop("노출대상") is True
        is_historical=bool(schedule_start and (schedule_end or schedule_start)<generated)
        is_closed=schedule_status=="종료"
        # Keep formula-exposed schedules and preserve every past/closed performance in the archive.
        if not (is_public or is_historical or is_closed): continue
        relations=prop("이벤트"); relations=relations if isinstance(relations,list) else []
        item={
            "name":str(prop("일정명") or "").strip(),
            "eventName":str(prop("원문 이벤트명") or "").strip(),
            "venue":str(prop("공연장") or "").strip(),
            "date":schedule_start,
            "dateEnd":schedule_end,
            "time":str(prop("공연 시작시간") or "").strip(),
            "region":str(prop("지역") or "").strip(),
            "category":str(prop("한류 카테고리") or "").strip(),
            "status":schedule_status,
            "certainty":str(prop("일정 확정도") or "").strip(),
            "connection":str(prop("이벤트 연결상태") or "").strip(),
            "source":str(prop("일정 출처") or "").strip(),
            "pageUrl":page.get("url") or notion_url(page.get("id","")),
            "eventUrl":notion_url(relations[0]) if relations else ""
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
    schedules.sort(key=lambda x:(x["date"],x["time"],x["name"]))
    schedule_payload={"generatedAt":generated,"source":"Notion 일본 한류 공연 일정 / 노출대상=true + 과거·종료 이력","total":len(schedules),"schedules":schedules}
    schedule_output="window.KSCHEDULES="+json.dumps(schedule_payload,ensure_ascii=False,separators=(",",":"))+";\n"

    event_ids=unique_page_ids(events,"Event")
    unique_page_ids(schedules,"Schedule")
    orphan_relations=[x for x in schedules if x.get("eventUrl") and notion_page_key(x["eventUrl"]) not in event_ids]
    if orphan_relations:
        examples=", ".join(x.get("name","") for x in orphan_relations[:5])
        raise RuntimeError("Public schedules contain "+str(len(orphan_relations))+" Relation(s) that do not resolve to an exported event master: "+examples)
    missing_relations=sum(1 for x in schedules if not x.get("eventUrl"))
    if missing_relations:
        print("WARNING:",missing_relations,"public schedule(s) have no event Relation; standalone schedule records will remain public.")

    event_old=read_payload("data.js","window.KDATA")
    schedule_old=read_payload("schedule_data.js","window.KSCHEDULES")
    event_changed=not event_old or event_old.get("events")!=events
    schedule_changed=not schedule_old or schedule_old.get("schedules")!=schedules
    if not event_changed and not schedule_changed:
        print("No event or schedule content changes; GitHub update skipped."); return

    if git("branch","--show-current")!="main":
        raise RuntimeError("Safety stop: current branch must be main.")
    # Never absorb unrelated staged work into the automated data commit.
    staged=subprocess.run(["git","diff","--cached","--quiet"],cwd=ROOT)
    if staged.returncode==1:
        raise RuntimeError("Safety stop: staged changes already exist. Commit or unstage them before running sync.")
    if staged.returncode!=0:
        raise RuntimeError("Could not inspect the Git staging area.")
    # Keep both generated files on the same successful sync date.
    (ROOT/"data.js").write_text(event_output,encoding="utf-8",newline="\n")
    (ROOT/"schedule_data.js").write_text(schedule_output,encoding="utf-8",newline="\n")
    paths=["data.js","schedule_data.js"]
    git("add","--",*paths)
    staged_paths=git("diff","--cached","--name-only").splitlines()
    if sorted(staged_paths)!=sorted(paths):
        raise RuntimeError("Safety stop: unexpected staged paths: "+", ".join(staged_paths))
    git("commit","-m","data: sync Notion events and schedules "+generated)
    git("push","origin","main")
    print("Synced",len(events),"events and",len(schedules),"public schedules. GitHub Pages deployment will follow.")

if __name__=="__main__":
    try: main()
    except Exception as e: print("SYNC ERROR:",e,file=sys.stderr); sys.exit(1)
