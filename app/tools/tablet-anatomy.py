"""Where each press's time goes, from tablet-press-trace.mjs: handler, style, layout, paint, layerize, commit, raster, draw.
   python tablet-anatomy.py <trace.json> keydown|pointerdown,pointerup"""
import json,sys
E=json.load(open(sys.argv[1]))['traceEvents']; kinds=sys.argv[2].split(',')
names={}
for e in E:
    if e['name']=='thread_name': names[(e['pid'],e['tid'])]=e['args']['name']
disp=[e for e in E if e['name']=='EventDispatch' and e.get('args',{}).get('data',{}).get('type') in kinds and e.get('dur',0)>0]
main=(disp[0]['pid'],disp[0]['tid'])
M=[e for e in E if (e['pid'],e['tid'])==main and e.get('ph')=='X']
for d in disp:
    t0=d['ts']; win=t0+150000
    print(f"\n{d['args']['data']['type']} handler {d['dur']/1000:.1f} ms")
    top=[]; end=0
    for e in sorted((e for e in M if t0<=e['ts']<win and e.get('dur',0)>1500 and e['name'] not in('ThreadControllerImpl::RunTask','ThreadPool_RunTask')),key=lambda e:(e['ts'],-e['dur'])):
        if e['ts']>=end or e['name'] in('UpdateLayoutTree','Layout','Paint','PrePaint','Layerize','Commit','HitTest','FunctionCall','FireAnimationFrame','EventDispatch','ParseHTML'):
            print(f"  +{(e['ts']-t0)/1000:6.1f}  {e['dur']/1000:6.1f}  {e['name']}"); end=max(end,e['ts']+e['dur'])
    for e in sorted((e for e in E if t0<=e['ts']<win and e['name'] in('BeginMainThreadFrame','ActivateLayerTree','DrawFrame','RequestMainThreadFrame','BeginFrame','Display::DrawAndSwap','Graphics.Pipeline.DrawAndSwap','NeedsBeginFrameChanged','RasterTask')),key=lambda e:e['ts']):
        print(f"     . +{(e['ts']-t0)/1000:6.1f} {e.get('dur',0)/1000:5.1f} {e['name']} [{names.get((e['pid'],e['tid']),'?')}]")
