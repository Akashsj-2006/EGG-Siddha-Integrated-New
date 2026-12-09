const $=id=>document.getElementById(id);
const MAX=3,TYPES=['Vatham','Pitham','Kapham'],DOSHAS=TYPES,SYMBOLS={Vatham:'V',Pitham:'P',Kapham:'K'};
const slots=[];let busy=false,feedLoaded=false,toastTimer,zoomTimer;let zoomLevel=1;let lastReportData=null;

const el=(tag,cls,text)=>{
  const e=document.createElement(tag);
  if(cls)e.className=cls;
  if(text!=null)e.textContent=text;
  return e;
};

async function request(url,options={}){
  const r=await fetch(url,options);
  let j={};
  try{j=await r.json()}catch{}
  if(!r.ok)throw new Error(j.detail||`Request failed (${r.status})`);
  return j;
}

function toast(msg){
  const t=$('toast');
  t.textContent=msg;
  t.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>t.classList.add('hidden'),5000);
}

function addSlot(r){
  const imageType=r.image_type || $('imageType').value;
  const existing=slots.findIndex(x=>x.imageType===imageType);
  if(existing>=0) slots.splice(existing,1);
  slots.push({
    filename:r.filename,
    url:r.image_url,
    source:r.source,
    status:'ready',
    result:null,
    error:null,
    t:Date.now(),
    imageType
  });
}

const statusText=s=>({
  ready:'Ready to analyse',
  queued:'Waiting…',
  processing:'Processing on the Pi…',
  done:'Analysed',
  error:'Failed'
}[s.status]);

function stagesNode(r,t){
  const st=el('div','stages three');

  for(const [label,url] of [
    ['Foreground',r.foreground_url],
    ['Mask',r.mask_url],
    ['Outline',r.outline_url]
  ]){
    if(!url)continue;

    const a=el('a');
    a.href=url+'?t='+t;
    a.target='_blank';
    a.rel='noreferrer';

    const im=el('img');
    im.src=url+'?t='+t;
    im.alt=label;
    im.loading='lazy';

    a.append(im,el('span',null,label));
    st.append(a);
  }

  return st;
}

function slotNode(i,s){
  const card=el('div','slot'+(s?'':' emptySlot'));

  if(!s){
    card.append(
      el('span','slotNo',String(i+1)),
      el('div',null,`Image ${i+1} · not captured yet`)
    );
    return card;
  }

  const top=el('div','slotTop');
  const img=el('img');

  img.src=s.url+'?t='+s.t;
  img.alt=`Captured image ${i+1}`;

  const info=el('div','slotInfo');

  info.append(
    el('b',null,`${({palmar:'Palmar',dorsal:'Dorsal',lateral:'Lateral'})[s.imageType]||'Image'} view`),
    el('span',null,s.source),
    el('em','st '+s.status,statusText(s))
  );

  const rm=el('button','rm','×');
  rm.title='Remove image';
  rm.disabled=busy;

  rm.addEventListener('click',async()=>{
    try{await request('/prakriti/api/session/'+encodeURIComponent(s.filename),{method:'DELETE'});slots.splice(i,1);render();advanceImageType();}
    catch(e){toast(e.message);}
  });

  top.append(img,info,rm);
  card.append(top);

  if(s.status==='processing'){
    const b=el('div','slotBar');
    b.append(el('span'));
    card.append(b);
  }

  if(s.status==='error'){
    card.append(el('p','slotErr',s.error));
  }

  if(s.status==='done'){
    card.append(stagesNode(s.result,s.t));

    const m=el('div','minis');

    for(const d of s.result.predictions){
      const yes=d.prediction==='Present';

      m.append(
        el(
          'span',
          'mini'+(yes?' yes':''),
          `${d.dosha}: ${d.prediction}${yes&&d.probability!=null?' '+Number(d.probability).toFixed(1)+'%':''}`
        )
      );
    }

    card.append(m);

    if(s.result.timings){
      card.append(
        el(
          'p',
          'timing',
          `Pi processing time: ${(s.result.timings.segmentation_s+s.result.timings.features_and_prediction_s).toFixed(1)} s`
        )
      );
    }
  }

  return card;
}

function combine(){
  const done=slots.filter(s=>s.status==='done');
  if(done.length!==3 || new Set(done.map(s=>s.imageType)).size!==3)return null;

  const averages=DOSHAS.map(name=>{const vals=done.map(s=>Number(s.result.predictions.find(p=>p.dosha===name)?.internal_probability||0));return {dosha:name,prob:vals.reduce((a,b)=>a+b,0)/vals.length};});
  const dominant=averages.reduce((a,b)=>b.prob>a.prob?b:a);
  return {
    n:done.length, dominant:dominant.dosha, averages,
    rows:DOSHAS.map(name=>{
      const rows=done
        .map(s=>s.result.predictions.find(p=>p.dosha===name))
        .filter(Boolean);

      const mean=rows.reduce((a,r)=>a+r.internal_probability,0)/rows.length;
      const thr=rows[0].threshold_percent??50;

      return {
        dosha:name,
        present:mean>=thr,
        prob:mean,
        votes:rows.filter(r=>r.prediction==='Present').length,
        n:rows.length
      };
    })
  };
}

