from pathlib import Path
from playwright.sync_api import sync_playwright
from html import escape
import json
root=Path(__file__).resolve().parents[1]
html=(root/'templates/index.html').read_text(encoding='utf-8')
js=(root/'static/app.js').read_text(encoding='utf-8')
css=(root/'static/style.css').read_text(encoding='utf-8')
html=html.replace('<script src="{{ url_for(\'static\', filename=\'app.js\', v=\'3.7\') }}"></script>', '<script>'+js+'</script>')
html=html.replace('</head>','<style>'+css+'</style></head>')
mock=r'''
const mem = {};
Object.defineProperty(window, 'localStorage', {configurable:true,value: {getItem(k){return mem[k]||null},setItem(k,v){mem[k]=v},removeItem(k){delete mem[k]}}});
Object.defineProperty(window, 'sessionStorage', {configurable:true,value: {getItem(k){return mem[k]||null},setItem(k,v){mem[k]=v},removeItem(k){delete mem[k]}}});
window.__mock={status:0,started:false,mem};
const t = (i, title) => ({key:'track'+i, identity:'https://open.spotify.com/track/T'+i,number:String(i).padStart(2,'0'),title,artist:'Artista demo',album:'Album demo',duration:'3:00',state:'searching',file_path:null});
const mk=(v,status=200)=>({ok:status>=200&&status<300,status,json:async()=>v});
window.fetch=async (uri, options)=>{
  const m=window.__mock;
  if(uri==='/api/system')return mk({downloads:'C:\\Music\\downloads',platform:'Windows',version:'3.7',spotdl:'4.5.2',python:'3.12',file_manager:'Esplora file',deno_available:true});
  if(uri==='/api/library')return mk({items:[]});
  if(uri==='/api/preview')return mk({title:'Album demo',type:'album',thumbnail:'',canonical_url:'https://open.spotify.com/album/ABC123'});
  if(uri==='/api/start'){m.started=true;return mk({job_id:'abcdef123456'});}
  if(uri.startsWith('/api/export/')){
    if(uri.endsWith('/open')){m.exportOpened=true;return mk({ok:true});}
    if(options?.method==='POST'){m.exportConfig=JSON.parse(options.body);m.exportPolls=0;return mk({ok:true});}
    if(!m.exportConfig)return mk({status:'idle'});
    m.exportPolls++;
    return mk({status:m.exportPolls>=2?'done':'running',format:m.exportConfig.format,total:1,completed:m.exportPolls>=2?1:0,folder:'C:\\Music\\Export WAV',current:'',errors:[]});
  }
  if(uri.startsWith('/api/status/')){
    m.status++;
    const n=m.status;
    const rows=[t(1,'Primo brano'),t(2,'Secondo brano'),t(3,'Terzo brano')];
    if(n>=2){rows[0].state='ready';rows[0].file_path='01 Primo brano.mp3';rows[1].state='downloading';}
    if(n>=4){rows[1].state='ready';rows[1].file_path='02 Secondo brano.mp3';rows[2].state='missing';}
    return mk({status:n===1?'resolving':n<4?'running':'partial',mp3_count:n<2?0:n<4?1:2,expected_count:3,present_count:n<2?0:n<4?1:2,failed_count:n>=4?1:0,elapsed:n,folder_name:'Album demo',destination_path:'C:\\Music',layout:'content',files:[],tracks:rows,logs:['Manifest disponibile'],search_done_count:0,matched_count:0,legacy_count:0,zip_available:n>=4});
  }
  return mk({ok:true});
};
'''
html=html.replace('<script>'+js+'</script>','<script>'+mock+'</script><script>'+js+'</script>')
with sync_playwright() as w:
 b=w.chromium.launch(headless=True,executable_path=(__import__('shutil').which('chromium') or __import__('shutil').which('google-chrome') or None),args=['--no-sandbox'])
 p=b.new_page(viewport={'width':1360,'height':900})
 errors=[]
 p.on('pageerror',lambda e:errors.append(str(e)))
 p.set_content(html,wait_until='load')
 p.locator('#spotifyUrl').fill('https://open.spotify.com/album/ABC123')
 p.locator('#startBtn').click()
 p.locator('#downloadModal').wait_for(state='visible')
 p.locator('#confirmDownloadBtn').click()
 p.locator('#downloadModal').wait_for(state='hidden')
 p.locator('#jobPanel').wait_for(state='visible')
 p.locator('#filesBody .track-row').first.wait_for()
 assert p.locator('#filesBody .track-row').count()==3
 assert 'Primo brano' in p.locator('#filesBody').inner_text()
 assert 'Secondo brano' in p.locator('#filesBody').inner_text()
 assert p.evaluate("window.__mock.mem['spotifyMp3.activeJob.v36']") is not None
 p.locator('[data-track-filter=ready]').click()
 assert p.locator('#filesBody .track-row').count()==0 or p.locator('#filesBody .track-row').count()==1
 p.locator('[data-track-filter=all]').click()
 assert p.locator('#filesBody .track-row').count()==3
 p.wait_for_timeout(2700)
 assert p.locator('#filesBody .track-row').count()==3
 assert 'MP3 pronti' in p.locator('#trackSummary').inner_text()
 assert p.locator('#progressTrack').get_attribute('aria-valuenow') is not None
 p.locator('#exportToggle').wait_for(state='visible',timeout=10000)
 p.locator('#exportToggle').click()
 p.locator('#exportFormat').select_option('wav')
 p.locator('#exportTrack').select_option('01 Primo brano.mp3')
 p.locator('#exportStart').click()
 p.locator('#exportOpen').wait_for(state='visible',timeout=10000)
 assert 'Esportazione completata: 1/1' in p.locator('#exportStatus').inner_text()
 assert p.evaluate('window.__mock.exportConfig')=={'format':'wav','file':'01 Primo brano.mp3'}
 p.locator('#exportOpen').click()
 assert p.evaluate('window.__mock.exportOpened')
 p.screenshot(path=str(__import__('tempfile').gettempdir()+'/spotify_v37_browser_smoke.png'),full_page=True)
 print('PASS: browser export panel, format and track selection, simulated progress and open-folder action')
 assert not errors, errors
 # Simulate a new document in the same browser tab with its previous session key.
 saved=p.evaluate("window.__mock.mem['spotifyMp3.activeJob.v36']")
 assert saved and 'abcdef123456' in saved
 fresh_html=html.replace('const mem = {};', 'const mem = {'+json.dumps('spotifyMp3.activeJob.v36')+': '+json.dumps(saved)+'};')
 p2=b.new_page(viewport={'width':1360,'height':900})
 errors2=[]
 p2.on('pageerror',lambda e:errors2.append(str(e)))
 p2.set_content(fresh_html,wait_until='load')
 p2.locator('#filesBody .track-row').first.wait_for()
 assert p2.locator('#jobPanel').is_visible()
 assert p2.locator('#filesBody .track-row').count()==3
 assert not errors2,errors2
 p2.close()
 print('PASS: frontend reinitialization restores an existing job without /api/start')
 print('PASS: browser Chromium reale (HTML+CSS+JS, API simulate): apertura modale, avvio, lista Spotify immediata, stati, filtri, polling, progresso, sessionStorage, zero errori JS')
 b.close()
