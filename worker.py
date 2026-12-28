"""Local kit integration of the Phase 5 constrained estimate workflow."""
from pathlib import Path
from types import SimpleNamespace
from time import monotonic
import asyncio,sys,re,json,os,subprocess,hashlib
from datetime import datetime

HERE=Path(__file__).resolve().parent
from harness import Run
from takeoff import scan,calculate,need,find


class Worker:
    images=[]
    def __init__(self,root,request,out,docpy):
        self.root,self.request,self.out,self.docpy=root,request,out,docpy
        self.done=[]
        self.events=[]
        self.rules={}
        self.completed=False

    def options(self):
        if not self.done:
            return {"inventory":"Inspect the available documents"}
        missing={k:v for k,v in {"tables":"Read Excel estimate and reach schedule",
                 "drawings":"Extract PDF profiles and published unit rates"}.items() if k not in self.done}
        if missing:
            return missing
        for k,v in [("price","Calculate costs and bond"),("memo","Generate Word memo"),
                    ("verify","Validate saved document")]:
            if k not in self.done:
                return {k:v}
        return {}

    def word(self,mode):
        result=subprocess.run([self.docpy,str(HERE/"word.py"),mode,str(self.doc)],text=True,
            input=json.dumps(self.result,default=str),capture_output=True)
        if result.returncode:
            raise RuntimeError(result.stderr[-900:])
        return result.stdout.strip()

    async def call(self,fn,worker):
        name=fn["name"]
        args=json.loads(fn["arguments"])
        if name not in self.options():
            return "Unavailable. Select a listed function."
        if name=="inventory":
            names=[p.name for p in self.root.rglob("*") if p.suffix.lower() in {".pdf",".xlsx"}]
            response="Inputs: "+", ".join(names)
            self.files,self.data={},{}
        elif name in {"tables","drawings"}:
            ext={".xlsx",".xlsm"} if name=="tables" else {".pdf"}
            files,data=scan(self.root,args["section"],self.request,ext)
            self.files.update(files)
            self.data.update(data)
            response="Extracted "+str({k:len(v) for k,v in data.items()})
        elif name=="price":
            actual_clause=find(r'([^.!?]*"Actual"[^.!?]*)',self.request)
            rounding_clause=find(r'(Round pipe lengths[^.!?]*)',self.request)
            need(re.search(r"already carried stands",actual_clause,re.I),"Ambiguous pricing instruction")
            need(re.search(r"next whole foot",rounding_clause,re.I),"Unsupported rounding instruction")
            self.rules=dict(actual=actual_clause.strip(),rounding=rounding_clause)
            self.events[-1]["evidence"]=self.rules
            self.result=calculate(self.files,self.data,self.request)
            response="Reconciled "+str(self.result["totals"])
        elif name=="memo":
            if "price" not in self.done:
                return "Reconcile quantities and prices first."
            relative=Path(find(r"saved as ([\w./-]+\.docx)",self.request))
            need(not relative.is_absolute() and ".." not in relative.parts,"Invalid document location")
            self.doc=self.out/relative
            self.doc.parent.mkdir(parents=True,exist_ok=True)
            self.result["memo_date"]=datetime.strptime(self.result["date"],"%m/%d/%Y").strftime("%B %d, %Y")
            (self.out/"ledger.json").write_text(json.dumps(self.result,default=str,indent=2))
            response=self.word("write")
        elif name=="verify":
            if "memo" not in self.done:
                return "Generate the Word memo first."
            response=self.word("verify")
            self.completed=True
        self.done.append(name)
        return response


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
        if name in {"tables","drawings"}:
            if not hasattr(self.tools,"section"):
                self.tools.section=await choose("Which numbered Section does the client want reviewed? Ignore project phase numbers.",
                        list(dict.fromkeys(re.findall(r"\b\d+\b",self.tools.request))))
            args={"section":self.tools.section}
        print("Qwen selected",name,args,flush=True)
        self.tools.events.append({"generation":answer,"action":name,"args":args})
        call=dict(id=str(self.calls),type="function",function=dict(name=name,arguments=json.dumps(args)))
        msg=dict(role="assistant",content="",tool_calls=[call])
        return SimpleNamespace(finish_reason="tool_calls",message=SimpleNamespace(model_dump=lambda **kw:msg))