function doshaCard(d){
  const card=el('div','dosha '+(d.present?'present':'absent'));
  const label=el('div','doshaLabel');
  const names=el('div');

  names.append(
    el('div','doshaName',d.dosha),
    el('div','doshaSub',`Present in ${d.votes} of ${d.n} image${d.n>1?'s':''}`)
  );

  label.append(el('span','symbol',SYMBOLS[d.dosha]),names);

  const pred=el('div','prediction');
  const b=el('b',d.present?'yes':'no',d.present?'Present':'Absent');

  pred.append(b);

  if(d.present){
    pred.append(el('small',null,d.prob.toFixed(1)+'% estimated likelihood'));
  }

  card.append(label,pred);

  if(d.present){
    const bar=el('div','bar');
    const f=el('span');

    f.style.width=Math.max(0,Math.min(100,d.prob))+'%';
    bar.append(f);
    card.append(bar);
  }

  return card;
}

function renderCombined(){
  const c=combine();

  $('combined').classList.toggle('hidden',!c);
  if(!c)return;

  $('combinedSub').textContent=`Dominant Prakriti: ${c.dominant} · Mean internal probability across Palmar, Dorsal and Lateral`;
  let dominantBox=$('dominantResult');if(!dominantBox){dominantBox=el('div','dominant-result');dominantBox.id='dominantResult';$('combined').prepend(dominantBox);}dominantBox.textContent=`DOMINANT PRAKRITI: ${c.dominant}`;
  renderDiet(c.dominant);
  updateDashboard(c);

  $('doshas').replaceChildren(...c.rows.map(doshaCard));
}

const DIET={
Vatham:{'Vegetables':'White pumpkin (ash gourd), drumstick, white field beans, bitter gourd, elephant foot yam','Greens (keerai)':'Kuppaimeni, munnai, aarai, velai, black nightshade (manathakkali), yanai nerunjil, mukurattai, Malabar spinach (vasalai)','Soups and rasam':'White sarandai, bitter gourd, drumstick, tender stems, thoothuvalai','Dried and fried (vattral)':'Turkey berry, snake gourd, thoothuvalai fruit, gooseberry (amla), ivy gourd, black nightshade, toor dal, brinjal, pirandai','Pickles (oorukaai)':'Citron (naratham), thaanri, myrobalan (kadukkai), thetran, kalakkai, small kalakkai, ginger','Salt':'Indu salt (rock salt) is safe'},
Pitham:{'Vegetables':'Cucumber, bitter gourd, snake gourd, ridge gourd, brinjal, ash gourd, drumstick, onion, banana flower, banana stem, plantain, simbai, mulli, valli','Greens (keerai)':'Puliyarai (wood sorrel), kovai, drumstick leaves, Malabar spinach, pon-mugatai, ori-ithal thamarai, paalai, white mukurattai, thoothuvalai, vallarai, manathakkali, small greens','Soups and rasam':'Malabar spinach (bunched or creeper), agathi, tender coconut kernel, velai, tharaa greens','Dried and fried (vattral)':'Mulli, peippudol, thoothuvalai, turkey berry, kandangathiri, green gram or cowpea (payatrai), manathakkali, kanjam, vallarai','Pickles (oorukaai)':'Green pepper, ginger, thoothuvalai fruit, muppalam, naratham, pachchai tamarind, unripe mango, mango-ginger, kolunji, lime','Salt':'Not specified in the supplied reference'},
Kapham:{'Vegetables':'Brinjal, field beans, bitter gourd (two types), kandangathiri, fig, jackfruit, cowpea, bottle gourd, tender ridge gourd, banana stem, radish, tender drumstick, red ash gourd, onion','Greens (keerai)':'Kaarai, kovai (two kinds), munnai, sembai, thuyili, nerunjil, aarai, puliyarai, kuppaimeni, vallarai, ponnaavarai, mukkurattai, drumstick, pinnaakku (two kinds), pannai, manali, sprouted greens, kaaraamani, chickpea, tamarind, kalaa, velai, black nightshade, ponnanganni, chakravarthi, peelai, vasalai, ginger, kattraazhai','Soups and rasam':'Ajwain (omam), mustard, dill (sathakuppai), tharaa, fenugreek (venthiyam), coriander (kothumalli), velai, dry ginger, agathi, thooru, kurinji, bitter gourd, thumbai','Dried and fried (vattral)':'Turkey berry, black nightshade, thoothuvalai, pirandai, ivy gourd, mulli, peippudolai, simai, kathiri, amla, kaanaratham','Pickles (oorukaai)':'Turmeric, pepper, banana stem','Salt':'Rock salt, sea salt, Indu salt'}
};
function renderDiet(dosha){let box=$('dietGuidance');if(!box){box=el('section','diet-guidance');box.id='dietGuidance';$('combined').append(box);}box.replaceChildren(el('h3',null,`Dietary guidance · ${dosha}`),el('p','diet-note','Based on the dietary reference supplied for this project.'));for(const [category,items] of Object.entries(DIET[dosha])){const row=el('div','diet-row');row.append(el('b',null,category),el('p',null,items));box.append(row);}}

