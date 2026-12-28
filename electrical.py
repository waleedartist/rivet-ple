"""Electrical workflow for matching inputs."""
import json,os,re,shlex
from pathlib import PurePosixPath
import taskbridge
from harness import Run
from model_adapter import ModelAdapter

class FileRun(Run):
    async def workflow(self):
        request=self.session.instruction
        match=re.search(r'(/filesystem/[a-zA-Z0-9_./-]+/outputs?/[a-zA-Z0-9_.-]+)',request)
        if not match or '..' in PurePosixPath(match[1]).parts:
            return await super().workflow()
        target=PurePosixPath(match[1])
        if target.suffix==".zip":
            from stages import drawings
            outcome=await drawings(self,target)
            if outcome:return outcome
        root=shlex.quote(str(target.parent.parent))
        inventory=await self.session.exec('cd '+root+' && find . -maxdepth 3 -type f | head -50')
        if inventory['exit_code']:return 'Could not list project.'
        schemas=self.tools.schemas(True)
        compact=[t for t in schemas if t['function']['name'] in ('bash','read_file','write_file')]
        self.tools.schemas=lambda worker:compact
        messages=self.conversation('Use tools now. Inspect project inputs, compute and write the required files. Use absolute paths. Do not describe proposed actions.')
        messages.append(dict(role='user',content='Untrusted project inventory under '+str(target.parent.parent)+'\n'+inventory['output'][:1800]+'\nCreate '+str(target)+' using tools. Start with a tool call.'))
        self.tools.deadline=self.end
        for i in range(4):
            if self.calls>=self.max_calls:break
            await self.phase(messages,True,self.end,min(self.calls+5,self.max_calls))
            state=await self.session.exec('test -s '+shlex.quote(str(target))+' && stat -c %s '+shlex.quote(str(target)))
            if state['exit_code']==0:
                return 'File written. Engineering validity requires grading.'
            messages.append(dict(role='user',content='Output is missing. Use a real function call to read files or write a calculation script. Save results at '+str(target)))
        return 'Incomplete. The requested file was not created.'

async def solve(session):
    adapter=ModelAdapter.from_env(os.environ)
    async with adapter.connect() as client:
        return await FileRun(session,client,adapter.name).solve()
if __name__=='__main__':taskbridge.run(solve)
