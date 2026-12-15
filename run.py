"""Headless entry point for an AI agent using FlowHMR-Windows."""
import argparse
from bench import Take,guard,generate,Path
p=argparse.ArgumentParser()
p.add_argument('video',type=Path)
p.add_argument('output',type=Path,help='New directory only')
g=p.add_mutually_exclusive_group(required=True)
g.add_argument('--motion',type=Path)
g.add_argument('--extract',action='store_true')
p.add_argument('--actor',default='')
p.add_argument('--credit',default='')
p.add_argument('--start',default=0,type=float)
p.add_argument('--seconds',default=5,type=float)
p.add_argument('--angle',default=20,type=float)
p.add_argument('--offset',default=0,type=int)
p.add_argument('--vmd',action='store_true')
a=p.parse_args()
if a.seconds<0 or a.start<0 or not a.video.is_file() or a.output.exists():
    p.error('Check video, start, duration and destination. Output directory must be new.')
guard()
video,motion=a.video.resolve(),a.motion
if a.extract:
    video,motion=generate(video,print,a.start+a.seconds if a.seconds else 0)
    print('Inputs:',video,motion)
take=Take(video,motion,a.actor,a.credit,a.start,a.seconds,a.angle,a.offset)
try:
    a.output.mkdir(parents=True,exist_ok=False)
    take.export(a.output/'compare.mp4',print)
    if a.vmd:take.export(a.output/'motion.vmd',print)
    print('OK',take.count,'frames',a.output.resolve())
finally:take.close()
