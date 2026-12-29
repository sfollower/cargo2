/* Offline-first update manager. Only application code is downloaded from the host. */
(()=>{
'use strict';
const BUILD=document.querySelector('meta[name="nomusa-pwa-build"]')?.content;
const VERSION=document.querySelector('meta[name="nomusa-pwa-version"]')?.content;
const root=new URL('./',location.href), versionURL=new URL('version.json',root);
const workerURL=new URL('sw.js',root);
const supported=!!(window.isSecureContext&&'serviceWorker' in navigator&&location.protocol!=='file:');
const prefKey='nomusa_pwa_auto_update_v1', DB='nomusa_pwa_update_backups_v1';
let reg=null,remote=null,waitingBuild=null,activeBuild=null,installPrompt=null,checking=false,applying=false,lastChecked=null,lastAction=Date.now(),lastAttempt=0,lastError='',status='오프라인 캐시 준비 중',pendingTimer=0,dialog,dbPromise;
let auto=true;try{auto=localStorage.getItem(prefKey)!=='0'}catch{}
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const ready=()=>!!navigator.serviceWorker?.controller;
const stamp=()=>new Date().toISOString().replace(/[:.]/g,'-');
const fmt=t=>t?new Date(t).toLocaleString('ko-KR'):'아직 확인하지 않음';
function setStatus(text,error=''){status=text;lastError=error;draw()}
function askWorker(sw,data,timeout=5000){
 return new Promise((resolve,reject)=>{
  if(!sw)return reject(Error('업데이트 작업이 준비되지 않았습니다.'));
  const ch=new MessageChannel(),timer=setTimeout(()=>{ch.port1.close();reject(Error('업데이트 응답 시간 초과'))},timeout);
  ch.port1.onmessage=e=>{clearTimeout(timer);ch.port1.close();resolve(e.data)};
  try{sw.postMessage(data,[ch.port2])}catch(e){clearTimeout(timer);ch.port1.close();reject(e)}
 });
}
async function identity(sw){try{return (await askWorker(sw,{type:'NOMUSA_IDENTIFY'}))?.build||null}catch{return null}}
function db(){
 if(!dbPromise)dbPromise=new Promise((res,rej)=>{
  const q=indexedDB.open(DB,1);
  q.onupgradeneeded=()=>{if(!q.result.objectStoreNames.contains('backups'))q.result.createObjectStore('backups',{keyPath:'id'})};
  q.onsuccess=()=>res(q.result);q.onerror=()=>rej(q.error);q.onblocked=()=>rej(Error('업데이트 백업용 저장소가 잠겨 있습니다.'));
 }).catch(e=>{dbPromise=null;throw e});
 return dbPromise
}
async function listBackups(){
 const d=await db();return new Promise((res,rej)=>{
  const r=d.transaction('backups','readonly').objectStore('backups').getAll();
  r.onsuccess=()=>res(r.result.sort((a,b)=>b.time-a.time));r.onerror=()=>rej(r.error)
 });
}
async function backup(fromBuild=BUILD,fromVersion=VERSION){
 if(!window.nomusaUpdateData?.snapshot)throw Error('기존 학습 데이터 관리 기능을 확인할 수 없습니다.');
 const snapshot=await window.nomusaUpdateData.snapshot();
 if(!snapshot||snapshot.format!=='nomusa-local'||snapshot.scope!=='all'||!snapshot.storage)throw Error('학습 기록 백업 형식 오류');
 // A second defence: secrets must never enter an update backup.
 if(snapshot.storage.nomusa_v2_config){const c=JSON.parse(snapshot.storage.nomusa_v2_config);delete c.apiKey;snapshot.storage.nomusa_v2_config=JSON.stringify(c)}
 const d=await db(),time=Date.now(),id=time+'-'+fromBuild,old=await listBackups();
 await new Promise((res,rej)=>{
  const tx=d.transaction('backups','readwrite'),os=tx.objectStore('backups');
  os.put({id,time,build:fromBuild,version:fromVersion,snapshot});
  for(const b of old.slice(2))os.delete(b.id);
  tx.oncomplete=res;tx.onerror=()=>rej(tx.error);tx.onabort=()=>rej(tx.error||Error('백업이 저장되지 않았습니다.'));
 });
}
async function exportBackup(){
 try{
  const list=await listBackups();if(!list.length){setStatus('업데이트 전 백업이 아직 없습니다. 기존 로컬 저장 메뉴에서 전체 백업을 생성할 수 있습니다.');return}
  const blob=new Blob([JSON.stringify(list[0].snapshot,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob);
  const a=document.createElement('a');a.href=url;a.download='nomusa-before-update-'+stamp()+'.json';document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),3000);setStatus('직전 업데이트 전 학습 데이터를 내보냈습니다.');
 }catch(e){setStatus('백업 조회 오류',e.message)}
}
const visible=e=>!!e&&!e.hidden&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden'&&getComputedStyle(e).display!=='none';
function safeReason(manual=false){
 const s=window.nomusaUpdateSafety?.();
 if(!s?.home)return '학습을 완료하고 메인 홈으로 돌아온 뒤 업데이트하세요.';
 if(s.busy||window.AICost?.isBusy?.()||window.nomusaUpdateData?.isBusy?.()||window.nomusaInkUpdateSafety?.().busy)return '채점·시험·저장·필기 작업이 끝날 때까지 기다립니다.';
 if(document.hidden&&!manual)return '앱이 화면에 표시되면 업데이트합니다.';
 const otherDialogs=[...document.querySelectorAll('dialog[open],#gd-overlay,#hub-tools-overlay,#ai-cost-overlay,#nlf-overlay,.modal,.overlay,.chat.open')].filter(e=>e!==dialog&&visible(e));
 if(otherDialogs.length)return '다른 설정 및 학습 창을 닫아 주세요.';
 if(!manual&&(Date.now()-lastAction<15000||visible(dialog)))return '홈에서 잠시 대기하면 자동으로 적용합니다.';
 return ''
}
async function refreshWorkerState(){
 if(!reg)return;
 const waiting=reg.waiting;
 waitingBuild=await identity(waiting);
 activeBuild=await identity(navigator.serviceWorker.controller||reg.active);
 if(waiting&&waitingBuild&&waitingBuild!==BUILD){setStatus('새 버전 다운로드 완료 · 업데이트 대기');scheduleAuto()}
 else if(activeBuild&&activeBuild!==BUILD){setStatus('새 버전이 활성화되었습니다 · 안전하게 다시 열기');scheduleAuto()}
 else if(ready()&&(!remote||remote.build===BUILD)){setStatus(navigator.onLine?'최신 버전 · 오프라인 실행 준비 완료':'오프라인 · 저장된 프로그램 사용 중')}
 else if(ready()&&remote?.build!==BUILD){setStatus('새 버전을 확인했습니다. 다운로드 준비 중입니다.')}
 else setStatus('첫 실행 캐시를 준비하고 있습니다. 완료 전에는 인터넷 연결을 유지하세요.');
}
function watchWorker(worker){
 if(!worker)return;
 const onState=()=>{if(worker.state==='installed'||worker.state==='activated')void refreshWorkerState();else if(worker.state==='redundant'){setStatus('새 버전 다운로드 실패 · 기존 버전 유지','배포 파일이 아직 모두 갱신되지 않았거나 네트워크 오류가 발생했습니다. 잠시 후 다시 확인하세요.')}};
 worker.addEventListener('statechange',onState);onState()
}
async function check(manual=false){
 if(!supported){setStatus('이 환경은 앱 설치/자동 업데이트를 지원하지 않습니다.','GitHub Pages의 HTTPS 주소를 사용하세요.');return}
 if(checking||applying)return;checking=true;draw();
 try{
  const u=new URL(versionURL);u.searchParams.set('t',String(Date.now()));
  const r=await fetch(u,{cache:'no-store',credentials:'same-origin',redirect:'error',signal:typeof AbortSignal!=='undefined'&&AbortSignal.timeout?AbortSignal.timeout(12000):undefined});
  if(!r.ok)throw Error('버전 서버 응답 '+r.status);
  const v=await r.json();if(!v||!/^[a-f0-9]{20}$/.test(v.build)||typeof v.version!=='string')throw Error('버전 정보가 올바르지 않습니다.');
  remote=v;lastChecked=Date.now();lastError='';
  if(!reg)reg=await navigator.serviceWorker.register(workerURL.href,{scope:root.pathname,updateViaCache:'none'});
  if(v.build!==BUILD||!ready())await reg.update();
  watchWorker(reg.installing);await refreshWorkerState();
  if(v.build!==BUILD&&!reg.waiting&&!reg.installing&&activeBuild===BUILD){setStatus('신규 버전 게시 확인 · 배포 완료 대기','파일 배포가 아직 완료되지 않았을 수 있습니다. 잠시 후 자동으로 다시 확인합니다.')}
 }catch(e){
  setStatus(ready()?'버전 확인 실패 · 기존 버전 사용 중':'오프라인 설치 준비 전 · 인터넷 연결 필요',e.message||String(e));
 }finally{checking=false;draw()}
}
function scheduleAuto(){clearTimeout(pendingTimer);if(auto&&!applying&&(waitingBuild&&waitingBuild!==BUILD||activeBuild&&activeBuild!==BUILD))pendingTimer=setTimeout(tryAuto,3000)}
function tryAuto(){
 if(!auto||applying)return;
 if(safeReason(false)||Date.now()-lastAttempt<60000){scheduleAuto();return}
 if(waitingBuild&&waitingBuild!==BUILD||activeBuild&&activeBuild!==BUILD)void apply(false)
}
async function apply(manual=true){
 if(applying)return;
 const reason=safeReason(manual);if(reason){setStatus('업데이트 보류',reason);scheduleAuto();return}
 const waiting=reg?.waiting,target=waiting?await identity(waiting):activeBuild;
 if(!target||target===BUILD){setStatus('적용할 신규 버전이 없습니다. 먼저 최신 버전을 확인하세요.');return}
 applying=true;lastAttempt=Date.now();draw();
 try{
  setStatus('학습 데이터 백업 중...');
  // Block interaction while snapshot and activation are in flight.
  document.body.classList.add('nomusa-pwa-applying');
  await backup();
  if(window.nomusaInkUpdateSafety?.().dirty)throw Error('손글씨 저장이 완료되지 않았습니다. 필기를 먼저 저장하세요.');
  const why=safeReason(true);if(why)throw Error(why);
  if(waiting){
   setStatus('검증된 새 버전으로 전환 중...');
   await askWorker(waiting,{type:'NOMUSA_ACTIVATE',build:target},12000).then(r=>{if(!r?.ok)throw Error(r?.reason||'전환 요청이 거부되었습니다.')});
   // controllerchange may already have fired. Verify identity before navigating.
   for(let i=0;i<40;i++){
    const id=await identity(navigator.serviceWorker.controller);
    if(id===target){location.reload();return}
    await new Promise(res=>setTimeout(res,250))
   }
   throw Error('새 버전 활성화 대기 시간 초과. 기존 화면은 유지됩니다. 다시 확인하세요.');
  }else{
   if(await identity(navigator.serviceWorker.controller)!==target)throw Error('활성 버전을 다시 확인해 주세요.');
   location.reload();return
  }
 }catch(e){
  applying=false;document.body.classList.remove('nomusa-pwa-applying');setStatus('업데이트 보류 · 기존 프로그램 유지',e.message);scheduleAuto()
 }
}
function mount(){
 if(dialog)return;
 const style=document.createElement('style');
 style.textContent=`
#nomusa-update-dialog{width:min(590px,calc(100% - 28px));max-height:88dvh;overflow:auto;border:1px solid var(--line,#d7d8e7);border-radius:20px;background:var(--surface,#fff);color:var(--ink,#172033);padding:20px;box-shadow:0 30px 80px #080d2c42}
#nomusa-update-dialog::backdrop{background:#0f1024a6}
#nomusa-update-dialog header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px}
#nomusa-update-dialog h2{font-size:1.26rem;margin:0} #nomusa-update-dialog h3{font-size:1rem;margin:18px 0 8px}
#nomusa-update-dialog p{line-height:1.6;margin:8px 0;font-size:.94rem}
#nomusa-update-dialog .nu-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
#nomusa-update-dialog .nu-stat{padding:12px;border-radius:12px;border:1px solid var(--line,#dde0e8);background:var(--surface-2,#f5f4fa);overflow-wrap:anywhere}
#nomusa-update-dialog .nu-stat small{color:var(--dim,#64748b);display:block;margin-bottom:5px}#nomusa-update-dialog .nu-stat b{font-size:1rem;display:block}
#nomusa-update-dialog .nu-status{padding:12px;background:var(--pri-soft,#eef0ff);border-radius:12px;margin:12px 0;font-weight:700}
#nomusa-update-dialog .nu-note{font-size:.85rem;color:var(--dim,#64748b)}
#nomusa-update-dialog button{font-size:.92rem;padding:10px 12px;border-radius:10px;cursor:pointer}
#nomusa-update-dialog .nu-actions{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}
#nomusa-update-dialog .nu-actions button{flex:1;min-width:120px}
#nomusa-update-dialog .nu-error{color:var(--no-ink,#a52727);overflow-wrap:anywhere}
#nomusa-update-dialog label{display:flex;align-items:center;gap:8px;padding:12px 0}
#nomusa-update-dialog input[type=checkbox]{width:18px;height:18px}
body.nomusa-pwa-applying::after{content:'학습 기록을 안전하게 저장하고 업데이트 중입니다…';position:fixed;inset:0;z-index:2147483646;display:grid;place-items:center;text-align:center;padding:20px;background:#12142ce6;color:white;font-weight:700;pointer-events:auto}
@media(max-width:480px){#nomusa-update-dialog{padding:14px}#nomusa-update-dialog .nu-actions button{min-width:110px}}
`;
 document.head.append(style);
 dialog=document.createElement('dialog');dialog.id='nomusa-update-dialog';dialog.setAttribute('aria-label','앱 업데이트 관리');
 document.body.append(dialog);dialog.addEventListener('cancel',e=>{if(applying)e.preventDefault();else scheduleAuto()});
}
function draw(){
 const tile=document.getElementById('h-update');
 if(tile){const sub=tile.querySelector('small');if(sub){const v=waitingBuild&&waitingBuild!==BUILD||activeBuild&&activeBuild!==BUILD?'새 버전 준비 완료 · 업데이트':'자동 버전 확인 · '+(ready()?'오프라인 준비 완료':'설치 관리');if(sub.textContent!==v)sub.textContent=v}}
 if(!dialog||!dialog.open)return;
 const pending=!!(waitingBuild&&waitingBuild!==BUILD||activeBuild&&activeBuild!==BUILD),installed=matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;
 dialog.innerHTML=`<header><div><h2>앱 업데이트</h2><p class="nu-note">프로그램 코드와 학습 기록을 분리해 보호합니다.</p></div><button id="nu-close" type="button" ${applying?'disabled':''}>닫기</button></header><div class="nu-grid"><div class="nu-stat"><small>현재 버전</small><b>${esc(VERSION||BUILD)}</b></div><div class="nu-stat"><small>서버 최신 버전</small><b>${esc(remote?.version||'미확인')}</b></div><div class="nu-stat"><small>네트워크</small><b>${navigator.onLine?'온라인':'오프라인'}</b></div><div class="nu-stat"><small>오프라인 실행</small><b>${ready()?'준비 완료':'준비 중 / 미지원'}</b></div></div><div class="nu-status" role="status">${esc(status)}</div>${lastError?'<p class="nu-error">'+esc(lastError)+'</p>':''}<p class="nu-note">마지막 서버 확인: ${esc(fmt(lastChecked))}</p>${remote?.notes?'<h3>최신 버전 변경 사항</h3><p>'+esc(remote.notes)+'</p>':''}<div class="nu-actions"><button id="nu-check" ${checking||applying||!supported?'disabled':''}>${checking?'확인 중…':'최신 버전 확인'}</button><button id="nu-apply" class="pri" ${!pending||applying?'disabled':''}>${applying?'업데이트 중…':'새 버전 적용'}</button></div><label><input id="nu-auto" type="checkbox" ${auto?'checked':''} ${applying?'disabled':''}> 홈 화면에서 안전한 상태일 때 자동 업데이트</label><p class="nu-note">학습·채점·필기·설정 작업 중에는 자동 적용하지 않습니다. 업데이트 직전의 학습 데이터를 기기 내부에 최대 3개 백업합니다. API 키는 제외합니다.</p><h3>앱 설치 및 백업</h3><div class="nu-actions"><button id="nu-install" ${installed?'disabled':''}>${installed?'설치됨':'홈 화면에 설치'}</button><button id="nu-backup">직전 업데이트 백업</button><button id="nu-local">로컬·클라우드 백업</button></div><p class="nu-note">iPhone/iPad Safari: 공유 → 홈 화면에 추가. PC/Android: 브라우저 설치 메뉴. 인터넷이 끊겨도 준비 완료된 버전을 실행할 수 있습니다.</p><p class="nu-note">브라우저 저장 공간을 삭제하면 캐시와 로컬 데이터가 사라질 수 있습니다. Google Drive/OneDrive 등으로 별도 JSON 백업을 유지하세요.</p>`;
 const by=id=>dialog.querySelector('#'+id);
 by('nu-close').onclick=()=>{if(!applying){dialog.close();scheduleAuto()}};
 by('nu-check').onclick=()=>check(true);by('nu-apply').onclick=()=>apply(true);
 by('nu-auto').onchange=e=>{auto=e.target.checked;try{localStorage.setItem(prefKey,auto?'1':'0')}catch{}scheduleAuto();draw()};
 by('nu-install').onclick=async()=>{
  if(installPrompt){try{await installPrompt.prompt();await installPrompt.userChoice;installPrompt=null;draw()}catch(e){setStatus('설치 메뉴를 사용해 주세요.',e.message)}}
  else setStatus('브라우저의 설치 메뉴 또는 iPhone/iPad 공유 → 홈 화면에 추가를 이용하세요.')
 };
 if(applying)for(const b of dialog.querySelectorAll('button,input'))b.disabled=true;by('nu-backup').onclick=exportBackup;by('nu-local').onclick=()=>{dialog.close();window.nomusaUpdateData?.openBackup()};
}
function open(){mount();if(!dialog.open)dialog.showModal();draw();if(!lastChecked&&!checking)void check(true)}
window.NOMUSA_PWA={open,check,version:VERSION,build:BUILD};
addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e;draw()});
addEventListener('appinstalled',()=>{installPrompt=null;draw()});
for(const e of ['pointerdown','keydown','input'])document.addEventListener(e,()=>{lastAction=Date.now()},true);
window.addEventListener('online',()=>check());
window.addEventListener('offline',()=>setStatus(ready()?'오프라인 · 저장된 버전 사용 중':'오프라인 설치 준비 전'));
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-Number(lastChecked||0)>30000)void check()});
setInterval(()=>{if(!document.hidden&&navigator.onLine)void check()},120000);
async function init(){
 // A browser may naturally activate the waiting worker when all old app windows close.
 // Create a recovery copy on the first changed-version launch if an explicit pre-update copy is absent.
 try{
  const old=JSON.parse(localStorage.getItem('nomusa_pwa_last_launch_v1')||'null');
  if(old&&old.build!==BUILD){
   const list=await listBackups();if(!list.some(b=>b.build===old.build)){await backup(old.build,old.version);status='새 버전 실행 · 기존 학습 기록 복구용 백업 완료'}
  }
  localStorage.setItem('nomusa_pwa_last_launch_v1',JSON.stringify({build:BUILD,version:VERSION}))
 }catch(e){lastError='이전 버전 복구용 백업 확인 실패: '+e.message}
 if(!supported){setStatus('HTTPS 배포 주소에서 앱 업데이트 기능을 사용할 수 있습니다.');return}
 try{
  reg=await navigator.serviceWorker.register(workerURL.href,{scope:root.pathname,updateViaCache:'none'});
  reg.addEventListener('updatefound',()=>watchWorker(reg.installing));
  navigator.serviceWorker.addEventListener('controllerchange',()=>{void refreshWorkerState()});
  watchWorker(reg.installing);await refreshWorkerState();
  if(navigator.onLine)void check();
 }catch(e){setStatus('오프라인 업데이트 준비 실패',e.message)}
}
if(document.readyState==='complete')void init();else addEventListener('load',()=>void init(),{once:true});
})();
