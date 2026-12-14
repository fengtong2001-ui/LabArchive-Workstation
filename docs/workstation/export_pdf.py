"""Build the edition 1.1 reading copy on macOS with Python 3 and ReportLab 4.
Run python3 docs/workstation/export_pdf.py <new-file.pdf>. No network required.
"""
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from functools import lru_cache
import re
import sys

BASE = Path(__file__).resolve().parent
for name, weight in [('Body', 'Light'), ('Strong', 'Medium')]:
    fm.registerFont(TTFont(name, '/System/Library/Fonts/STHeiti ' + weight + '.ttc',
                           subfontIndex=1))
title = '实验档案科研工作站项目规划书'
raw = (BASE / 'PLAN.md').read_text(encoding='utf-8')
sections = re.split(r'(?m)^## ', raw)[1:]
titles = [s.splitlines()[0][3:].strip() for s in sections]
assert len(sections) == 34 and [int(s[:2]) for s in sections] == list(range(1, 35))
output = Path(sys.argv[1])
if output.exists() or output.suffix != '.pdf':
    raise SystemExit("Supply a new PDF output path.")
c = Canvas(str(output), pagesize=A4, pageCompression=1)
c.setTitle(title)
c.setAuthor('实验档案')
c.setCreator('Lab Archive')
c.setSubject('混合架构与 A–K 开发、交接、验收计划')
W,H = A4
L = 42
D = W-2*L
ink = '#142D38'
teal = '#006E68'
slate = '#4D6571'
green = '#9FE5C7'
subtle = '#E8F4EF'
line = '#CBDCD9'
white = '#FFFFFF'
c.showOutline()
draw = True
bounds = []
bad = set()


@lru_cache(None)
def width(s, sz, font):
    return fm.stringWidth(s, font, sz)


def label(x,y,s,size=11,font="Body",color=ink,align="left"):
    if not draw:
        return
    for a in s:
        if ord(a) not in fm.getFont(font).face.charWidths:
            bad.add(a)
    w = width(s,size,font)
    if align == 'right':
        x -= w
    if x < -0.1 or x + w > W+.1:
        bounds.append((c.getPageNumber(), s, x+w))
    c.setFont(font,size)
    c.setFillColor(HexColor(color))
    c.drawString(x,H-y,s)


def bar(x,y,w,h,fill):
    if draw:
        c.setFillColor(HexColor(fill))
        c.rect(x,H-y-h,w,h,stroke=0,fill=1)


def link(page,x,y,w,h):
    c.linkRect('', 's'+str(page), (x,H-y-h,x+w,H-y),relative=0,thickness=0)


def lines(s,limit,size,font='Body'):
    result = []
    line_text = ''
    for word in re.findall(r'[a-zA-Z0-9_.#%+-]+|.',s):
        if width(word,size,font)>limit:
            chunks = list(word)
        else:
            chunks = [word]
        for chunk in chunks:
            if line_text and width(line_text+chunk,size,font)>limit:
                carry = ''
                if chunk[0] in '。！），、；：、”》」」,.!?%' or line_text[-1] in '（“《「':
                    carry = line_text[-1]
                    line_text = line_text[:-1]
                result.append(line_text.rstrip())
                line_text = carry
            if chunk.strip() or line_text:
                line_text += chunk
    if line_text:
        result.append(line_text.rstrip())
    return result


def footer(n):
    bar(L,791,D,0.65,line)
    label(L,811,'实验档案    /    科研工作站    　规划版 1.1',8.8,'Body',slate)
    label(W-L,811,f'{n:02d}    /    38',9.2,'Strong',teal,'right')


def cover():
    c.bookmarkPage("cover")
    c.addOutlineEntry("封面","cover")
    bar(0,0,W,H,ink)
    bar(0,0,10,H,'#16AC8D')
    label(L,60,'LAB ARCHIVE     /     WORKSTATION',11,'Strong',green)
    label(W-L,60,'2026.12.14',11,'Body',white,'right')
    bar(L,80,D,0.7,'#477074')
    label(L,165,'实验档案',42,'Strong',white)
    label(L,226,'科研工作站项目规划书',32,'Strong',white)
    label(L,274,'混合架构、编辑体验、研发规范与验收计划',15,'Body',green)
    bar(L,351,D,.75,'#477074')
    label(L,390,'首个验收场景',12,'Strong',green)
    label(L,431,'修改一个单元格，验证一条完整的数据链',19,'Strong',white)
    for j,(phase,a,b) in enumerate([('01    数据表','B4   3 → 6','改变原始输入'),('02    统计分析','P   0.28786','按相同参数重算'),('03    论文','图表与字段','同版刷新，可追溯')]):
        x=L+j*176
        bar(x,477,151,2,'#3C9889')
        label(x,505,phase,11,'Strong',green)
        label(x,546,a,17,'Strong',white)
        label(x,577,b,11,'Body','#C2D9D9')
    label(L,638,'合成样例与预期值见第 04 节，当前阶段尚未接通。',10,'Body','#B9D3D3')
    bar(L,729,D,.7,'#477074')
    label(L,765,'11 组模块      /      32 张工程任务卡      /      104 条起始用例',12,'Strong',white)
    label(L,797,'版本 1.1    　立项基线与开发交接',10,'Body',green)
    c.showPage()


