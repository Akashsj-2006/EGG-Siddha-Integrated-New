from pathlib import Path
import io, json, logging, sqlite3, threading, time, uuid, zipfile, shutil
import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from camera_manager import PiCamera
from config import *

CAPTURES_DIR.mkdir(exist_ok=True); MODELS_DIR.mkdir(exist_ok=True); STATIC_DIR.mkdir(exist_ok=True); SINGLE_TEST_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(level=logging.INFO); log=logging.getLogger('prakriti')
app=FastAPI(title='Prakriti Classification UI')
app.mount('/static',StaticFiles(directory=STATIC_DIR),name='static')
camera=PiCamera(); _predictor=None; _predictor_error=None
_predict_lock=threading.Lock(); session_lock=threading.RLock()
session={'patient_id':None,'session_id':None,'images':[],'updated_at':time.time(),'analysis_status':'idle'}

class PatientInput(BaseModel): name:str=Field(min_length=1,max_length=120); age:int=Field(ge=1,le=120)
class SessionInput(BaseModel): patient_id:str
class CaptureInput(BaseModel): image_type:str='palmar'
class ExportInput(BaseModel): patient_id:str|None=None; session_id:str|None=None; export_type:str='originals'

def db():
    c=sqlite3.connect(DATABASE_PATH,timeout=20); c.row_factory=sqlite3.Row; return c

