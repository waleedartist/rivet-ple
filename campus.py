"""Campus workflow for matching inputs."""
import hashlib,os,shlex
from pathlib import Path
import taskbridge
from model_adapter import ModelAdapter
from cooling_agent import solve as previous

async def solve(session):
    if not all(k in session.instruction for k in ('agent_view.json','submission/model.ifc','wetland')):
        return await previous(session)
    adapter=ModelAdapter.from_env(os.environ)
    result=await session.exec('pwd; test -f agent_view.json && test -f submission/model.ifc')
    if result['exit_code']:
        raise RuntimeError(str(result))
    root=result['output'].strip().splitlines()[0]
    async with adapter.connect() as client:
        goal=session.instruction.split('## Goal')[1].split('## Constraints')[0].strip()
        for request in (goal,goal.split('Among feasible designs')[-1]):
            result=await client.chat.completions.create(model=adapter.name,messages=[
                {'role':'system','content':'Classify the optimization goal. COST means minimize weighted length. NOISE means minimize sound level. Answer with just the category.'},
                {'role':'user','content':'Minimize acoustic exposure.'},
                {'role':'assistant','content':'NOISE'},
                {'role':'user','content':'Minimize cable and road quantities.'},
                {'role':'assistant','content':'COST'},
                {'role':'user','content':request+' /no_think'}],
                max_tokens=48,temperature=0)
            answer=(result.choices[0].message.content or '').split('</think>')[-1].strip().lower().strip('*.')
            print("Model classification",repr(answer),flush=True)
            if answer in ('cost','noise'):
                preference=answer
                break
        else:
            preference='cost'
            print('Fallback to weighted cost',flush=True)
    source=Path(__file__).with_name('siteplan.py').read_bytes()
    script='/tmp/siteplan.py'
    await session.write_file(script,source)
    if await session.read_file(script)!=source:
        raise IOError("Transfer failed")
    report=await session.exec(shlex.join(['python3',script,root,preference]),timeout_sec=240)
    print(report,flush=True)
    if report['exit_code']:
        raise RuntimeError('No design')
    artifact=await session.read_file(root+'/submission/model.ifc')
    if not artifact.strip().endswith(b'END-ISO-10303-21;'):
        raise ValueError('Incomplete STEP')
    print('Delivered SHA256',hashlib.sha256(artifact).hexdigest(),flush=True)
    return "Saved submission/model.ifc. Independent review required."

if __name__=='__main__':
    taskbridge.run(solve)