function updateDashboard(c){
  if(!c)return;
  const now=activeSession?.analyzed_at||new Date().toLocaleString();
  lastReportData={patient:activeSubject,session:activeSession,createdAt:now,combined:c,slots:slots.filter(s=>s.status==='done').map(s=>({imageType:s.imageType,filename:s.filename,url:s.url,result:s.result}))};
  $('dashboardPatient').textContent=activeSubject?`${activeSubject.name} · ${activeSubject.patient_id}`:'Patient';
  $('dashboardDate').textContent=`Assessment date: ${now}`;
  $('dashboardStatus').textContent='COMPLETE';
  $('dashboardDominant').textContent=`Dominant Prakriti: ${c.dominant}`;
  $('dashboardProbabilities').replaceChildren(...c.averages.map(x=>el('span',null,`${x.dosha} ${x.prob.toFixed(1)}%`)));
  $('downloadReport').disabled=false;
}

function escapeHtml(value){return String(value??'').replace(/[&<>\"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#39;'}[ch]));}
function downloadReport(){
  if(!lastReportData){toast('Complete an analysis before downloading the report.');return;}
  const {patient,createdAt,combined,slots:images}=lastReportData;
  const diet=DIET[combined.dominant]||{};
  const probabilities=combined.averages.map(x=>`<tr><td>${escapeHtml(x.dosha)}</td><td>${x.prob.toFixed(1)}%</td></tr>`).join('');
  const dietRows=Object.entries(diet).map(([k,v])=>`<tr><th>${escapeHtml(k)}</th><td>${escapeHtml(v)}</td></tr>`).join('');
  const imageRows=images.map(x=>`<tr><td>${escapeHtml(TYPE_LABELS[x.imageType]||x.imageType)}</td><td>${escapeHtml(x.filename)}</td><td>${escapeHtml((x.result?.predictions||[]).map(p=>`${p.dosha}: ${p.prediction}${p.probability!=null?' ('+Number(p.probability).toFixed(1)+'%)':''}`).join(' · '))}</td></tr>`).join('');
  const html=`<!doctype html><html><head><meta charset="utf-8"><title>Prakriti Assessment Report</title><style>body{font:14px Arial,sans-serif;color:#352f29;margin:38px;line-height:1.5}h1,h2{color:#715b43}h1{font-size:24px}h2{font-size:17px;margin-top:26px}table{width:100%;border-collapse:collapse;margin:10px 0 20px}th,td{text-align:left;padding:9px;border:1px solid #ded6ca;vertical-align:top}th{background:#f4efe7}.hero{padding:16px;background:#f7f2ea;border-left:4px solid #92785f;margin:18px 0;font-size:18px;font-weight:bold}.muted{color:#71695f}@media print{body{margin:18mm}}</style></head><body><h1>Forearm-Based Prakriti Classification</h1><p class="muted">Assessment report · ${escapeHtml(createdAt)}</p><h2>Patient details</h2><table><tr><th>Name</th><td>${escapeHtml(patient?.name||'—')}</td></tr><tr><th>Patient ID</th><td>${escapeHtml(patient?.patient_id||'—')}</td></tr><tr><th>Age</th><td>${escapeHtml(patient?.age??'—')}</td></tr><tr><th>Session ID</th><td>${escapeHtml(lastReportData.session?.session_id||'—')}</td></tr></table><div class="hero">Dominant Prakriti: ${escapeHtml(combined.dominant)}</div><h2>Average internal probabilities</h2><table><tr><th>Prakriti</th><th>Average probability</th></tr>${probabilities}</table><h2>Individual image predictions</h2><table><tr><th>View</th><th>Image</th><th>Predictions</th></tr>${imageRows}</table><h2>Dietary guidance · ${escapeHtml(combined.dominant)}</h2><p class="muted">Based on the dietary reference supplied for this project.</p><table>${dietRows}</table><p class="muted">This report records the classification output and the corresponding dietary reference information.</p></body></html>`;
  const blob=new Blob([html],{type:'text/html;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`prakriti_report_${patient?.patient_id||'assessment'}.html`;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('Assessment report downloaded. Open it in a browser to print or save as PDF.');
}

let singleTestBusy=false;

function showView(viewId){
  document.querySelectorAll('.app-view').forEach(v=>v.classList.toggle('hidden',v.id!==viewId));
  const activeNav=viewId==='resultsView'?'analysisView':viewId;
  document.querySelectorAll('.nav-tab').forEach(b=>b.classList.toggle('active',b.dataset.view===activeNav));
  if(viewId==='patientsView'||viewId==='singleTestView')loadSubjects();
  if(viewId==='singleTestView')$('singleTestFeed').src='/prakriti/api/camera/stream?t='+Date.now();
  if(viewId==='analysisView'){
    $('workflowPatientPanel').classList.remove('hidden');
    document.querySelector('.hero').classList.remove('hidden');
    document.querySelector('.camera-panel').classList.remove('hidden');
    document.querySelector('.workflow-section').classList.remove('hidden');
  }
}

function renderSingleTest(result){
  const host=$('singleTestResult');
  host.replaceChildren();
  host.className='single-test-result-content';
  host.append(el('p','single-test-patient',`Patient: ${result.patient_name||'—'} · ${result.patient_id||''} · Test: ${result.test_id||'—'}`));

  const dominant=el('section','dominant-test-result');
  dominant.append(el('span','section-kicker','DOMINANT PRAKRITI'),el('h2',null,result.dominant_prakriti||'Unclassified'),el('p',null,'The highest model output among the three Prakriti classifiers.'));
  host.append(dominant);

  const images=el('div','single-test-images');
  for(const [label,url] of [['Original image','captured_image_url'],['Automatically extracted full forearm','foreground_url']]){
    if(!result[url])continue;
    const card=el('figure','single-test-image');
    const im=el('img');im.src=result[url]+'?t='+Date.now();im.alt=label;im.loading='lazy';
    card.append(im,el('figcaption',null,label));images.append(card);
  }
  if(images.childElementCount)host.append(images);

  const diet=result.dietary_guidance||{};
  const dietBox=el('section','diet-guidance single-test-diet');
  dietBox.append(el('h3',null,`Dietary Guidance · ${result.dominant_prakriti||'—'}`),el('p','diet-note','Dietary reference for the identified dominant Prakriti.'));
  if(Object.keys(diet).length){
    Object.entries(diet).forEach(([category,items])=>{
      const row=el('div','diet-row');
      row.append(el('b',null,category),el('p',null,Array.isArray(items)?items.join(', '):String(items)));
      dietBox.append(row);
    });
  }else dietBox.append(el('p','empty-note','Dietary guidance is not available for this result.'));
  host.append(dietBox);

  host.append(el('p','single-test-disclaimer',result.note||'Research prototype output; not a medical diagnosis.'));
  window.lastSingleTestId=result.test_id||null;
  $('singleTestReport').classList.toggle('hidden',!window.lastSingleTestId);
  $('headerDownload').classList.toggle('hidden',!window.lastSingleTestId);
  $('singleTestStatus').textContent=`Processed ${result.image_name||'image'} · ${result.patch_count??'—'} valid skin patches`;
  $('singleTestBadge').textContent='COMPLETE';
}
async function runSingleTest(mode,file){
  if(singleTestBusy)return;
  singleTestBusy=true;
  window.lastSingleTestId=null;$('singleTestReport').classList.add('hidden');$('headerDownload').classList.add('hidden');
  $('singleTestCapture').disabled=true;
  $('singleTestFile').disabled=true;
  $('singleTestBadge').textContent='PROCESSING';
  $('singleTestStatus').textContent='Removing background and extracting the full forearm…';
  $('singleTestResult').textContent='Processing image on the Raspberry Pi. This may take a little while on the first run.';
  try{
    const patientId=$('singleTestPatientSelect').value;
    if(!patientId)throw new Error('Select a patient before testing.');
    let result;
    if(mode==='capture'){
      result=await request('/prakriti/api/test/single/capture',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({patient_id:patientId})});
    }else{
      const form=new FormData();form.append('file',file);form.append('patient_id',patientId);
      result=await request('/prakriti/api/test/single/upload',{method:'POST',body:form});
    }
    renderSingleTest(result);
  }catch(e){
    $('singleTestBadge').textContent='ERROR';
    $('singleTestStatus').textContent='Testing failed.';
    $('singleTestResult').textContent=e.message;
    toast(e.message);
  }finally{
    singleTestBusy=false;
    $('singleTestCapture').disabled=false;
    $('singleTestFile').disabled=false;
    $('singleTestFile').value='';
  }
}

document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>showView(b.dataset.view)));
$('downloadReport').addEventListener('click',downloadReport);
$('singleTestReport').addEventListener('click',downloadSingleTestReport);
function downloadSingleTestReport(){
  const id=window.lastSingleTestId;
  if(!id){toast('Complete a single-image test first.');return;}
  window.location.href='/prakriti/api/test/single/report/'+encodeURIComponent(id);
}
$('headerDownload').addEventListener('click',downloadSingleTestReport);
$('resultsDownloadButton').addEventListener('click',downloadReport);

function render(){
  const selectedType=$('imageType').value;
  const full=slots.length>=MAX && !slots.some(s=>s.imageType===selectedType);
  const pending=slots.filter(s=>s.status!=='done').length;

  $('count').textContent=`${slots.length} / ${MAX}`;
  $('capture').disabled=busy||trainingSaved||full;
  $('file').disabled=busy||trainingSaved||full;
  const allViews=slots.length===3&&new Set(slots.map(s=>s.imageType)).size===3;
  $('analyse').disabled=busy||!allViews||trainingSaved;
  $('saveTrainingSessionButton').disabled=busy||!allViews||trainingSaved;
  $('analyseLabel').textContent=busy?'Saving…':allViews?'Save training session':'Save training session';

  $('clear').classList.toggle('hidden',!slots.length);
  $('clear').disabled=busy;

  $('slots').replaceChildren(
    ...Array.from({length:MAX},(_,i)=>slotNode(i,slots[i]))
  );

  $('combined').classList.add('hidden');
}

async function capture(){
  if(busy||trainingSaved|| (slots.length>=MAX && !slots.some(s=>s.imageType===$('imageType').value)))return;
  if(!activeSubject){toast('Register or select a patient before capturing images.');return;}
  busy=true;$('capture').disabled=true;
  try{
    const item=await request('/prakriti/api/camera/capture',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image_type:$('imageType').value})});
    addSlot(item);
    advanceImageType();
  }catch(e){toast(e.message);}
  finally{busy=false;render();}
}

