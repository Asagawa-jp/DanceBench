"""Run with the FlowHMR runtime. Synthetic inputs, no user assets or rendering."""
from pathlib import Path
from tempfile import TemporaryDirectory
from dance import prepare_background,cv,np

def run():
    with TemporaryDirectory() as tmp:
        work=Path(tmp)
        assert prepare_background('',work,240) is None
        target=work/'background.png'
        assert not target.exists()
        for suffix in ('png','jpg','webp'):
            example=work/('背景.'+suffix)
            wide=np.zeros((300,480,3),np.uint8)
            wide[:,120:360]=(150,190,210)
            cv.imencode('.'+suffix,wide)[1].tofile(example)
            assert prepare_background(example,work,240)==target.name
            read=cv.imdecode(np.fromfile(target,np.uint8),cv.IMREAD_COLOR)
            assert read.shape==(300,240,3)
            assert np.max(np.abs(read[15:-15,15:-15].astype(float)-(150,190,210)))<4
        tall=np.zeros((600,240,4),np.uint8)
        tall[150:450,:,3]=128
        tall[200:300,:,3]=0
        f=work/'半透明.png'
        cv.imencode('.png',tall)[1].tofile(f)
        prepare_background(f,work,240)
        read=cv.imdecode(np.fromfile(target,np.uint8),cv.IMREAD_COLOR)
        assert tuple(read[0,12])==(127,127,127)
        assert tuple(read[73,4])==(255,255,255)
        try:prepare_background(work/'missing.png',work,240)
        except ValueError:pass
        else:raise AssertionError('Missing path must not silently select a white background')
        print('PASS: blank, PNG/JPEG/WebP, center crop, alpha, invalid path')
if __name__=='__main__':run()
