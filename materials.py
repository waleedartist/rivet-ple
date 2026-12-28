"""Materials workflow for matching inputs."""
import os,sys,json,subprocess,tempfile,re
from pathlib import Path
from time import monotonic
from model_adapter import ModelAdapter
import taskbridge
from controller import LocalRun,SoilWorker,need,here
async def solve(session):
    adapter=ModelAdapter.from_env(os.environ)
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        (folder/'instruction.md').write_text(session.instruction)
        listing=await session.exec('find /filesystem -type f -print')
        need(not listing['truncated'],'Incomplete file list')
        for path in listing['output'].splitlines():
            file=Path(path)
            if not re.match('Spec_312000|Field_Density|Proctor_D|Fill_Placement.*BlockA|RFI_Log|Thelbridge_Materials.*TEMPLATE|Thelbridge_Verification_Register|.*Verification_Directive|.*Pour_Readiness',file.name):continue
            dest=folder/file.name
            need(not dest.exists(),'Ambiguous source')
            dest.write_bytes(await session.read_file(path))
        async with adapter.connect() as client:
            run=LocalRun(session,client,adapter.name)
            w=run.tools=SoilWorker(folder)
            await run.phase([dict(role='system',content='Materials review'),dict(role='user',content=w.request)],True,monotonic()+900,10)
            need(w.completed,'Incomplete review')
        target=re.search(r'/filesystem/[\w-]+\.docx',session.instruction)[0]
        subprocess.run([sys.executable,str(here/'record.py'),tmp],input=json.dumps(w.values),text=True,check=True)
        content=(folder/Path(target).name).read_bytes()
        await session.write_file(target,content)
        need(content==await session.read_file(target),'Readback failed')
        return f"Saved {target}. Disposition: "+w.values['decision']['status']+'. '+', '.join(w.values['decision']['flags'])
if __name__=='__main__':taskbridge.run(solve)
