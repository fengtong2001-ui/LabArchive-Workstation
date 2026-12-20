import sys,os,time,tempfile,json,statistics,shutil
from pathlib import Path
sys.path.insert(0,'tests/mac_app')
from run_tests import (APP, create_env, RPCClient, sha, synthetic_lane_png,
                       decoded_preview_pixels, child_imagej_pids)

def run(app,real):
 with tempfile.TemporaryDirectory() as tmp:
  p=Path(tmp)
  res=app/'Contents/Resources'
  c=RPCClient(res/'AppRuntime/runtime/mac_bridge.py',p,dict(create_env(res),TMPDIR=tmp),os.devnull)
  def rpc(m,**kw):
   r=c.raw(m,kw)
   assert r['ok'],m
   return r['result']
  try:
   root=Path(rpc('project.create_demo',parent=tmp)['projectPath'])
   path=root/'images/test.png'
   src=Path(os.environ['MAC_APP_03_REAL_IMAGE'])
   if real:
    before=sha(src)
    shutil.copyfile(src,path)
   else:path.write_bytes(synthetic_lane_png()[0])
   path.chmod(0o400)
   orig=sha(path)
   rpc('image.open',path='images/test.png',channel='gray')
   rpc('image.profile')
   rows=[]; vals=[];ids=[]
   for angle in [.5,-.5,1,-1,.5,-.5]:
    a=time.perf_counter()
    im=rpc('image.set_display',rotationDeg=angle,padColor='FFFFFF')
    b=time.perf_counter()
    v=rpc('image.profile')
    d=time.perf_counter()
    rows.append([round(1000*x,2) for x in (b-a,d-b,d-a)])
    vals.append((v['peakCount'],[z['netArea'] for z in v['bands']],decoded_preview_pixels(im)))
    ids.append(child_imagej_pids(c.proc.pid))
   assert sha(path)==orig and (not real or sha(src)==before==orig)
   return dict(ms=rows,median=[statistics.median(x) for x in zip(*rows[1:])],peaks=[x[0] for x in vals],sameHelper=bool(ids[0]) and all(x==ids[0] for x in ids),unchanged=True),vals
  finally:c.close()
out={}
for name in ['synthetic','real']:
 old,x=run(Path(sys.argv[1]),name=='real')
 out[name]=dict(old=old)
 if APP.exists():
  new,y=run(APP,name=='real')
  out[name].update(new=new,equal=[all(a[i]==b[i] for a,b in zip(x,y)) for i in range(3)])
 print(name,out[name],flush=True)
