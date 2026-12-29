#!/usr/bin/env python3
"""Collect official statutory articles and judgments into nomusa.references.v1.
No LLM, credentials in environment only. Existing study mappings remain intact.
Standard library only. Local XML import also supported.
"""
import argparse, copy, datetime as dt, hashlib, html, json, os, re, sys, time
import urllib.parse as up
import urllib.request as ur
import xml.etree.ElementTree as ET
from pathlib import Path

API = "https://www.law.go.kr/DRF/"
SEED_NAME = "법령판례_기초데이터.json"
SCHEMA = "nomusa.references.v1"
DATE = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
D8 = DATE.replace("-", "")
CAP = 500_000
def norm(x): return re.sub(r"\s+", "", str(x or ""))
def val(e, k): return plain(e.find(k)) if e is not None else ""
def plain(e):
    if e is None: return ""
    s = "".join(e.itertext())
    s = html.unescape(s)
    # Preserve the line breaks supplied within statutory and judgment text.
    s = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li)>", "\n", s)
    s = re.sub(r"(?i)<(?:p|div|li)(?:\s[^<>]*)?>", "", s)
    return s.strip()
def date8(x):
    x = re.sub(r"[^\d]", "", x or "")
    return x if len(x)==8 and x.isdigit() else ""
def iso(x):
    x=date8(x)
    return f"{x[:4]}-{x[4:6]}-{x[6:]}" if x else ""
