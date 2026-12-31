import sys,threading,types
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parent.parent))
import fatfish as f
def it(t,x=10,y=10):return {"text":t,"x":x,"y":y}
class W:
    def __init__(s,screens):s.s=screens;s.i=0;s.did=[]
    def capture(s):return s.s[s.i]
    def adv(s):s.i=min(s.i+1,len(s.s)-1)
    def click(s,x,y):s.did.append((x,y));s.adv()
    def press(s,k):s.did.append(k);s.adv()
def run(screens,replies,stop=None):
    w=W(screens);r=iter(replies);seen=[]
    def ask(m,sy,u,sc):
        seen.append(u);v=next(r)
        if callable(v):v=v(w)
        return dict(zip(("action","target","reason"),v+("r",)))
    a=f.Agent(w,lambda i:i,ask,f.DEFAULTS,[],stop or threading.Event(),lambda s:None,0)
    return a.run(),w.did,a,seen
A=[it("開始探索"),it("采购中心",50,50)];B=[it("招募")]
r=run([A,B],[("click","0"),("key","esc"),("handback","x")]);assert r[0]=="x" and r[1]==[(10,10),0x1b],r
assert '"clickable": {"0": "開始探索"}' in r[3][0]
r=run([A],[("click","1")]*5);assert r[0]=="連續 5 次沒有進展" and not r[1]
r=run([A],[("key","ENTER")]*5);assert not r[1]
r=run([A,[it("充值")]],[("click","0")]);assert "充值" in r[0] and len(r[1])==1
def chg(w):w.adv();return("click","0")
r=run([A,B],[chg,("handback","ok")]);assert not r[1] and "未點擊" in r[2].log[0]["result"]
s=threading.Event()
def st(w):s.set();return("click","0")
r=run([A,B],[st],s);assert r[0]=="玩家停止" and not r[1]
a=r[2];a.log=[1,2,3];a.ask=lambda *x:{"lessons":["a"," "]};assert a.learn()==["a"]
assert not {"E","Q","F","V"}&set(f.HOTKEYS) and f.HOTKEYS["F1"]==0x70
print("ok")
