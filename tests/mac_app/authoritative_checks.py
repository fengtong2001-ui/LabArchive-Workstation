from runtime.authoritative_stats import VERSIONS, notebook, one_way, selection_stats, tukey
from runtime.gel_profile import _integrate_segment,_separated_peaks,analyze_pixels
from runtime.wb_box_quant import _estimate_tilt_deg
import json
xs=[dict(groupId=str(i),name=k,values=[i*3+j for j in range(1,4)]) for i,k in enumerate('ABC')]
p1=one_way(xs,'tukey')[1]
p2=one_way(xs,'tukey')[1]
assert p1==p2 and tukey.cache_info().hits==1
d=one_way(xs,'dunnett','0')[1]
assert d==one_way(xs,'dunnett','0')[1]
assert len(one_way(xs,'holm',pairs=[{'groupA':'0','groupB':'B'}])[1])==1
assert selection_stats([True,1,None,4,'x'])['mean']==2.5
rows=[dict(blotId='A',group='c',targetValue=4,internalValue=2),dict(blotId='A',group='c',targetValue=50,internalValue=2,excluded=True),dict(blotId='A',group='t',targetValue=8,internalValue=2),dict(blotId='B',group='c',targetValue=2,internalValue=2),dict(blotId='B',group='t',targetValue=6,internalValue=2)]
r=notebook(rows,'c',True)
assert r['groups'][1]['values']==[2,3] and r['groups'][1]['mean']==2.5 and r['groups'][0]['n']==2
assert notebook(rows[1:],'c',True)['error']
assert _estimate_tilt_deg([(0,0),(1,1),(2,2)])==45
v=[1,3,5,3,1,1,4,1]
assert _separated_peaks(v,.8,0,2)==[2,6]
assert _integrate_segment(v,0,4,'local')['netArea']==8
print(json.dumps(dict(versions=VERSIONS, result='PASS',tukeyCache=tukey.cache_info()._asdict(),dunnettSeed=42,dunnettP=[i[-1] for i in d],repeatedDunnett=True,subsetHolm=True,finiteSelectionMean=2.5,perBlotFold=[2,3],missingControlsBlocked=True,excludedControlsSkipped=True,tiltDeg=45,peaks=[2,6],localArea=8),indent=2))