def toc():
    c.bookmarkPage('contents')
    c.addOutlineEntry('目录与阅读路径','contents')
    label(L,47,'LAB ARCHIVE    /    01',9,'Strong',teal)
    label(L,96,'目录与阅读路径',25,'Strong')
    label(L,128,'点击目录可跳转。阅读章节时，点击右上角可返回本页。',10.6,'Body',slate)
    groups=[('决策与工程规范',0,14,L),('专业编辑器',14,25,L+265),('质量与交接及附图',25,34,L+265)]
    for name,start,end,x in groups:
        y=172 if start!=25 else 172+12*27.8
        label(x,y,name,13,'Strong',teal)
        y+=10
        bar(x,y,242,1.1,teal)
        for idx in range(start,end):
            y+=27.8
            label(x,y,f'{idx+1:02d}',9.5,'Strong',teal)
            caption=titles[idx].replace('\u3000','  ')
            label(x+25,y,caption, min(10.5,184/max(width(caption,10.5,'Body'),1)*10.5),'Body')
            label(x+241,y,f'{idx+3+(2 if idx==33 else 0):02d}',9.4,'Body',slate,'right')
            link(idx+1,x,y-17,242,23)
    bar(L,619,236,130,subtle)
    label(L+13,645,'第一次接手',12,'Strong',teal)
    for i,t in enumerate(['01   当前阶段与第一张任务卡','06   模块边界与依赖方向','29   交接协议与进度校验','30   源码基线的执行步骤']):
        label(L+13,668+21*i,t,10.3)
        link(int(t[:2]),L+11,654+21*i,211,19)
    footer(2)
    c.showPage()


def parse(src):
    rows = src.strip().splitlines()[1:]
    result=[]
    while rows:
        s=rows.pop(0)
        if not s.strip():
            continue
        if s.startswith('|'):
            items=[s]
            while rows and rows[0].startswith('|'):
                items.append(rows.pop(0))
            table = [[a.strip() for a in r.strip('|').split('|')] for r in [items[0]]+items[2:]]
            assert all(len(r)==len(table[0]) for r in table)
            result.append(('table',table))
        elif s.startswith('~~~'):
            group=[]
            while rows and not rows[0].startswith('~~~'):
                group.append(rows.pop(0))
            rows.pop(0)
            result.append(('code',group))
        elif s.startswith('### '):
            result.append(('head',s[4:]))
        elif s.startswith('> '):
            result.append(('lead',s[2:]))
        else:
            result.append(('p',s))
    return result


def table(y,rows,size,idx,scale):
    cols=len(rows[0])
    ratios={2:[.28,.72],3:[.23,.435,.335],4:[.155,.17,.323,.352]}[cols]
    if cols==3:
        ratios={1:[.095,.475,.43],4:[.218,.374,.408],8:[.265,.34,.395],13:[.21,.625,.165],
                26:[.11,.395,.495],27:[.141,.429,.43],30:[.34,.215,.445],
                32:[.13,.41,.46]}.get(idx,ratios)
    if cols==2 and idx in (2,):
        ratios=[.55,.45]
    for j,row in enumerate(rows):
        x=L
        fs=size if j else size*.97
        lead=fs*1.4
        pad=6.3*scale
        h=0
        cells=[]
        for k,(ratio,cell) in enumerate(zip(ratios,row)):
            ww=D*ratio
            urls=re.findall(r'\[([^\]]+)\]\(([^)]+)\)',cell)
            txt=re.sub(r'\[([^\]]+)\]\([^)]+\)',r'\1',cell)
            font='Strong' if not j or not k else 'Body'
            ls=lines(txt,ww-14,fs,font)
            h=max(h,lead*len(ls)+2*pad)
            cells.append((ww,ls,font,urls))
        bar(L,y,D,h,ink if not j else ('#EFF5F4' if j%2 else '#FAFCFC'))
        for k,(ww,ls,font,urls) in enumerate(cells):
            for z,t in enumerate(ls):
                color=white if not j else (teal if (not k or urls) else ink)
                label(x+7,y+pad+fs+z*lead,t,fs,font,color)
                if draw and urls:
                    for tag,url in urls:
                        offset=t.find(tag)
                        if offset>=0:
                            left=x+7+width(t[:offset],fs,font)
                            bottom=H-(y+pad+fs+z*lead+2)
                            c.linkURL(url,(left,bottom,left+width(tag,fs,font),bottom+fs+2),thickness=0)
            x+=ww
        y+=h
        bar(L,y-.45,D,.45,line)
    return y+10*scale