def article_key(section):
    m=re.search(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?",section or "")
    return (int(m[1]), int(m[2] or 0)) if m else None
def number_key(e):
    n=val(e,"조문번호") or val(e,"조번호")
    a=val(e,"조문가지번호") or val(e,"조가지번호") or "0"
    if not n.isdigit() or not a.isdigit(): return None
    # API 조문번호 and 조문가지번호 are separate; never infer same-number linkage.
    return (int(n), int(a))
def section(k): return f"제{k[0]}조"+(f"의{k[1]}" if k[1] else "")
def source_name(x): return norm(x)
def canonical(name,k): return "official-law-"+hashlib.sha256((norm(name)+" "+section(k)).encode()).hexdigest()[:22]
def level(name,kind=""):
    if name.endswith("시행령") or kind=="대통령령": return "시행령"
    if name.endswith(("시행규칙","소송규칙","집행규칙")) or kind in ("총리령","부령","대법원규칙"): return "시행규칙"
    return "법률"
def law_url(name,k): return "https://www.law.go.kr/법령/"+up.quote(name,safe="")+"/"+up.quote(section(k),safe="")
def case_no(s):
    m=re.fullmatch(r"\d{2,4}[가-힣]{1,4}\d{1,12}",norm(s))
    return m.group(0) if m else ""
def strip_namespaces(e):
    for n in e.iter(): n.tag = n.tag.rsplit("}",1)[-1]
    return e
def parse_xml(raw):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper(): raise ValueError("DTD/entity XML rejected")
    return strip_namespaces(ET.fromstring(raw))
def unique_exact(rows,name):
    exact=[x for x in rows if norm(val(x,"법령명한글"))==norm(name)]
    candidates=[x for x in exact if date8(val(x,"시행일자")) and date8(val(x,"시행일자"))<=D8 and val(x,"법령일련번호").isdigit()]
    if not candidates:return None
    candidates.sort(key=lambda x:date8(val(x,"시행일자")),reverse=True)
    top=date8(val(candidates[0],"시행일자"))
    exact_versions={val(x,"법령일련번호") for x in candidates if date8(val(x,"시행일자"))==top}
    if len(exact_versions)!=1:raise ValueError("동일 시행일의 복수 판: 수동 확인 필요")
    return candidates[0]
class Client:
    def __init__(self,oc): self.oc=oc;self.count=0
    def call(self,endpoint,**params):
        q={"OC":self.oc,"type":"XML",**params}
        req=ur.Request(API+endpoint+"?"+up.urlencode(q),headers={"User-Agent":"NomusaReferenceCollector/1.0","Accept":"application/xml,text/xml"})
        try:
            with ur.urlopen(req,timeout=35) as r:
                data=r.read(32*1024*1024+1)
                if len(data)>32*1024*1024:raise ValueError("응답 크기 제한")
            root=parse_xml(data)
            if root.tag.lower() in ("html","error","result") or root.find("resultCode") is not None:raise ValueError("공식 XML 응답 없음 또는 인증/요청 오류")
            self.count+=1;time.sleep(.12)
            return root
        except Exception as e:
            # Never print a URL or exception message containing the API credential.
            raise RuntimeError(f"{params.get('target','API')} 요청 실패 ({type(e).__name__})") from None

def law_doc(root,expected=None,expected_date=None):
    law=root if root.tag=="법령" else root.find(".//법령")
    if law is None: raise ValueError("법령 본문 XML 아님")
    info=law.find("기본정보")
    name=val(info,"법령명_한글") or val(info,"법령명한글")
    eff=date8(val(info,"시행일자"))
    kind=val(info,"법종구분")
    if not name or not eff or eff>D8: raise ValueError("법령명·시행일 불명확 또는 미래 시행")
    if expected and norm(expected)!=norm(name):raise ValueError("법령명 불일치")
    if expected_date and eff!=expected_date:raise ValueError("시행일 불일치")
    articles={}
    for n in law.findall("./조문/조문단위"):
        if val(n,"조문여부") and val(n,"조문여부") not in ("조문","Y"):continue
        k=number_key(n) or article_key(val(n,"조문내용"))
        if not k or k[0]<=0:continue
        lines=[]
        for e in n.iter():
            if e.tag in ("조문내용","항내용","호내용","목내용"):
                x=plain(e)
                if x and x not in lines:lines.append(x)
        text="\n".join(lines)
        if not text or len(text)>CAP:continue
        adate=date8(val(n,"조문시행일자")) or eff
        if adate>D8:continue
        if k in articles and articles[k]["text"]!=text:raise ValueError("중복 조문 판별 실패")
        articles[k]={"id":canonical(name,k),"name":name,"section":section(k),"level":level(name,kind),"text":text,
          "note":"","sourceURL":law_url(name,k),"effectiveDate":iso(adate),"origin":"국가법령정보센터 Open API · 조문 전체","sourceType":"official-api","collectedAt":DATE,"articleTitle":val(n,"조문제목"),"links":[]}
    if not articles:raise ValueError("조문 데이터 미확인")
    return name,articles

def case_doc(root,expected_id="",expected_no=""):
    c=root if root.tag in ("PrecService","판례") else root.find(".//PrecService")
    if c is None:c=root
    no=val(c,"사건번호")
    ident=val(c,"판례정보일련번호") or val(c,"판례일련번호")
    if not ident.isdigit() or not no:raise ValueError("판례 일련번호·사건번호 미확인")
    if expected_id and ident!=expected_id:raise ValueError("판례 일련번호 불일치")
    if expected_no and norm(no)!=norm(expected_no):raise ValueError("사건번호 불일치")
    body=val(c,"판례내용")
    if not body or len(body)>CAP:raise ValueError("판례 본문 없음 또는 크기 초과")
    return {"citation":no,"officialTitle":val(c,"사건명"),"decisionDate":iso(val(c,"선고일자")),"court":val(c,"법원명"),
            "issue":val(c,"판시사항"),"holding":val(c,"판결요지"),"relatedProvisions":val(c,"참조조문"),"relatedCases":val(c,"참조판례"),
            "text":body,"sourceURL":"https://www.law.go.kr/precInfoP.do?precSeq="+ident,"sourceId":ident,"sourceType":"official-api","collectedAt":DATE}

def case_target(c):
    q=up.parse_qs(up.urlparse(c.get("sourceURL","")).query)
    idx=(q.get("precSeq") or [""])[0]
    no=case_no(c.get("citation","")) or case_no((q.get("evtNo") or [""])[0])
    return (idx if idx.isdigit() else "",no)
def patch_laws(data,docs):
    originals={}
    for name,articles in docs.items():
        originals.update({(norm(name),k):r for k,r in articles.items()})
    existing={r["id"]:r for r in data["laws"]}
    for r in list(existing.values()):
        k=article_key(r.get("section"))
        official=originals.get((norm(r.get("name")),k))
        if official:
            current_id=r["id"]; old_note=r.get("note",""); old_section=r["section"]; old_links=r.get("links",[])
            r.update(copy.deepcopy(official));r.update(id=current_id,section=old_section,note=old_note,links=old_links)
    for r in originals.values():
        old=existing.get(r["id"],{})
        new=copy.deepcopy(r);new["links"]=old.get("links",[])
        existing[r["id"]]=new
    data["laws"]=list(existing.values())
    return originals
def link_rows(data,root,name):
    # Only structured official API relation groups with exactly one anchor article.
    # If the response structure is different, do not guess; report zero additions.
    lookup={}
    for x in data["laws"]:
        k=article_key(x["section"])
        if k:lookup.setdefault((norm(x["name"]),k),[]).append(x)
    count=0
    for group in root.iter():
        if group.tag not in ("인용조문삼단비교","위임조문삼단비교","삼단비교조문","조문","삼단비교단위"):continue
        anchors=group.findall(".//법률조문")
        if len(anchors)!=1:continue
        k=number_key(anchors[0]) or article_key(val(anchors[0],"조내용"))
        if not k:continue
        parents=lookup.get((norm(name),k),[])
        if not parents:continue
        for tag,suffix in (("시행령조문"," 시행령"),("시행규칙조문"," 시행규칙")):
            for child in group.findall(".//"+tag):
                ck=number_key(child) or article_key(val(child,"조내용"))
                # An explicit law name in the returned data wins; otherwise standard
                # paired title is allowed ONLY within the explicit grouped API relation.
                childname=val(child,"법령명") or name+suffix
                if not ck:continue
                children=lookup.get((norm(childname),ck),[])
                for p in parents:
                    for c in children:
                        if c["id"]!=p["id"] and c["id"] not in p["links"]:
                            p["links"].append(c["id"]); count+=1
    return count

def integrity(d):
    if d.get("schema")!=SCHEMA: raise ValueError("schema mismatch")
    for key in ("laws","cases","topics"):
        ids=[x["id"] for x in d[key]]
        if len(ids)!=len(set(ids)):raise ValueError(key+" 중복 ID")
    laws={x["id"] for x in d["laws"]};cases={x["id"] for x in d["cases"]}
    for item in d["laws"]:
        if not set(item.get("links",[]))<=laws:raise ValueError("법령 연결 대상 없음")
    for item in d["cases"]:
        if not set(item.get("lawIds",[]))<=laws:raise ValueError("판례 조문 연결 대상 없음")
    for item in d["topics"]:
        if not set(item.get("lawIds",[]))<=laws or not set(item.get("caseIds",[]))<=cases:raise ValueError("논점 연결 대상 없음")

def update(data,client=None,folder=None,all_laws=True,cases=True,relations=True):
    docs={}; versions={}; reports=[]; case_cache={}; local_cases={}; local_relations=[]
    if folder:
        for p in sorted(Path(folder).rglob("*.xml")):
            try:
                root=parse_xml(p.read_bytes())
                if root.tag=="법령":
                    name,items=law_doc(root)
                    for v in items.values():v.update(sourceType="official-xml-import",origin="반입 법령 XML · 공식 자료 형식, 직접 대조 필요")
                    docs[name]=items
                elif val(root,"판례정보일련번호") or root.tag in ("PrecService","판례"):
                    c=case_doc(root);c["sourceType"]="official-xml-import";local_cases[c["sourceId"]]=c;local_cases[norm(c["citation"])]=c
                else:local_relations.append(root)
            except Exception as e:reports.append(f"XML {p.name}: {type(e).__name__} · 확인 필요")
    if client:
        base=sorted(set(data.get("catalog",[]))) if all_laws else sorted({r["name"] for r in data["laws"]})
        requested=set(base)|{r["name"] for r in data["laws"]}
        if all_laws:
            for n in base:
                if not n.endswith(("헌법","시행령","시행규칙","소송법","집행법")) and n!="민법":
                    requested.update((n+" 시행령",n+" 시행규칙"))
            requested.update(("민사소송규칙","민사집행규칙"))
        for n in sorted(requested):
            try:
                root=client.call("lawSearch.do",target="eflaw",query=n,display=100,page=1)
                item=unique_exact(root.findall(".//law"),n)
                if item is None:
                    if n in base or n in {r["name"] for r in data["laws"]}:reports.append(n+": 정확한 현행 법령 없음")
                    continue
                mst=val(item,"법령일련번호");eff=date8(val(item,"시행일자"))
                root=client.call("lawService.do",target="eflaw",MST=mst,efYd=eff)
                name,items=law_doc(root,n,eff);docs[name]=items;versions[name]=(mst,eff)
                print(f"법령 수집: {name} ({len(items)}개)")
            except Exception as e:reports.append(n+": "+str(e))
    patch_laws(data,docs)
    linked=0
    if relations and client:
        for name,(mst,eff) in versions.items():
            if level(name)!="법률":continue
            for kind in (1,2):
                try:linked+=link_rows(data,client.call("lawService.do",target="thdCmp",MST=mst,knd=kind),name)
                except Exception:reports.append(name+": 3단 관계 수집 실패")
    if relations:
        for root in local_relations:
            # No guessing from filenames: use only explicit parent law name in official XML.
            info=root.find(".//기본정보");name=val(info,"법령명")
            if name:linked+=link_rows(data,root,name)
    if cases:
        for c in data["cases"]:
            idx,no=case_target(c)
            if not idx and not no:continue
            key=idx or no
            try:
                result=local_cases.get(idx) or local_cases.get(no) or case_cache.get(key)
                if result is None and client:
                    if not idx:
                        search=client.call("lawSearch.do",target="prec",nb=no,display=100)
                        rows=[x for x in search.findall(".//prec") if norm(val(x,"사건번호"))==no]
                        ids={val(x,"판례일련번호") for x in rows if val(x,"판례일련번호").isdigit()}
                        if len(ids)!=1:raise ValueError("정확히 일치하는 사건번호 결과가 하나가 아님")
                        idx=ids.pop()
                    result=case_doc(client.call("lawService.do",target="prec",ID=idx),idx,no)
                    case_cache[key]=result
                if not result:continue
                if no and norm(result["citation"])!=no:raise ValueError("사건번호 불일치")
                if idx and result["sourceId"]!=idx:raise ValueError("일련번호 불일치")
                c.update(copy.deepcopy(result))
            except Exception as e:reports.append(c["title"]+": "+str(e))
    integrity(data)
    filled_law=sum(bool(x.get("text")) for x in data["laws"])
    filled_case=sum(bool(x.get("text")) for x in data["cases"])
    linked_total=sum(len(x.get("links",[])) for x in data["laws"])
    data["updated"]=DATE
    return {"date":DATE,"law_documents":len(docs),"law_records":len(data["laws"]),"law_full_text":filled_law,"case_records":len(data["cases"]),"case_full_text":filled_case,"link_count":linked_total,"new_links":linked,"requests":client.count if client else 0,"warnings":reports}
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file",default=SEED_NAME,help="기존 JSON 파일 (갱신 대상)")
    parser.add_argument("--out",default=None,help="다른 출력 JSON 파일")
    parser.add_argument("--xml-folder",help="공식 사이트에서 받은 XML 폴더 (OC 없이 사용할 수 있음)")
    parser.add_argument("--scope",choices=["all","references"],default="all")
    parser.add_argument("--no-cases",action="store_true")
    parser.add_argument("--no-relations",action="store_true")
    args=parser.parse_args()
    p=Path(args.file);out=Path(args.out) if args.out else p
    oc=os.environ.get("LAW_OC","").strip()
    if not oc and not args.xml_folder:
        if not sys.stdin.isatty():parser.error("LAW_OC 환경변수 또는 --xml-folder 필요")
        import getpass;oc=getpass.getpass("법제처 Open API OC (표시되지 않음): ").strip()
        if not oc:parser.error("OC 또는 XML 폴더 필요")
    d=json.loads(p.read_text(encoding="utf-8"));integrity(d)
    report=update(d,Client(oc) if oc else None,args.xml_folder,args.scope=="all",not args.no_cases,not args.no_relations)
    if report["law_documents"]==0 and report["case_full_text"]==0:raise SystemExit("공식 원문을 수집하지 못했습니다. 기존 JSON은 변경하지 않습니다.")
    encoded=json.dumps(d,ensure_ascii=False,indent=2)
    if len(encoded.encode())>100*1024*1024:raise SystemExit("100MB 초과. 기존 JSON은 변경하지 않습니다.")
    temp=out.with_suffix(".tmp");temp.write_text(encoded,encoding="utf-8");temp.replace(out)
    Path("법령판례_수집결과.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="warnings"},ensure_ascii=False));print("미수록·오류:",len(report["warnings"]),"건 (수집결과 파일 참조)")
if __name__=="__main__": main()