async function upload(file){
  if(!file||busy||trainingSaved|| (slots.length>=MAX && !slots.some(s=>s.imageType===$('imageType').value)))return;
  if(!activeSubject){toast('Register or select a patient before uploading images.');return;}
  busy=true;render();
  const form=new FormData();form.append('file',file);
  try{
    const item=await request('/prakriti/api/upload?image_type='+encodeURIComponent($('imageType').value),{method:'POST',body:form});
    addSlot(item);
    advanceImageType();
  }catch(e){toast(e.message);}
  finally{busy=false;$('file').value='';render();}
}

async function saveTrainingSession(){
  if(busy)return;
  if(slots.length!==3||new Set(slots.map(s=>s.imageType)).size!==3){toast('Capture Palmar, Dorsal and Lateral before saving.');return;}
  busy=true;$('saveTrainingSessionButton').disabled=true;$('saveTrainingSessionButton').textContent='Saving training session…';
  try{
    const result=await request('/prakriti/api/training-data/save',{method:'POST'});
    trainingSaved=true;
    $('newTrainingSession').classList.remove('hidden');
    toast(`Training session saved on the Pi: ${result.folder}`);
    $('saveTrainingSessionButton').textContent='Training session saved';
    $('analyse').disabled=true;
  }catch(e){toast(e.message);$('saveTrainingSessionButton').textContent='Save training session';}
  finally{busy=false;render();}
}

