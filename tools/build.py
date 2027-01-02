#!/usr/bin/env python3
"""Build a complete static PWA release from the standalone app.html. Python 3 stdlib only."""
import argparse, hashlib, json, pathlib, shutil, datetime, re, sys
ROOT=pathlib.Path(__file__).resolve().parent.parent
PWA=ROOT/'pwa'
def digest(b):return hashlib.sha256(b).hexdigest()
def replace(s,a,b,name):
    if s.count(a)!=1: raise RuntimeError(f'원본과 업데이트 연결점이 맞지 않습니다 ({name}): {s.count(a)}개. 기존 app.html을 확인하세요.')
    return s.replace(a,b,1)
def inject(s,build,label):
    if 'nomusa-pwa-build' in s:raise RuntimeError('이미 배포용으로 가공된 index.html입니다. 원본 app.html을 사용하세요.')
    # Existing file manager uses the authoritative whitelist and flushes drafts.
    anchor="function pack(scope='all',storage=collect(scope)){return {format:'nomusa-local',version:1,scope,savedAt:now(),storage}}"
    bridge="""
window.nomusaUpdateData={
 isBusy:()=>busy,
 snapshot:async()=>{
  if(!S||busy)throw Error('저장 작업이 진행 중입니다.');
  void get.call(S,'nomusa_v2_config');
  window.flushStudyDrafts?.();window.flushTabletNotes?.();
  // Read each persisted key through the existing validated backup contract.
  const data=collect('all',false);
  validateStorage(data);
  return pack('all',data);
 },
 openBackup:()=>document.getElementById('nlf-open')?.click()
};
"""
    s=replace(s,anchor,anchor+'\n'+bridge,'학습 기록 스냅샷')
    s=replace(s,"return {settings,clean,grade,reserve,release,record,event,canRun,open,plan,rates,estimate,totals,held};","return {settings,clean,grade,reserve,release,record,event,canRun,open,plan,rates,estimate,totals,held,isBusy:()=>active.size>0||flying.size>0||batchBusy};",'AI 실행 상태')
    marker='/* interrupted saves reconcile results from the common inbox on next launch */'
    guard="""window.nomusaUpdateSafety=()=>({
 home:page==='home'&&!!document.getElementById('h-top5'),
 busy:!!(gdBusy||lwBusy||exQueueBusy||psTimer||coachBusy||window.AICost?.isBusy?.())
});\n"""
    s=replace(s,marker,guard+marker,'채점/시험 진행 상태')
    s=replace(s,"window.flushTabletNotes=()=>{if(dirty&&pointer===null)save(true)};","window.nomusaInkUpdateSafety=()=>({busy:pointer!==null||batching||requests.size>0||storageBlocked,dirty});window.flushTabletNotes=()=>{if(dirty&&pointer===null)save(true)};",'필기/OCR 안전 상태')
    s=replace(s,"+hubTile('h-cost','₩','AI 비용 관리','모델 자동 선택 · 토큰 · 한도 · 일괄 채점')","+hubTile('h-cost','₩','AI 비용 관리','모델 자동 선택 · 토큰 · 한도 · 일괄 채점')+hubTile('h-update','↻','앱 업데이트','자동 버전 확인 · 오프라인 설치 · 백업')",'홈 메뉴')
    s=replace(s,"['h-cost',()=>window.AICost.open()]]","['h-cost',()=>window.AICost.open()],['h-update',()=>window.NOMUSA_PWA?.open()]]",'홈 메뉴 클릭')
    s=replace(s,'<button data-tool="cost-open">AI 비용 관리</button>','<button data-tool="cost-open">AI 비용 관리</button><button data-tool="pwa-update">앱 업데이트</button>','설정 메뉴')
    s=replace(s,"else if(id==='cost-open')window.AICost.open();else","else if(id==='cost-open')window.AICost.open();else if(id==='pwa-update')window.NOMUSA_PWA?.open();else",'설정 메뉴 클릭')
    # Build-specific URL protects old tabs from mixed shell assets.
    from html import escape
    head=f'''<meta name="nomusa-pwa-build" content="{escape(build,quote=True)}">
<meta name="nomusa-pwa-version" content="{escape(label,quote=True)}">
<meta name="theme-color" content="#5146d8">
<meta name="apple-mobile-web-app-capable" content="yes">
<link rel="manifest" href="./manifest.webmanifest">
<link rel="apple-touch-icon" href="./icons/apple-touch-icon.png">
<link rel="icon" href="./icons/icon-192.png">
<script src="./pwa.js?build={build}" defer></script>
'''
    return replace(s,'<meta charset="utf-8">','<meta charset="utf-8">\n'+head,'HTML head')
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',default=str(ROOT/'app.html'));p.add_argument('--out',default=str(ROOT/'docs'))
    p.add_argument('--label',default='1.0.0');p.add_argument('--notes',default='학습 프로그램 업데이트')
    args=p.parse_args()
    source=pathlib.Path(args.source).resolve()
    out=pathlib.Path(args.out).resolve()
    if not source.is_file():raise RuntimeError('app.html 원본이 없습니다.')
    src=source.read_bytes()
    stamp=digest(src+b''.join(p.read_bytes() for p in sorted(PWA.rglob('*')) if p.is_file())+pathlib.Path(__file__).read_bytes()+args.label.encode()+args.notes.encode())[:20]
    label=f'{args.label} · {stamp[:7]}'
    html=inject(src.decode('utf-8'),stamp,label)
    # Explicitly guard against erasing the source or arbitrary folders.
    if out in source.parents or out==ROOT or out==PWA or out in PWA.parents or out==source or out in pathlib.Path(__file__).resolve().parents or PWA in out.parents:
        raise RuntimeError('빌드 출력 폴더를 원본과 분리하세요.')
    out.mkdir(parents=True,exist_ok=True)
    (out/'index.html').write_text(html,encoding='utf-8')
    shutil.copyfile(PWA/'pwa.js',out/'pwa.js')
    shutil.copyfile(PWA/'manifest.webmanifest',out/'manifest.webmanifest')
    shutil.copytree(PWA/'icons',out/'icons',dirs_exist_ok=True)
    shutil.copyfile(
        ROOT / '법령판례_기초데이터.json',
        out / '법령판례_기초데이터.json'
    )
    for name in ('reader.html','data.json','nomusa-cases.json','parser-worker.js','pdf-assets.json','THIRD_PARTY_LICENSES.txt'):
        shutil.copyfile(ROOT/name,out/name)
    (out/'app.html').write_text('<meta charset="utf-8"><meta http-equiv="refresh" content="0;url=./">',encoding='utf-8')
    version={'build':stamp,'version':label,'publishedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'notes':args.notes}
    (out/'version.json').write_text(json.dumps(version,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    assets={'index.html':digest((out/'index.html').read_bytes()),f'pwa.js?build={stamp}':digest((out/'pwa.js').read_bytes()),'manifest.webmanifest':digest((out/'manifest.webmanifest').read_bytes())}
    for icon in sorted((out/'icons').glob('*.png')):assets['icons/'+icon.name]=digest(icon.read_bytes())
    template=(PWA/'sw.template.js').read_text(encoding='utf-8')
    worker=template.replace('__BUILD_JSON__',json.dumps(stamp)).replace('__ASSETS_JSON__',json.dumps(assets,ensure_ascii=False,separators=(',',':')))
    (out/'sw.js').write_text(worker,encoding='utf-8')
    (out/'.nojekyll').write_text('')
    print(f'배포 준비 완료: {label} | {len(assets)}개 검증 파일 | {out}')
if __name__=='__main__':
    try:main()
    except Exception as e:print(f'빌드 실패: {e}',file=sys.stderr);sys.exit(1)
