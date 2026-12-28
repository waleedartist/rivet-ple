"""Run reviewed deterministic computation only inside the development guest."""
from pathlib import Path
import shlex
from delivery import validate

async def run_cv(session,target,specs):
    for file in ['delivery.py','vision.py','search.py','census.py','estimate_cv.py']:
        await session.write_file('/tmp/'+file,Path(__file__).with_name(file).read_bytes())
    cmd=shlex.join(['env','OPENBLAS_NUM_THREADS=1','python3','/tmp/estimate_cv.py',str(target.parent.parent),'/tmp/estimate.zip'])
    result=await session.exec(cmd,timeout_sec=600)
    print('Vision result',result['exit_code'],result['output'][-1000:],flush=True)
    if result['exit_code']:return None
    raw=await session.read_file('/tmp/estimate.zip')
    if validate(raw,specs):return None
    await session.write_file(str(target),raw)
    assert raw==await session.read_file(str(target))
    return 'Preliminary estimate delivered. Independent verification of scope and assemblies required.'
