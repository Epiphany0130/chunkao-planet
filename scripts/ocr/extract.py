"""Local extraction. Each line keeps its original PDF coordinates (0..1)."""
import os, re, hashlib, json, sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
os.environ.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
import pymupdf as fitz
import numpy as np
engine=None

def recognize(arr):
    global engine
    if engine is None:
        import cv2
        cv2.setNumThreads(1)
        from rapidocr_onnxruntime import RapidOCR
        engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,det_limit_side_len=1280,
                        det_limit_type='max',use_cls=False,print_verbose=False)
    result,_=engine(arr,use_cls=False)
    for quad,text,score in result or []:
        xs,ys=zip(*quad)
        yield [min(xs),min(ys),max(xs),max(ys),text,float(score)]

def extract(arg):
    file,dest,index=arg
    with fitz.open(file) as doc:
        page=doc[index]
        width,height=page.rect.width,page.rect.height
        blocks=page.get_text('dict',flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']
        lines=[]
        for block in blocks:
            for line in block.get('lines',[]):
                text=''.join(s['text'] for s in line['spans']).strip()
                if text: lines.append([*line['bbox'],text,1.0])
        text=''.join(l[4] for l in lines)
        native=(len(text)>130 and text.count('\ufffd')<3 and len(re.findall('[\u4e00-\u9fa5]',text))>45 and not page.rotation)
        images=page.get_image_info()
        twocol=width/height>1.17
        if not native:
            scale=min(2350/max(width,height),1650/min(width,height))
            pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),colorspace=fitz.csRGB,alpha=False)
            arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
            height,width=arr.shape[:2]
            # Ignore large white scanner margins; retain PDF-relative positions.
            ink=arr[:,:,0]<150
            rows=np.nonzero(ink.sum(axis=1)>width*.018)[0]
            top,bottom=(max(0,rows[0]-22),min(height,rows[-1]+22)) if len(rows)>20 else (0,height)
            twocol=twocol or width/(bottom-top)>1.28
            lines=[]
            for left,right in ([(0,width//2),(width//2,width)] if twocol else [(0,width)]):
                img=arr[top:bottom,left:right,::-1].copy()
                for x,y,r,b,t,c in recognize(img):
                    lines.append([x+left,y+top,r+left,b+top,t,c])
        cols=[[],[]] if twocol else [[]]
        for x,y,r,b,t,c in lines:
            col=int(twocol and x/width>.485)
            cols[col].append([round(float(v),5) for v in (x/width,y/height,r/width,b/height)]+[t,round(c,3)])
        data={'native':native,'columns':cols}
        path=Path(dest)/f'{index+1}.json'
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        tmp.replace(path)
        return (path.parent.name[:8],index+1,native,len(lines))

def digest(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()

def batch(files,workers):
    tasks=[]
    for file in files:
        root=Path('data/ocr')/digest(file)
        root.mkdir(exist_ok=True,parents=True)
        with fitz.open(file) as doc:
            for n in range(len(doc)):
                if not (root/f'{n+1}.json').is_file():
                    tasks.append((file,str(root),n))
    print('pages to process',len(tasks),flush=True)
    if tasks:
        start=time.time()
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for i,row in enumerate(pool.map(extract,tasks)):
                print(i+1,round(time.time()-start,2),*row,flush=True)

if __name__=='__main__':
    batch(sys.argv[1:],3)