async function analyse(){
  if(busy)return;
  if(slots.length!==3 || new Set(slots.map(s=>s.imageType)).size!==3){toast('Capture Palmar, Dorsal and Lateral images before analysis.');return;}

  const todo=slots.filter(s=>s.status!=='done');
  if(!todo.length)return;

  busy=true;
  $('resultStatus').textContent='PROCESSING';

  todo.forEach(s=>{
    s.status='queued';
    s.error=null;
  });

  render();

  for(const s of todo){
    s.status='processing';
    render();

    try{
      s.result=await request(
        '/prakriti/api/predict/'+encodeURIComponent(s.filename),
        {method:'POST'}
      );
      s.status='done';
    }catch(e){
      s.status='error';
      s.error=e.message;
    }

    render();
  }

  busy=false;

  $('resultStatus').textContent=
    slots.some(s=>s.status==='error')?'PARTIAL':'COMPLETE';

  render();
  if(slots.every(s=>s.status==='done')){$('resultsDownload').classList.remove('hidden');$('backToCapture').classList.remove('hidden');$('resultStatus').textContent='COMPLETE';updateDashboard(combine());showView('resultsView');}
}

/* =========================================
   SOFTWARE CAMERA ZOOM
========================================= */

function paintZoom(){
  $('zoomSlider').value=zoomLevel;
  $('zoomValue').textContent=zoomLevel.toFixed(1)+'×';
  if($('testZoomSlider')){$('testZoomSlider').value=zoomLevel;$('testZoomValue').textContent=zoomLevel.toFixed(1)+'×';}

  $('zoomOut').disabled=zoomLevel<=1;
  $('zoomIn').disabled=zoomLevel>=3;
}

async function setZoom(value){
  zoomLevel=Math.max(
    1,
    Math.min(3,Math.round(Number(value)*10)/10)
  );

  paintZoom();

  clearTimeout(zoomTimer);

  zoomTimer=setTimeout(async()=>{
    try{
      const result=await request('/prakriti/api/camera/zoom',{
        method:'POST',
        headers:{
          'Content-Type':'application/json'
        },
        body:JSON.stringify({
          zoom:zoomLevel
        })
      });

      if(result.zoom!=null){
        zoomLevel=Number(result.zoom);
        paintZoom();
      }

      $('zoomNote').textContent='Software zoom active · '+zoomLevel.toFixed(1)+'×';
      if($('testZoomNote'))$('testZoomNote').textContent='Software zoom active · '+zoomLevel.toFixed(1)+'×';

    }catch(e){
      $('zoomNote').textContent='Could not update zoom: '+e.message;
      if($('testZoomNote'))$('testZoomNote').textContent='Could not update zoom: '+e.message;

      toast(e.message);
    }
  },180);
}

$('testZoomOut').addEventListener('click',()=>setZoom(zoomLevel-.1));
$('testZoomIn').addEventListener('click',()=>setZoom(zoomLevel+.1));
$('testZoomReset').addEventListener('click',()=>setZoom(1));

/* =========================================
   BACKEND STATUS
========================================= */