def diagram(idx, y):
    assert idx == 34
    if draw:
        c.drawImage(str(BASE / "figures/boundary.png"), L, H-y-289, D, 289,
                    preserveAspectRatio=True)
    return y + 301


def gallery(section):
    """One landscape page per design, also used by Markdown."""
    global W, H
    cards = re.findall(r'^### (.+)\n\n> (.+)\n\n!\[.*?\]\((figures/[^)]+)\)', section, re.M)
    assert len(cards) == 3
    W, H = landscape(A4)
    c.setPageSize((W, H))
    for i, (heading, note, image) in enumerate(cards):
        if i:
            c.bookmarkPage('view'+str(i))
            c.addOutlineEntry(heading,'view'+str(i),level=1)
        label(31,27,'33    /    工作台设计      '+str(i+1)+' / 3',10,'Strong',teal)
        label(W-31,27,'返回目录    /    1.1',9,'Body',slate,'right')
        c.linkRect('', 'contents', (W-124,H-38,W-24,H-10), relative=0,thickness=0)
        label(31,56,heading,20,'Strong')
        label(W-31,55,'合成样例    /    设计示意',10,'Body',slate,'right')
        note = re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', note)
        ll = lines(note,W-62,11)
        assert len(ll)<=2
        for j,t in enumerate(ll):
            label(31,77+j*15,t,11,'Body',slate)
        top=89+15*(len(ll)-1)
        height=H-top-33
        width=height*1.6
        c.drawImage(str(BASE / image),(W-width)/2,33,width,height,preserveAspectRatio=True)
        label(31,H-13,'实验档案    /    科研工作站    1.1',8.8,'Body',slate)
        label(W-31,H-13,f'{35+i}    /    38',9.2,'Strong',teal,'right')
        c.showPage()
    W,H=A4
    c.setPageSize(A4)


def layout(blocks,idx,scale):
    y=111
    for kind,val in blocks:
        if kind=='p' and val.startswith('!['):
            y=diagram(idx,y)
        elif kind=='head':
            y+=17*scale
            label(L,y,val,13.1*scale,'Strong',teal)
            y+=10*scale
        elif kind=='table':
            y=table(y,val,10.2*scale,idx,scale)
        elif kind=='code':
            fs=min([9*scale]+[(D-24)/width(t,1,'Body') for t in val])
            bar(L,y,D,(len(val)+1)*15*scale,ink)
            for i,t in enumerate(val):
                label(L+11,y+(i+1.2)*15*scale,t,fs,'Body',white)
            y+=(len(val)+1)*15*scale+10
        else:
            note=kind=='lead'
            sz=(11.55 if note else 11.2)*scale
            sp=sz*(1.52 if note else 1.54)
            pad=11*scale if note else 0
            ft='Strong' if note else 'Body'
            ls=lines(val,D-2*pad-2,sz,ft)
            if note:
                bar(L,y,D,sp*len(ls)+2*pad,subtle)
                bar(L,y,2.8,sp*len(ls)+2*pad,teal)
            for i,t in enumerate(ls):
                label(L+pad,y+pad+sz+i*sp,t,sz,ft)
            y+=sp*len(ls)+2*pad+9*scale
    return y


cover()
toc()
for idx,section in enumerate(sections,1):
    c.bookmarkPage('s'+str(idx))
    c.addOutlineEntry(section.splitlines()[0], 's'+str(idx))
    if idx == 33:
        gallery(section)
        continue
    group=next(g for n,g in [(4,'项目目标与基线'),(12,'架构与工程规范'),(14,'开发计划'),
                             (25,'专业编辑器'),(32,'质量与交接'),(34,'工作台与模块示意')] if idx<=n)
    label(L,41,'实验档案    /    '+group,9.4,'Strong',teal)
    label(W-L,41,'返回目录    /    1.1',9,'Body',slate,'right')
    c.linkRect('','contents',(W-L-94,H-46,W-L,H-24),relative=0,thickness=0)
    bar(L,53,D,.8,line)
    label(L,90,f'{idx:02d}',19,'Strong',teal)
    label(L+39,90,titles[idx-1],21.3,'Strong')
    blocks=parse(section.replace(chr(96)*3,'~~~'))
    draw=False
    for ss in range(106,76,-1):
        height=layout(blocks,idx,ss/100)
        if height<=783:
            break
    assert height<=783, (idx,height)
    draw=True
    height=layout(blocks,idx,ss/100)
    print(idx,ss,round(height))
    footer(c.getPageNumber())
    c.showPage()
c.save()
print("Missing glyphs",bad,"Bounds",bounds)