def init_db():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS patients(patient_id TEXT PRIMARY KEY,name TEXT NOT NULL,age INTEGER NOT NULL,created_at TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS assessments(session_id TEXT PRIMARY KEY,patient_id TEXT NOT NULL,created_at TEXT NOT NULL,dominant_prakriti TEXT,average_probabilities_json TEXT,analyzed_at TEXT)')
        cols={r['name'] for r in c.execute('PRAGMA table_info(assessments)').fetchall()}
        for name,typ in [('dominant_prakriti','TEXT'),('average_probabilities_json','TEXT'),('analyzed_at','TEXT')]:
            if name not in cols:c.execute(f'ALTER TABLE assessments ADD COLUMN {name} {typ}')
        c.execute('CREATE TABLE IF NOT EXISTS assessment_images(filename TEXT PRIMARY KEY,session_id TEXT NOT NULL,image_type TEXT NOT NULL,source TEXT NOT NULL,status TEXT NOT NULL,result_json TEXT,error TEXT,created_at REAL NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS single_tests(test_id TEXT PRIMARY KEY,patient_id TEXT NOT NULL,filename TEXT NOT NULL,created_at TEXT NOT NULL,result_json TEXT NOT NULL,dominant_prakriti TEXT NOT NULL,probabilities_json TEXT NOT NULL)')

def _delete_files(filename):
    for p in CAPTURES_DIR.glob(Path(filename).stem+'*'):
        if p.is_file():
            try:p.unlink()
            except OSError:pass

def _touch():session['updated_at']=time.time()
def _snapshot():
    with session_lock:return {'patient_id':session['patient_id'],'session_id':session['session_id'],'images':[dict(x) for x in session['images']],'count':len(session['images']),'max_images':MAX_SESSION_IMAGES,'zoom':camera.zoom,'analysis_status':session['analysis_status'],'updated_at':session['updated_at'],'dominant_prakriti':session.get('dominant_prakriti'),'average_probabilities':session.get('average_probabilities',{}),'analyzed_at':session.get('analyzed_at')}

def _load_predictor():
    global _predictor,_predictor_error
    if _predictor is None:
        from inference import PrakritiPredictor
        p=PrakritiPredictor(MODELS_DIR,CAPTURES_DIR); p.load(); _predictor=p; _predictor_error=None
    return _predictor

def _warmup():
    global _predictor_error
    with _predict_lock:
        try:_load_predictor(); log.info('Models loaded')
        except Exception as e:_predictor_error=str(e); log.warning('Model warm-up skipped: %s',e)

@app.on_event('startup')
def startup():
    init_db(); threading.Thread(target=_warmup,daemon=True).start()
@app.get('/')
def index():return FileResponse(STATIC_DIR/'index.html')
@app.get('/display')
def display():return FileResponse(STATIC_DIR/'display'/'index.html')
@app.get('/api/status')
def status():
    missing=[x for x in EXPECTED_MODEL_FILES if not (MODELS_DIR/x).exists()]
    return {'models_ready':not missing,'missing_models':missing,'model_loaded':_predictor is not None,'model_error':_predictor_error,'model_version':'V5_Final_KNN','single_image_test_enabled':SINGLE_IMAGE_TEST_ENABLED,'camera_message':camera.error or 'Camera initializes when live preview starts.','camera_zoom':camera.zoom}
@app.get('/api/patients')
def patients():
    with db() as c:rows=c.execute('SELECT * FROM patients ORDER BY created_at DESC').fetchall()
    return {'patients':[dict(x) for x in rows]}
@app.post('/api/patients')
def create_patient(p:PatientInput):
    name=p.name.strip()
    if not name:raise HTTPException(400,'Patient name is required.')
    pid='PRAK-'+uuid.uuid4().hex[:8].upper(); created=time.strftime('%Y-%m-%d %H:%M:%S')
    with db() as c:c.execute('INSERT INTO patients VALUES(?,?,?,?)',(pid,name,p.age,created))
    return {'patient_id':pid,'name':name,'age':p.age,'created_at':created}
@app.get('/api/patients/{patient_id}/history')
def patient_history(patient_id:str):
    with db() as c:
        patient=c.execute('SELECT * FROM patients WHERE patient_id=?',(patient_id,)).fetchone()
        if not patient:raise HTTPException(404,'Patient not found.')
        rows=c.execute('SELECT a.session_id,a.created_at,a.dominant_prakriti,a.average_probabilities_json,a.analyzed_at,COUNT(i.filename) image_count FROM assessments a LEFT JOIN assessment_images i ON i.session_id=a.session_id WHERE a.patient_id=? GROUP BY a.session_id ORDER BY a.created_at DESC',(patient_id,)).fetchall()
    history=[]
    for r in rows:
        item=dict(r);item['average_probabilities']=json.loads(item.pop('average_probabilities_json') or '{}');history.append(item)
    with db() as c:
        tests=c.execute('SELECT test_id,filename,created_at,dominant_prakriti,probabilities_json FROM single_tests WHERE patient_id=? ORDER BY created_at DESC',(patient_id,)).fetchall()
    for t in tests:
        item=dict(t); item['mode']='single_image_test'; item['probabilities']=json.loads(item.pop('probabilities_json') or '{}'); history.append(item)
    history.sort(key=lambda x:x.get('created_at',''),reverse=True)
    return {'patient':dict(patient),'assessments':history}

@app.delete('/api/patients/{patient_id}')
def delete_patient(patient_id:str):
    with session_lock:
        with db() as c:
            if not c.execute('SELECT 1 FROM patients WHERE patient_id=?',(patient_id,)).fetchone():raise HTTPException(404,'Patient not found.')
            rows=c.execute('SELECT i.filename FROM assessment_images i JOIN assessments a ON i.session_id=a.session_id WHERE a.patient_id=?',(patient_id,)).fetchall()
            test_rows=c.execute('SELECT filename FROM single_tests WHERE patient_id=?',(patient_id,)).fetchall()
            for row in rows:_delete_files(row['filename'])
            for row in test_rows:
                (SINGLE_TEST_DIR/Path(row['filename']).name).unlink(missing_ok=True)
                stem=Path(row['filename']).stem
                for extra in SINGLE_TEST_DIR.glob(stem+'_*'):
                    if extra.is_file(): extra.unlink(missing_ok=True)
            c.execute('DELETE FROM assessment_images WHERE session_id IN (SELECT session_id FROM assessments WHERE patient_id=?)',(patient_id,))
            c.execute('DELETE FROM assessments WHERE patient_id=?',(patient_id,));c.execute('DELETE FROM single_tests WHERE patient_id=?',(patient_id,));c.execute('DELETE FROM patients WHERE patient_id=?',(patient_id,))
        if session.get('patient_id')==patient_id:session.update(patient_id=None,session_id=None,images=[],analysis_status='idle');_touch()
    return {'deleted':patient_id}

@app.post('/api/session/start')
def start_session(p:SessionInput):
    with db() as c:
        if not c.execute('SELECT 1 FROM patients WHERE patient_id=?',(p.patient_id,)).fetchone():raise HTTPException(404,'Patient not found.')
        sid='SES-'+time.strftime('%Y%m%d-')+uuid.uuid4().hex[:6].upper(); created=time.strftime('%Y-%m-%d %H:%M:%S')
        c.execute('INSERT INTO assessments(session_id,patient_id,created_at) VALUES(?,?,?)',(sid,p.patient_id,created))
    with session_lock:session.update(patient_id=p.patient_id,session_id=sid,images=[],analysis_status='idle',dominant_prakriti=None,average_probabilities={},analyzed_at=None);_touch()
    return _snapshot()
@app.get('/api/session')
def get_session():return _snapshot()
@app.post('/api/camera/zoom')
def zoom(p:dict):
    try:camera.set_zoom(p.get('zoom'))
    except (TypeError,ValueError) as e:raise HTTPException(400,str(e)) from e
    return {'zoom':camera.zoom}
@app.get('/api/camera/stream')
def stream():
    def frames():
        while True:
            try:yield b'--frame\r\nContent-Type: image/jpeg\r\nCache-Control: no-cache\r\n\r\n'+camera.preview_jpeg()+b'\r\n';time.sleep(.08)
            except Exception as e:log.warning('Camera stream unavailable: %s',e);break
    return StreamingResponse(frames(),media_type='multipart/x-mixed-replace; boundary=frame')

def _register(path,source,image_type):
    if image_type not in VALID_IMAGE_TYPES:path.unlink(missing_ok=True);raise HTTPException(400,'Select Palmar, Dorsal or Lateral.')
    with session_lock:
        if not session['session_id']:path.unlink(missing_ok=True);raise HTTPException(409,'Select a patient and start an assessment first.')
        old=next((x for x in session['images'] if x['image_type']==image_type),None)
        if old and old['status']=='processing':path.unlink(missing_ok=True);raise HTTPException(409,'This position is currently being analysed.')
        if old:
            session['images'].remove(old)
            with db() as c:c.execute('DELETE FROM assessment_images WHERE filename=?',(old['filename'],))
            _delete_files(old['filename'])
        item={'filename':path.name,'image_url':f'/prakriti/api/images/{path.name}','source':source,'image_type':image_type,'status':'ready','result':None,'error':None,'created_at':time.time()}
        with db() as c:c.execute('INSERT INTO assessment_images VALUES(?,?,?,?,?,?,?,?)',(path.name,session['session_id'],image_type,source,'ready',None,None,item['created_at']))
        session['images'].append(item);session['analysis_status']='idle';_touch();return item
@app.post('/api/camera/capture')
def capture(p:CaptureInput):
    if not session['session_id']:raise HTTPException(409,'Select a patient first.')
    path=CAPTURES_DIR/f"{p.image_type}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}.jpg"
    try:camera.save(path)
    except Exception as e:raise HTTPException(503,f'Camera capture failed: {e}') from e
    return _register(path,'Raspberry Pi camera',p.image_type)
@app.post('/api/upload')
async def upload(file:UploadFile=File(...),image_type:str='palmar'):
    if file.content_type not in {'image/jpeg','image/png','image/webp','image/bmp'}:raise HTTPException(400,'Upload JPG, PNG, WEBP or BMP.')
    data=await file.read()
    if not data or len(data)>15*1024*1024:raise HTTPException(400,'Image is empty or larger than 15 MB.')
    ext=Path(file.filename or 'image.jpg').suffix.lower();ext=ext if ext in IMAGE_SUFFIXES else '.jpg'
    path=CAPTURES_DIR/f"{image_type}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}{ext}";path.write_bytes(data)
    if cv2.imread(str(path)) is None:path.unlink(missing_ok=True);raise HTTPException(400,'Invalid image file.')
    return _register(path,'Uploaded test image',image_type)
@app.delete('/api/session/{filename}')
def remove_image(filename:str):
    safe=Path(filename).name
    with session_lock:
        item=next((x for x in session['images'] if x['filename']==safe),None)
        if not item:raise HTTPException(404,'Image not found in current session.')
        if item['status']=='processing':raise HTTPException(409,'Image is processing.')
        session['images'].remove(item)
        with db() as c:c.execute('DELETE FROM assessment_images WHERE filename=?',(safe,))
        _touch()
    return {'removed':safe,'session':_snapshot()}
@app.delete('/api/session')
def clear_session():
    with session_lock:
        if any(x['status']=='processing' for x in session['images']):raise HTTPException(409,'Cannot clear during analysis.')
        with db() as c:
            for x in session['images']:c.execute('DELETE FROM assessment_images WHERE filename=?',(x['filename'],))
        session['images'].clear();session['analysis_status']='idle';_touch()
    return _snapshot()
@app.post('/api/predict/{filename}')
def predict(filename:str):
    global _predictor_error
    with session_lock:
        if len(session['images']) != MAX_SESSION_IMAGES or {x['image_type'] for x in session['images']} != VALID_IMAGE_TYPES:
            raise HTTPException(409,'Capture Palmar, Dorsal and Lateral images before analysis.')
    safe=Path(filename).name;path=CAPTURES_DIR/safe
    if path.suffix.lower() not in IMAGE_SUFFIXES or not path.is_file():raise HTTPException(404,'Image not found.')
    with session_lock:
        item=next((x for x in session['images'] if x['filename']==safe),None)
        if not item:raise HTTPException(404,'Image is not in current session.')
        if item['status']=='processing':raise HTTPException(409,'Already analysing.')
        if item['status']=='done':return item['result']
        item['status']='processing';item['error']=None;session['analysis_status']='processing';_touch()
    try:
        with _predict_lock:result=_load_predictor().predict(path)
        result['captured_image_url']=f'/prakriti/api/images/{path.name}'
        with session_lock:
            item.update(status='done',result=result,error=None);session['analysis_status']='complete' if all(x['status']=='done' for x in session['images']) else 'partial'
            with db() as c:
                c.execute('UPDATE assessment_images SET status=?,result_json=?,error=NULL WHERE filename=?',('done',json.dumps(result),safe))
                completed=c.execute("SELECT image_type,result_json FROM assessment_images WHERE session_id=? AND status='done'",(session['session_id'],)).fetchall()
                if len(completed)==MAX_SESSION_IMAGES and {r['image_type'] for r in completed}==VALID_IMAGE_TYPES:
                    parsed=[json.loads(r['result_json']) for r in completed]
                    averages={d:sum(next((float(x.get('internal_probability',0)) for x in res.get('predictions',[]) if x.get('dosha')==d),0.0) for res in parsed)/MAX_SESSION_IMAGES for d in ('Vatham','Pitham','Kapham')}
                    dominant=max(averages,key=averages.get)
                    analyzed=time.strftime('%Y-%m-%d %H:%M:%S')
                    c.execute('UPDATE assessments SET dominant_prakriti=?,average_probabilities_json=?,analyzed_at=? WHERE session_id=?',(dominant,json.dumps(averages),analyzed,session['session_id']))
                    session['dominant_prakriti']=dominant;session['average_probabilities']=averages;session['analyzed_at']=analyzed
            _touch()
        return result
    except Exception as e:
        _predictor_error=str(e);log.exception('Prediction failed')
        with session_lock:
            item.update(status='error',error=str(e));session['analysis_status']='error'
            with db() as c:c.execute('UPDATE assessment_images SET status=?,error=? WHERE filename=?',('error',str(e),safe))
            _touch()
        raise HTTPException(500,str(e)) from e

@app.post('/api/test/single/upload')
async def single_image_upload(file:UploadFile=File(...), patient_id:str=Form(...)):
    """Patient-linked single-image test. Background removal is used only here."""
    if not SINGLE_IMAGE_TEST_ENABLED: raise HTTPException(404,'Single-image testing is disabled.')
    if not patient_id: raise HTTPException(400,'Select a patient before testing.')
    with db() as c:
        patient=c.execute('SELECT * FROM patients WHERE patient_id=?',(patient_id,)).fetchone()
    if not patient: raise HTTPException(404,'Selected patient not found.')
    if file.content_type not in {'image/jpeg','image/png','image/webp','image/bmp'}:
        raise HTTPException(400,'Upload JPG, PNG, WEBP or BMP.')
    data=await file.read()
    if not data or len(data)>15*1024*1024: raise HTTPException(400,'Image is empty or larger than 15 MB.')
    ext=Path(file.filename or 'forearm.jpg').suffix.lower()
    ext=ext if ext in IMAGE_SUFFIXES else '.jpg'
    path=SINGLE_TEST_DIR/f"single_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}{ext}"
    path.write_bytes(data)
    if cv2.imread(str(path)) is None:
        path.unlink(missing_ok=True); raise HTTPException(400,'Invalid image file.')
    try:
        with _predict_lock: result=_load_predictor().predict(path)
        return _save_single_test(patient, path, result)
    except Exception as e:
        log.exception('Single-image prediction failed')
        raise HTTPException(500,str(e)) from e


@app.post('/api/test/single/capture')
def single_image_capture(p:dict):
    """Capture one image from live Pi camera and test it for selected patient."""
    if not SINGLE_IMAGE_TEST_ENABLED: raise HTTPException(404,'Single-image testing is disabled.')
    patient_id=str(p.get('patient_id') or '')
    if not patient_id: raise HTTPException(400,'Select a patient before testing.')
    with db() as c:
        patient=c.execute('SELECT * FROM patients WHERE patient_id=?',(patient_id,)).fetchone()
    if not patient: raise HTTPException(404,'Selected patient not found.')
    path=SINGLE_TEST_DIR/f"single_camera_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
    try:
        camera.save(path)
        with _predict_lock: result=_load_predictor().predict(path)
        return _save_single_test(patient, path, result)
    except Exception as e:
        path.unlink(missing_ok=True); log.exception('Single-image camera test failed')
        raise HTTPException(500,str(e)) from e


def _diet_guidance(dosha):
    return {
      'Vatham': {'Vegetables':'White pumpkin (ash gourd), drumstick, white field beans, bitter gourd, elephant foot yam','Greens (keerai)':'Kuppaimeni, munnai, aarai, velai, manathakkali, mukurattai, Malabar spinach','Soups and rasam':'White sarandai, bitter gourd, drumstick, tender stems, thoothuvalai','Dried and fried (vattral)':'Turkey berry, snake gourd, thoothuvalai fruit, gooseberry, ivy gourd, toor dal, brinjal','Pickles (oorukaai)':'Citron, thaanri, kadukkai, thetran, ginger','Salt':'Indu salt (rock salt) is safe'},
      'Pitham': {'Vegetables':'Cucumber, bitter gourd, snake gourd, ridge gourd, brinjal, ash gourd, drumstick, onion, banana flower, banana stem','Greens (keerai)':'Puliyarai, kovai, drumstick leaves, Malabar spinach, vallarai, manathakkali','Soups and rasam':'Malabar spinach, agathi, tender coconut kernel, velai','Dried and fried (vattral)':'Mulli, peippudol, thoothuvalai, turkey berry, green gram or cowpea, manathakkali','Pickles (oorukaai)':'Green pepper, ginger, thoothuvalai fruit, muppalam, lime','Salt':'Not specified in the supplied reference'},
      'Kapham': {'Vegetables':'Brinjal, field beans, bitter gourd, fig, jackfruit, cowpea, bottle gourd, ridge gourd, banana stem, radish, drumstick, onion','Greens (keerai)':'Kaarai, kovai, munnai, sembai, nerunjil, aarai, kuppaimeni, vallarai, drumstick, ponnanganni','Soups and rasam':'Ajwain, mustard, dill, fenugreek, coriander, dry ginger, agathi, bitter gourd','Dried and fried (vattral)':'Turkey berry, black nightshade, thoothuvalai, pirandai, ivy gourd, amla','Pickles (oorukaai)':'Turmeric, pepper, banana stem','Salt':'Rock salt, sea salt, Indu salt'}
    }.get(dosha,{})


def _save_single_test(patient, path, result):
    probs={x['dosha']:float(x.get('internal_probability',x.get('probability',0))) for x in result.get('predictions',[])}
    dominant=max(probs,key=probs.get) if probs else 'Unclassified'
    test_id='TST-'+time.strftime('%Y%m%d-')+uuid.uuid4().hex[:6].upper()
    created=time.strftime('%Y-%m-%d %H:%M:%S')
    result.update({'test_id':test_id,'patient':dict(patient),'patient_id':patient['patient_id'],'patient_name':patient['name'],'created_at':created,'dominant_prakriti':dominant,'probabilities':probs,'dietary_guidance':_diet_guidance(dominant),'test_mode':'single_image'})
    with db() as c:
        c.execute('INSERT INTO single_tests VALUES(?,?,?,?,?,?,?)',(test_id,patient['patient_id'],path.name,created,json.dumps(result),dominant,json.dumps(probs)))
    result['captured_image_url']=f'/prakriti/api/test/single/image/{path.name}'
    return result


@app.get('/api/test/single/image/{filename}')
def single_test_image(filename:str):
    p=SINGLE_TEST_DIR/Path(filename).name
    if not p.is_file(): raise HTTPException(404,'Test image not found.')
    return FileResponse(p)

@app.get('/api/images/{filename}')
def image(filename:str):
    p=CAPTURES_DIR/Path(filename).name
    if not p.is_file():raise HTTPException(404,'Image not found.')
    return FileResponse(p)
@app.get('/api/processed/{kind}/{filename}')
def processed(kind:str,filename:str):
    suffix={'foreground':'foreground','mask':'rembg_mask','outline':'outline'}.get(kind)
    if not suffix:raise HTTPException(400,'Unknown preview type.')
    stem=Path(filename).stem
    candidates=[CAPTURES_DIR/f'{stem}_{suffix}.png',SINGLE_TEST_DIR/f'{stem}_{suffix}.png']
    p=next((candidate for candidate in candidates if candidate.is_file()),None)
    if p is None:raise HTTPException(404,'Preview not found.')
    return FileResponse(p)

def export_zip(patient_id=None,session_id=None,export_type='originals'):
    if export_type not in {'originals','complete'}:raise HTTPException(400,'Unknown export format.')
    with db() as c:
        q='''SELECT i.*,a.patient_id,a.created_at assessment_created,a.dominant_prakriti,a.average_probabilities_json,a.analyzed_at,p.name,p.age,p.created_at patient_created FROM assessment_images i JOIN assessments a ON i.session_id=a.session_id JOIN patients p ON p.patient_id=a.patient_id WHERE 1=1''';args=[]
        if patient_id:q+=' AND a.patient_id=?';args.append(patient_id)
        if session_id:q+=' AND a.session_id=?';args.append(session_id)
        rows=[dict(r) for r in c.execute(q+' ORDER BY a.created_at,i.image_type',args).fetchall()]
    if not rows:raise HTTPException(404,'No images found for this export.')
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
        meta={'format':export_type,'exported_at':time.strftime('%Y-%m-%d %H:%M:%S'),'assessments':[]}
        for r in rows:
            base=f"prakriti/{r['patient_id']}/{r['session_id']}";orig=CAPTURES_DIR/r['filename']
            if orig.exists():z.write(orig,f'{base}/{r["image_type"]}{orig.suffix.lower()}')
            rec={k:r[k] for k in ['patient_id','name','age','patient_created','session_id','assessment_created','image_type','filename','source','status','created_at']};
            if export_type=='complete':rec['prediction']=json.loads(r['result_json']) if r['result_json'] else None;rec['error']=r['error']
            rec['prediction']=json.loads(r['result_json']) if r['result_json'] else None
            rec['dominant_prakriti']=r['dominant_prakriti'];rec['average_probabilities']=json.loads(r['average_probabilities_json'] or '{}');rec['analyzed_at']=r['analyzed_at']
            meta['assessments'].append(rec)
            if export_type=='complete':
                for suf,label in [('foreground','foreground.png'),('rembg_mask','mask.png'),('outline','outline.png')]:
                    f=CAPTURES_DIR/f'{orig.stem}_{suf}.png'
                    if f.exists():z.write(f,f'{base}/processed/{r["image_type"]}_{label}')
        z.writestr('prakriti/metadata.json',json.dumps(meta,indent=2,ensure_ascii=False))
    b.seek(0);return b
@app.post('/api/local-export')
def local_export(p:ExportInput):
    b=export_zip(p.patient_id,p.session_id,p.export_type)
    return StreamingResponse(b,media_type='application/zip',headers={'Content-Disposition':f'attachment; filename=prakriti_{p.export_type}.zip'})

def _safe_folder_name(value):
    import re
    return re.sub(r'[^\w.-]+','_',str(value).strip(),flags=re.UNICODE).strip('._') or 'Patient'


@app.post('/api/training-data/save')
def save_training_session():
    """Persist raw, unprocessed Palmar/Dorsal/Lateral images as a training session."""
    with session_lock:
        if not session.get('patient_id') or not session.get('session_id'):
            raise HTTPException(409,'Select a patient and start a data-acquisition session.')
        if len(session['images']) != 3 or {x['image_type'] for x in session['images']} != VALID_IMAGE_TYPES:
            raise HTTPException(409,'Capture all three views: Palmar, Dorsal and Lateral.')
        with db() as c:
            patient=c.execute('SELECT * FROM patients WHERE patient_id=?',(session['patient_id'],)).fetchone()
        if not patient: raise HTTPException(404,'Patient not found.')
        folder=f"{_safe_folder_name(patient['patient_id'])}_{_safe_folder_name(patient['name'])}"
        dest=TRAINING_DATA_DIR/folder/session['session_id']
        dest.mkdir(parents=True,exist_ok=True)
        manifest={'patient_id':patient['patient_id'],'patient_name':patient['name'],'age':patient['age'],'session_id':session['session_id'],'created_at':time.strftime('%Y-%m-%d %H:%M:%S'),'background_removed':False,'images':[]}
        for item in session['images']:
            src=CAPTURES_DIR/Path(item['filename']).name
            if not src.is_file(): raise HTTPException(404,f"Missing captured image {item['filename']}")
            ext=src.suffix.lower() or '.jpg'
            target=dest/f"{item['image_type']}{ext}"
            shutil.copy2(src,target)
            manifest['images'].append({'view':item['image_type'],'filename':target.name,'source':item['source']})
        (dest/'metadata.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
        return {'saved':True,'folder':str(dest.relative_to(BASE_DIR)),'session_id':session['session_id'],'images':manifest['images'],'background_removed':False}


@app.get('/api/training-data/export')
def export_training_data(patient_id:str|None=None):
    root=TRAINING_DATA_DIR
    if not root.exists(): raise HTTPException(404,'No training data has been saved yet.')
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
        count=0
        for patient_folder in root.iterdir():
            if not patient_folder.is_dir(): continue
            if patient_id and not patient_folder.name.startswith(_safe_folder_name(patient_id)+'_'): continue
            for file in patient_folder.rglob('*'):
                if file.is_file():
                    z.write(file,file.relative_to(root.parent))
                    count+=1
    if not count: raise HTTPException(404,'No saved training data found for this selection.')
    b.seek(0)
    return StreamingResponse(b,media_type='application/zip',headers={'Content-Disposition':'attachment; filename=prakriti_training_dataset.zip'})


@app.get('/api/test/single/report/{test_id}')
def single_test_report(test_id:str):
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
    except Exception as e: raise HTTPException(503,'PDF reporting requires reportlab. Install requirements.txt.') from e
    with db() as c:
        row=c.execute('SELECT t.*,p.name,p.age FROM single_tests t JOIN patients p ON p.patient_id=t.patient_id WHERE t.test_id=?',(test_id,)).fetchone()
    if not row: raise HTTPException(404,'Test report not found.')
    data=json.loads(row['result_json']); buff=io.BytesIO()
    doc=SimpleDocTemplate(buff,pagesize=A4,rightMargin=18*mm,leftMargin=18*mm,topMargin=16*mm,bottomMargin=16*mm)
    styles=getSampleStyleSheet(); story=[]
    story += [Paragraph('Forearm-Based Prakriti Classification',styles['Title']),Paragraph('Single-image assessment report',styles['Heading2']),Spacer(1,8)]
    details=[["Patient name",row['name']],["Patient ID",row['patient_id']],["Age",str(row['age'])],["Test ID",test_id],["Date",row['created_at']]]
    t=Table(details,colWidths=[38*mm,125*mm]);t.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,colors.lightgrey),('BACKGROUND',(0,0),(0,-1),colors.whitesmoke),('PADDING',(0,0),(-1,-1),7)]));story += [t,Spacer(1,16)]
    dominant=Table([[f"Dominant Prakriti: {row['dominant_prakriti']}"]],colWidths=[163*mm])
    dominant.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#f4eee5')),('BOX',(0,0),(-1,-1),.8,colors.HexColor('#9b8064')),('TEXTCOLOR',(0,0),(-1,-1),colors.HexColor('#604a35')),('FONTNAME',(0,0),(-1,-1),'Helvetica-Bold'),('FONTSIZE',(0,0),(-1,-1),17),('PADDING',(0,0),(-1,-1),14)]))
    story += [dominant,Spacer(1,16),Paragraph('Dietary guidance',styles['Heading2'])]
    from xml.sax.saxutils import escape
    diet_rows=[["Category","Guidance"]]
    for cat,items in data.get('dietary_guidance',{}).items():
        diet_rows.append([Paragraph(f'<b>{escape(str(cat))}</b>',styles['BodyText']),Paragraph(escape(str(items)),styles['BodyText'])])
    if len(diet_rows)>1:
        diet_table=Table(diet_rows,colWidths=[43*mm,120*mm],repeatRows=1)
        diet_table.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,colors.lightgrey),('BACKGROUND',(0,0),(-1,0),colors.whitesmoke),('VALIGN',(0,0),(-1,-1),'TOP'),('PADDING',(0,0),(-1,-1),8)]))
        story.append(diet_table)
    story += [Spacer(1,10),Paragraph('Processed forearm image',styles['Heading2'])]
    imgpath=CAPTURES_DIR/f"{Path(row['filename']).stem}_foreground.png"
    if not imgpath.exists(): imgpath=SINGLE_TEST_DIR/f"{Path(row['filename']).stem}_foreground.png"
    if imgpath.exists():
        im=RLImage(str(imgpath),width=75*mm,height=75*mm,kind='proportional');story.append(im)
    story += [Spacer(1,10),Paragraph('Research prototype output only. This report is not a medical diagnosis. Classifier scores are model outputs and should not be interpreted as clinical probabilities.',styles['Italic'])]
    doc.build(story);buff.seek(0)
    return StreamingResponse(buff,media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename=prakriti_report_{test_id}.pdf'})


@app.on_event('shutdown')
def shutdown():camera.stop()