async function status(){
  try{
    const s=await request('/prakriti/api/status');

    $('dot').className=s.models_ready?'ok':'bad';

    $('status').textContent=
      s.models_ready?
      (s.model_loaded?'V5 KNN model loaded':'V5 KNN model found'):
      'Model files missing';

    $('cameraNote').textContent=
      s.models_ready?
      (s.camera_message||''):
      'Add these files to ./models: '+s.missing_models.join(', ')+'.';

    if(
      s.camera_zoom!=null &&
      !$('zoomSlider').matches(':active')
    ){
      zoomLevel=Number(s.camera_zoom);
      paintZoom();
    }

    if(!feedLoaded){
      $('feed').src='/prakriti/api/camera/stream?t='+Date.now();
    }

  }catch{
    $('dot').className='bad';
    $('status').textContent='Backend unavailable';
    $('cameraNote').textContent=
      'Start the FastAPI server on the Pi!';
  }
}

/* =========================================
   EVENT LISTENERS
========================================= */

$('zoomSlider').addEventListener('input',e=>{
  setZoom(e.target.value);
});
$('testZoomSlider').addEventListener('input',e=>{
  $('testZoomValue').textContent=Number(e.target.value).toFixed(1)+'×';
  setZoom(e.target.value);
});


$('zoomOut').addEventListener('click',()=>{
  setZoom(zoomLevel-.1);
});

$('zoomIn').addEventListener('click',()=>{
  setZoom(zoomLevel+.1);
});

$('zoomReset').addEventListener('click',()=>{
  setZoom(1);
});

$('capture').addEventListener('click',capture);

$('file').addEventListener('change',e=>{
  upload(e.target.files[0]);
});

