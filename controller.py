from harness import Run
from types import SimpleNamespace
from pathlib import Path
import sys,subprocess,json
here=Path(__file__).resolve().parent
def need(ok,msg):
    if not ok: raise ValueError(msg)
class LocalRun(Run):
    async def request(self,messages,worker,wrap,stop_at):
        self.calls+=1
        if self.tools.completed:
            return None
        menu=self.tools.options()
        reminder=messages[-1]["content"] if messages[-1]["role"]=="tool" else ""
        async def choose(question,options):
            labels={chr(65+i):v for i,v in enumerate(options)}
            messages=[{"role":"system","content":"Select the best available option. Answer one letter only."},
                      {"role":"user","content":self.tools.request+"\n"+question+"\n"+
                        "\n".join(k+". "+v for k,v in labels.items())}]
            if len(labels)==1:
                return options[0]
            response=await self.client.chat.completions.create(
                model=self.model,messages=messages,temperature=0,max_tokens=8)
            await self.session.usage(self.model,response.usage.prompt_tokens,response.usage.completion_tokens)
            chosen=response.choices[0].message.content.strip().upper()
            need(chosen[:1] in labels, "Invalid model selection")
            return labels[chosen[0]]
        options=menu
        answer=await choose("Completed actions: "+str(self.tools.done)+"\nLast result: "+reminder+
                      "\nWhat tool should run next?",list(options.values()))
        name=next(k for k,v in options.items() if v==answer)
        args={}
        print("Qwen selected",name,args,flush=True)
        self.tools.events.append({"generation":answer,"action":name,"args":args})
        call=dict(id=str(self.calls),type="function",function=dict(name=name,arguments=json.dumps(args)))
        msg=dict(role="assistant",content="",tool_calls=[call])
        return SimpleNamespace(finish_reason="tool_calls",message=SimpleNamespace(model_dump=lambda **kw:msg))


class SoilWorker:
    images=[]
    completed=False
    def __init__(self,root):
        self.root=root
        self.request=(root/'instruction.md').read_text()
        self.events=[]; self.done=[]; self.values={}
        if 'compaction' not in self.request or 'Field Density' not in self.request:
            raise ValueError('Unsupported task')
    def options(self):
        if self.completed:return {}
        choices={'specification':'Determine contract limits and laboratory reference',
                 'field':'Inspect test results and reported basis',
                 'placement':'Check the placed source, lift details and approval conditions'}
        return {k:v for k,v in choices.items() if k not in self.done} or {'decision':'Compare each test against both criteria and check source evidence'}
    async def call(self,fn,worker):
        name=fn['name']
        if name not in self.options():raise ValueError(name)
        value=json.loads(subprocess.check_output([sys.executable,str(here/'soil.py'),str(self.root),name],
                         input=json.dumps(self.values),text=True))
        self.values[name]=value
        self.done.append(name)
        self.completed=name=='decision'
        return json.dumps(value)
