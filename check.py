"""python check.py video.mp4 motion.npz new_test_directory"""
from studio import *
video,motion,folder=sys.argv[1:]
d=Path(folder)
d.mkdir(exist_ok=False)
root=tk.Tk()
root.withdraw()
studio=Studio(root)
for field,val in zip(studio.fields,[video,motion,video,'测试',0,1,20,0]):field.set(str(val))
root.update()
t=Take(*studio.params())
studio.take=t
studio.show(5)
assert studio.photo and t.count==30
for ext in ['vmd','mp4']:
    dest=d/('test.'+ext)
    t.export(dest,print)
    print(dest.name,dest.stat().st_size)
assert (d/'test.vmd').read_bytes().startswith(b'Vocaloid Motion Data')
t.close()
studio.take=Take(video,motion,'','',0,1,0,0)
assert studio.take.frame(10).shape==(744,1080,3)
studio.close()
print('OK')