$('analyse').addEventListener('click',saveTrainingSession);
$('saveTrainingSessionButton').addEventListener('click',saveTrainingSession);
$('newTrainingSession').addEventListener('click',async()=>{
  if(!activeSubject){toast('Select a patient first.');return;}
  try{
    const s=await request('/prakriti/api/session/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({patient_id:activeSubject.patient_id})});
    activeSession={session_id:s.session_id};slots.length=0;trainingSaved=false;
    $('saveTrainingSessionButton').textContent='Save training session';$('newTrainingSession').classList.add('hidden');$('resultsDownload').classList.add('hidden');
    render();toast('New acquisition session started. Capture Palmar, Dorsal and Lateral.');
  }catch(e){toast(e.message);}
});

$('clear').addEventListener('click',async()=>{
  try{await request('/prakriti/api/session',{method:'DELETE'});slots.length=0;trainingSaved=false;$('newTrainingSession').classList.add('hidden');lastReportData=null;$('downloadReport').disabled=true;$('dashboardDominant').textContent='—';$('dashboardStatus').textContent='PENDING';$('dashboardDate').textContent='Complete an analysis to view its summary here.';$('workflowPatientPanel').classList.remove('hidden');$('resultsDownload').classList.add('hidden');document.querySelector('.hero').classList.remove('hidden');document.querySelector('.camera-panel').classList.remove('hidden');document.querySelector('.workflow-section').classList.remove('hidden');document.querySelector('.results-panel').classList.remove('results-focus');$('backToCapture').classList.add('hidden');$('resultStatus').textContent='NOT RUN';render();}
  catch(e){toast(e.message);}
});

$('feed').addEventListener('load',()=>{
  feedLoaded=true;
  $('placeholder').classList.add('hidden');
});

$('feed').addEventListener('error',()=>{
  feedLoaded=false;
  $('placeholder').classList.remove('hidden');
});
$('singleTestFeed').addEventListener('load',()=>{$('singleTestPlaceholder').classList.add('hidden');});
$('singleTestFeed').addEventListener('error',()=>{$('singleTestPlaceholder').classList.remove('hidden');});

/* =========================================
   LOCAL PATIENT MANAGEMENT - Raspberry Pi SQLite API
========================================= */
let activeSubject=null,activeSession=null,trainingSaved=false;
const TYPE_LABELS={palmar:'Palmar',dorsal:'Dorsal',lateral:'Lateral'};
async function loadSubjects(){
  try{
    const data=await request('/prakriti/api/patients');const subjects=data.patients||[];
    $('subjectCount').textContent=subjects.length+' patients';const list=$('subjectList');list.replaceChildren();
    if(!subjects.length){list.append(el('p','empty-note','No patients registered yet.'));}
    const workflowSelect=$('workflowPatientSelect');if(workflowSelect){const previous=workflowSelect.value;workflowSelect.replaceChildren(el('option',null,'Choose a registered patient'));workflowSelect.firstChild.value='';subjects.forEach(x=>{const opt=el('option',null,`${x.name} · ${x.patient_id} · Age ${x.age}`);opt.value=x.patient_id;workflowSelect.append(opt);});if(subjects.some(x=>x.patient_id===previous))workflowSelect.value=previous;}
    const testSelect=$('singleTestPatientSelect');if(testSelect){const previous=testSelect.value;testSelect.replaceChildren(el('option',null,'Choose a registered patient'));testSelect.firstChild.value='';subjects.forEach(x=>{const opt=el('option',null,`${x.name} · ${x.patient_id} · Age ${x.age}`);opt.value=x.patient_id;testSelect.append(opt);});if(subjects.some(x=>x.patient_id===previous))testSelect.value=previous;}
    subjects.forEach(subject=>{
      const row=el('div','subject-row'),info=el('div');
      info.append(el('b',null,subject.name),el('span',null,`${subject.patient_id} · Age ${subject.age}`));
      const actions=el('div','patient-actions');const btn=el('button',null,'Select');btn.addEventListener('click',()=>selectSubject(subject));const hist=el('button','secondary','History');hist.addEventListener('click',()=>loadPatientHistory(subject));const del=el('button','danger-button','Delete');del.addEventListener('click',async()=>{if(!confirm(`Delete ${subject.name} and all their assessment history?`))return;try{await request('/prakriti/api/patients/'+encodeURIComponent(subject.patient_id),{method:'DELETE'});if(activeSubject?.patient_id===subject.patient_id){activeSubject=null;activeSession=null;slots.length=0;$('activeSubject').classList.add('hidden');}await loadSubjects();$('patientHistory').classList.add('hidden');toast('Patient and associated records deleted.');}catch(e){toast(e.message);}});actions.append(btn,hist,del);row.append(info,actions);list.append(row);
    });
  }catch(e){toast('Could not load patients: '+e.message);}
}
async function loadPatientHistory(subject){try{const data=await request('/prakriti/api/patients/'+encodeURIComponent(subject.patient_id)+'/history');const box=$('patientHistory');box.classList.remove('hidden');box.replaceChildren(el('h3',null,`Assessment history · ${subject.name}`));if(!data.assessments.length)box.append(el('p','empty-note','No assessments yet.'));for(const a of data.assessments){const row=el('div','history-row');row.append(el('b',null,a.dominant_prakriti||'Not analysed'),el('span',null,`${a.created_at} · ${a.image_count}/3 images`));if(a.average_probabilities&&Object.keys(a.average_probabilities).length)row.append(el('small',null,Object.entries(a.average_probabilities).map(([k,v])=>`${k}: ${Number(v).toFixed(1)}%`).join(' · ')));box.append(row);}}catch(e){toast(e.message);}}
async function selectSubject(subject){
  try{
    const s=await request('/prakriti/api/session/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({patient_id:subject.patient_id})});
    activeSubject=subject;activeSession={session_id:s.session_id};trainingSaved=false;slots.length=0;trainingSaved=false;$('newTrainingSession').classList.add('hidden');lastReportData=null;$('downloadReport').disabled=true;$('dashboardPatient').textContent='No assessment selected';$('dashboardDate').textContent='Complete an analysis to view its summary here.';$('dashboardDominant').textContent='—';$('dashboardStatus').textContent='PENDING';$('dashboardProbabilities').replaceChildren(el('span',null,'Vatham —'),el('span',null,'Pitham —'),el('span',null,'Kapham —'));document.querySelector('.hero').classList.remove('hidden');document.querySelector('.camera-panel').classList.remove('hidden');document.querySelector('.workflow-section').classList.remove('hidden');document.querySelector('.results-panel').classList.remove('results-focus');$('backToCapture').classList.add('hidden');
    showActiveSubject();$('workflowActivePatient').classList.remove('hidden');$('workflowActiveName').textContent=subject.name;$('workflowActiveMeta').textContent=`${subject.patient_id} · Age ${subject.age}`;$('workflowPatientPanel').classList.remove('hidden');$('workflowChoice').classList.add('hidden');$('workflowExistingPanel').classList.add('hidden');$('workflowNewPanel').classList.add('hidden');$('resultsDownload').classList.add('hidden');render();toast('Patient selected. New assessment session started.');
  }catch(e){toast(e.message);}
}
function showActiveSubject(){
  if(!activeSubject)return;
  $('activeSubject').classList.remove('hidden');$('activePatientName').textContent=activeSubject.name;
  $('activePatientMeta').textContent=`Age ${activeSubject.age} · ${activeSubject.created_at}`;
  $('activePatientId').textContent=activeSubject.patient_id;$('capturePatient').textContent=activeSubject.name;
  $('captureSession').textContent=activeSession?.session_id||'—';
}
async function registerSubject(event){
  event.preventDefault();const name=$('patientName').value.trim(),age=Number($('patientAge').value);
  if(!name||!Number.isInteger(age)||age<1||age>120){toast('Enter a valid patient name and age.');return;}
  try{
    const patient=await request('/prakriti/api/patients',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,age})});
    $('subjectForm').reset();await loadSubjects();await selectSubject(patient);toast(`Registered ${patient.patient_id}.`);
  }catch(e){toast(e.message);}
}
function advanceImageType(){
  const next=['palmar','dorsal','lateral'].find(t=>!slots.some(s=>s.imageType===t));
  if(next)$('imageType').value=next;
}
async function downloadLocalExport(exportType){
  const selected=exportType==='patient';
  const patientId=selected?(activeSubject?.patient_id||$('singleTestPatientSelect')?.value||null):null;
  if(selected&&!patientId){toast('Select a patient first.');return;}
  try{
    const url='/prakriti/api/training-data/export'+(patientId?'?patient_id='+encodeURIComponent(patientId):'');
    const response=await fetch(url);
    if(!response.ok){let err={};try{err=await response.json()}catch{}throw new Error(err.detail||'Training dataset export failed.');}
    const blob=await response.blob(),href=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=href;a.download=patientId?`training_data_${patientId}.zip`:'prakriti_training_dataset.zip';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(href),1500);
  }catch(e){toast(e.message);}
}

