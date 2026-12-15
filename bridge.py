"""Small local stdio MCP server. No network listener, client secrets or arbitrary commands."""
import base64,json,subprocess,sys,time
from pathlib import Path
from director import jobdir,read
HERE=Path(__file__).resolve().parent
TOOLS={'prepare':'Extract motion, analyze collisions and render a sparse preview for a new job.',
       'repair':'Apply hand collision repair, eye-to-camera gaze tracking, and expression check/refinement, then render revised full-body and face close-up previews.',
       'finish':'Render and verify the full movie only after a passing repair and visual review.',
       'status':'Read job status. Wait up to 45 seconds while running. Repeat while running.',
       'preview':'Read the latest rendered full-body and face close-up previews as images for visual review.'}

def serve(runner=None,only=None):
    runner=runner or [sys.executable,'-X','utf8','-B',str(HERE/'dance.py'),'ai']
    worker=None
    active=None
    def call(name,key):
        nonlocal worker,active
        if only and key!=only:raise ValueError('Job outside session')
        d=jobdir(key)
        op=name.removeprefix('dance_')
        if name!='dance_'+op or op not in TOOLS:raise ValueError('Bad tool')
        def status():return read(d/'status.json')
        if op=='preview':
            phase=status()['phase']
            if phase not in ('prepare','repair','finish'):raise ValueError('No preview yet')
            stem='prepare' if phase=='prepare' else 'repair'
            pic=d/'take'/(stem+'.jpg')
            out=[dict(type='image',mimeType='image/jpeg',data=base64.b64encode(pic.read_bytes()).decode())]
            face=d/'take'/(stem+'_face.jpg')
            if face.is_file():out.append(dict(type='image',mimeType='image/jpeg',data=base64.b64encode(face.read_bytes()).decode()))
            return out
        if op!='status':
            if worker and worker.poll() is None:raise ValueError('Busy')
            if status()['phase']!={'prepare':'new','repair':'prepare','finish':'repair'}[op]:raise ValueError('Read status first')
            if op=='finish' and not status()['passed']:raise ValueError('Review failed')
            with (d/'worker.log').open('ab') as log:
                worker=subprocess.Popen([*runner,op,key],cwd=HERE,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
            active=key
        data=status()
        if active==key and worker:
            try:worker.wait(timeout=45)
            except subprocess.TimeoutExpired:pass
            data=status()
            if worker.returncode is None:data['phase']='running'
            elif worker.returncode:raise ValueError('Job stopped. Inspect worker.log before retrying.')
        with (d/'actions.jsonl').open('a',encoding='utf8') as out:
            out.write(json.dumps([time.time(),op,data['phase']])+'\n')
        return [dict(type='text',text=json.dumps(data,ensure_ascii=False))]
    for line in sys.stdin.buffer:
        if not line.strip():continue
        req={}
        try:
            req=json.loads(line)
            if 'id' not in req:continue
            method=req['method'];params=req.get('params',{})
            if method=='initialize':
                ver=params.get('protocolVersion')
                if ver not in ['2024-11-05','2025-03-26','2025-06-18','2025-11-25']:ver='2025-11-25'
                result=dict(protocolVersion=ver,capabilities={'tools':{}},serverInfo=dict(name='dancebench',version='1.0'))
            elif method=='ping':result={}
            elif method=='tools/list':
                schema=dict(type='object',properties=dict(job=dict(type='string',pattern='^ai-[0-9a-f]{12}$')),required=['job'],additionalProperties=False)
                result=dict(tools=[dict(name='dance_'+k,description=v,inputSchema=schema) for k,v in TOOLS.items()])
            elif method=='tools/call':
                try:result=dict(content=call(params['name'],**{'key':params['arguments']['job']}))
                except Exception as e:result=dict(isError=True,content=[dict(type='text',text=str(e))])
            else:raise KeyError('Unknown method')
            resp=dict(result=result)
        except Exception as e:resp=dict(error=dict(code=-32601 if isinstance(e,KeyError) else -32600,message=str(e)))
        print(json.dumps(dict(jsonrpc='2.0',id=req.get('id'),**resp)),flush=True)
if __name__=='__main__':
    if len(sys.argv)==1:serve()
    elif len(sys.argv)==2:serve(only=jobdir(sys.argv[1]).name)
    else:raise SystemExit('Usage: bridge.py [ai-job]')