$('subjectForm').addEventListener('submit',registerSubject);
$('refreshSubjects').addEventListener('click',loadSubjects);
$('downloadOriginals').addEventListener('click',()=>downloadLocalExport('all'));
$('downloadComplete').addEventListener('click',()=>downloadLocalExport('patient'));
$('backToCapture').addEventListener('click',()=>{showView('analysisView');$('resultsDownload').classList.add('hidden');$('backToCapture').classList.add('hidden');});

function showSingleTestPatientChoice(){
  $('singleTestPatientChoice').classList.remove('hidden');
  $('singleTestExistingPanel').classList.add('hidden');
  $('singleTestNewPanel').classList.add('hidden');
  $('singleTestActivePatient').classList.add('hidden');
}
function activateSingleTestPatient(patient){
  $('singleTestPatientSelect').value=patient.patient_id;
  $('singleTestActiveName').textContent=patient.name;
  $('singleTestActiveMeta').textContent=`${patient.patient_id} · Age ${patient.age}`;
  $('singleTestPatientChoice').classList.add('hidden');
  $('singleTestExistingPanel').classList.add('hidden');
  $('singleTestNewPanel').classList.add('hidden');
  $('singleTestActivePatient').classList.remove('hidden');
  window.lastSingleTestId=null;
  $('singleTestReport').classList.add('hidden');
  $('headerDownload').classList.add('hidden');
  $('singleTestBadge').textContent='NOT RUN';
  $('singleTestStatus').textContent='Patient selected. Ready for a single-image test.';
  $('singleTestResult').className='single-test-result-empty';
  $('singleTestResult').textContent='Capture or upload one forearm image to generate the classification and dietary guidance.';
}
$('singleTestChooseExisting').addEventListener('click',()=>{
  $('singleTestPatientChoice').classList.add('hidden');$('singleTestExistingPanel').classList.remove('hidden');$('singleTestNewPanel').classList.add('hidden');
});
$('singleTestChooseNew').addEventListener('click',()=>{
  $('singleTestPatientChoice').classList.add('hidden');$('singleTestExistingPanel').classList.add('hidden');$('singleTestNewPanel').classList.remove('hidden');
});
$('singleTestBackExisting').addEventListener('click',showSingleTestPatientChoice);
$('singleTestBackNew').addEventListener('click',showSingleTestPatientChoice);
$('singleTestSelectPatient').addEventListener('click',()=>{
  const id=$('singleTestPatientSelect').value;
  if(!id){toast('Choose a registered patient first.');return;}
  const option=$('singleTestPatientSelect').selectedOptions[0];
  const parts=option.textContent.split(' · ');
  activateSingleTestPatient({patient_id:id,name:parts[0],age:(parts[2]||'').replace('Age ','')||'—'});
});
$('singleTestRegisterForm').addEventListener('submit',async e=>{
  e.preventDefault();
  const name=$('singleTestPatientName').value.trim(),age=Number($('singleTestPatientAge').value);
  if(!name||!Number.isInteger(age)||age<1||age>120){toast('Enter a valid patient name and age.');return;}
  try{
    const patient=await request('/prakriti/api/patients',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,age})});
    $('singleTestRegisterForm').reset();await loadSubjects();activateSingleTestPatient(patient);toast(`Registered ${patient.patient_id}.`);
  }catch(err){toast(err.message);}
});
$('singleTestChangePatient').addEventListener('click',()=>{
  window.lastSingleTestId=null;$('singleTestReport').classList.add('hidden');$('headerDownload').classList.add('hidden');
  showSingleTestPatientChoice();
});
$('singleTestCapture').addEventListener('click',()=>runSingleTest('capture'));

$('singleTestFile').addEventListener('change',e=>{
  const file=e.target.files?.[0];
  if(file)runSingleTest('upload',file);
});

/* =========================================
   INITIALIZE
========================================= */

render();
showView('dashboardView');
paintZoom();
status();

loadSubjects();
request('/prakriti/api/session').then(s=>{if(s.patient_id){request('/prakriti/api/patients').then(p=>{activeSubject=(p.patients||[]).find(x=>x.patient_id===s.patient_id)||null;activeSession={session_id:s.session_id};if(activeSubject){showActiveSubject();$('workflowActivePatient').classList.remove('hidden');$('workflowActiveName').textContent=activeSubject.name;$('workflowActiveMeta').textContent=`${activeSubject.patient_id} · Age ${activeSubject.age}`;$('workflowChoice').classList.add('hidden');$('workflowExistingPanel').classList.add('hidden');$('workflowNewPanel').classList.add('hidden');}});}}).catch(()=>{});

setInterval(status,15000);
